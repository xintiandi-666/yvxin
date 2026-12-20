"""Agent 本地文件工具 —— 所有路径被限制在用户选择的工作目录内。"""  # 文件工具都从用户选定的目录出发

import os  # 从工作目录逐层查找文件
from pathspec import GitIgnoreSpec  # 按 Git 的忽略规则过滤文件
from .execution import run_command, ToolError  # 运行命令并处理工具报错
from itertools import islice  # 按行取出指定范围的内容
from pathlib import Path  # 用路径对象检查目标是否还在工作目录里

MAX_READ = 16_000  # 一次最多读取 16000 字节
MAX_SEARCH_RESULT = 120  # 最多保留 120 条搜索结果
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", "agent-talking"}  # 搜索时跳过版本库、缓存、依赖和聊天记录





# resolve 会展开相对路径与链接；展开后仍必须位于工作目录内。
def _safe(root: Path, rel: str) -> Path:  # 把用户给的路径换成经过检查的完整路径
    root = root.resolve()  # 先确定工作目录实际在哪儿
    target = (root / (rel or ".")).resolve()  # 空路径按当前目录处理，同时解析路径里的链接
    if target != root and not target.is_relative_to(root):  # 目标只能是工作目录本身或它下面的内容
        raise ToolError(f"路径越界：{rel} 不在工作目录内")  # 指出哪个路径跑到了目录外
    return target  # 后续操作使用核对过的路径


# 这份结构会发送给模型；名称和参数需要与下方工具实现保持一致。
def tool_schemas() -> list[dict]:  # 把可用工具和参数要求告诉模型
    return [  # 每一项对应一个可以调用的工具
        {  # 第一个工具用来看目录
            "type": "function",  # 按函数调用的形式提供
            "function": {  # 下面列出调用名和用法
                "name": "list_dir",  # 模型用这个名字请求列目录
                "description": "列出工作目录内某个目录的文件和子目录。",  # 告诉模型会看到文件和子目录
                "parameters": {  # 指定要查看的位置
                    "type": "object",  # 用键值对传参
                    "properties": {"path": {"type": "string",  # 路径用字符串表示
                                            "description": "相对工作目录的路径，默认为 ."}},  # 不填时就看工作目录
                },  # 这里没有必填项
            },  # 目录查询的用法到这里就齐了
        },  # 下一项是读文件
        {  # 读取文本内容
            "type": "function",  # 通过函数名发起调用
            "function": {  # 给出读文件的用法
                "name": "read_file",  # 对应下面的读文件方法
                "description": "读取工作目录内的文本文件内容。返回带行号的文本。",  # 返回行号，方便后面定位修改位置
                "parameters": {  # 可以指定只读哪几行
                    "type": "object",  # 文件名和行号一起传入
                    "properties": {  # 列出能选的读取范围
                        "path": {"type": "string", "description": "相对路径"},  # 文件相对工作目录的位置
                        "start_line": {"type": "integer", "description": "起始行（从 1 开始，可选）"},  # 从第几行开始读
                        "end_line": {"type": "integer", "description": "结束行（可选）"},  # 读到哪一行为止
                    },  # 两个行号都可以省略
                    "required": ["path"],  # 至少要告诉程序读哪个文件
                },  # 读文件的参数到这里结束
            },  # 模型可按需分段读取
        },  # 下一项是写文件
        {  # 写入整个文件
            "type": "function",  # 按函数调用方式提供
            "function": {  # 写入前需要知道位置和内容
                "name": "write_file",  # 模型用这个名字请求写文件
                "description": "把完整内容写入工作目录内的文件（不存在则创建，存在则覆盖）。",  # 提醒已有文件会被覆盖
                "parameters": {  # 传入目标文件和新内容
                    "type": "object",  # 把这两项放在一起
                    "properties": {  # 列出写入所需的信息
                        "path": {"type": "string"},  # 要写到哪里
                        "content": {"type": "string"},  # 要写进去的完整文本
                    },  # 只接收文本形式的内容
                    "required": ["path", "content"],  # 路径和内容都不能漏
                },  # 写文件的参数到这里结束
            },  # 这里描述的是整份写入
        },  # 局部修改用下一项
        {  # 只改文件里的指定片段
            "type": "function",  # 通过函数名调用
            "function": {  # 说明如何找到要改的部分
                "name": "replace_in_file",  # 对应下面的精确替换方法
                "description": "在文件内把 old_text 替换为 new_text。适合精确修改代码片段。",  # 让模型按原文定位
                "parameters": {  # 给出修改前后的文本
                    "type": "object",  # 用键值对传参
                    "properties": {  # 替换时可以填写这些项
                        "path": {"type": "string"},  # 要修改的文件
                        "old_text": {"type": "string"},  # 用于查找的原文
                        "new_text": {"type": "string"},  # 替换后的文字
                        "replace_all": {"type": "boolean", "description": "默认只允许唯一匹配，明确需要全部替换时才传 true"},  # 只有明确指定时才批量替换
                    },  # 批量替换开关可以省略
                    "required": ["path", "old_text", "new_text"],  # 文件名、新旧文本都要提供
                },  # 替换参数到这里结束
            },  # 默认要能唯一定位原文
        },  # 下一项用于运行命令
        {  # 经确认后运行本机程序
            "type": "function",  # 和文件工具用同一种调用格式
            "function": {  # 给模型说明命令的限制
                "name": "run_command",  # 对应下面的命令执行方法
                "description": "经用户逐次确认运行测试、构建或 Git。传参数数组，无 shell，不支持管道。返回退出码和输出。",  # 参数要拆开传，每次都要询问用户
                "parameters": {"type": "object", "required": ["argv"], "properties": {  # 至少要提供命令参数列表
                    "argv": {"type": "array", "items": {"type": "string"}},  # 程序名和各个参数都是独立字符串
                    "path": {"type": "string", "description": "工作目录内相对路径"},  # 从哪个子目录启动命令
                    "timeout": {"type": "integer", "minimum": 1, "maximum": 300},  # 最长运行时间按秒计算
                }},  # 目录和时限可以用默认值
            },  # 这里仅声明用法，实际执行还要确认
        },  # 下一项用来搜索文件
        {  # 按文件名或正文查找
            "type": "function",  # 以函数调用的形式提供
            "function": {  # 说明两种查找方式
                "name": "search_files",  # 模型用这个名字发起搜索
                "description": "在工作目录内按文件名模式或文本内容搜索。",  # 既可以匹配路径，也能搜文件里的字
                "parameters": {  # 指定查什么和从哪儿查
                    "type": "object",  # 用键值对传入搜索条件
                    "properties": {  # 列出可用的筛选项
                        "mode": {"type": "string", "enum": ["auto", "grep", "glob"],  # 只允许这三种模式
                                 "description": "grep 搜索字面文本，glob 匹配路径，auto 自动判断"},  # 说明自动判断和手动指定的区别
                        "glob": {"type": "string", "description": "限定文件范围，如 **/*.py"},  # 搜内容时也能限制文件类型
                        "query": {"type": "string", "description": "要搜索的文本；支持通配符时按文件名匹配"},  # 给出关键词或文件名模式
                        "path": {"type": "string", "description": "搜索起点，默认 ."},  # 可以只搜某个子目录
                    },  # 搜索范围和模式都可省略
                    "required": ["query"],  # 至少要填搜索内容
                },  # 搜索参数到这里结束
            },  # 搜索工具的用法已列完
        },  # 这是清单的最后一项
    ]  # 整份清单随对话发给模型


class ToolRunner:  # 负责真正执行模型选中的工具
    def __init__(self, root: Path, confirm_command=None, should_stop=lambda: False):  # 接收工作目录和界面提供的两个开关
        self.confirm_command = confirm_command  # 执行命令前用它征求同意
        self.should_stop = should_stop  # 遍历文件时也能随时停止
        self.root = Path(root).resolve()  # 记下工作目录的实际位置

    # 通过工具名分派调用；只允许已实现的工具入口。
    def run(self, name: str, args: dict) -> str:  # 用工具名找到实际要运行的方法
        method = getattr(self, f"_tool_{name}", None)  # 只查找带工具前缀的方法
        if not method:  # 没有对应操作
            raise ToolError(f"未知工具：{name}")  # 把未知名称告诉调用方
        return method(**args)  # 把参数按名字交给工具

    # ------------------------------------------------------------------
    def _tool_list_dir(self, path: str = ".") -> str:  # 查看目录下第一层内容
        target = _safe(self.root, path)  # 先确认路径在允许范围内
        if not target.exists():  # 找不到该目录
            raise ToolError(f"目录不存在：{path}")  # 提示检查传入的路径
        if target.is_file():  # 传来的其实是个文件
            return f"{path} 是文件，请用 read_file"  # 提示换用读文件工具
        entries = sorted(target.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))  # 先列目录再列文件，名字排序忽略大小写
        lines = []  # 逐行拼出目录清单
        for item in entries[:300]:  # 只取前 300 项，避免输出太长
            rel = item.relative_to(self.root)  # 显示相对路径，方便下次直接使用
            if item.is_dir():  # 这一项是子目录
                lines.append(f"[DIR ] {rel}/")  # 加上目录标记和末尾斜杠
            else:  # 其余按文件显示
                try:  # 获取大小时文件可能已经被移走
                    size = item.stat().st_size  # 按字节读取文件大小
                except OSError:  # 读取文件信息失败
                    size = 0  # 用零占位，继续列其他文件
                lines.append(f"[FILE] {rel}  ({size} bytes)")  # 把文件名和大小写到同一行
        if not lines:  # 没有任何条目
            return "（空目录）"  # 明确告诉用户目录是空的
        return "\n".join(lines)  # 一项一行返回

    # 按请求行范围读取，并限制返回字符数，避免大文件占满上下文。
    def _tool_read_file(self, path: str, start_line: int = 0, end_line: int = 0) -> str:  # 读出指定行，保留原来的行号
        target = _safe(self.root, path)  # 确认访问范围
        if not target.is_file():  # 路径不存在或指向的不是文件
            raise ToolError(f"文件不存在：{path}")  # 告诉调用方文件没找到
        if target.stat().st_size > MAX_READ and not end_line:  # 大文件不能不指定结束行就整份读取
            raise ToolError(f"文件超过 {MAX_READ} 字节，请分段读取")  # 让模型改用分段读取
        start = max(1, int(start_line or 1))  # 行号最小从 1 算起
        end = int(end_line) if end_line else None  # 没填结束行就一直读到末尾
        if end is not None and end < start:  # 行号顺序写反了
            raise ToolError("结束行不能小于起始行")  # 提示先调整范围
        try:  # 把编码错误转换成易懂的提示
            with target.open(encoding="utf-8") as source:  # 按 UTF-8 逐行读，用完自动关闭
                lines = []  # 只收集本次指定的这些行
                size = 0  # 从零累计本次读取量
                for i, line in enumerate(islice(source, start - 1, end), start=start):  # 只遍历指定范围，行号仍按原文件计算
                    size += len(line.encode("utf-8"))  # 中文可能占多个字节，按编码后大小算
                    if size > MAX_READ:  # 即使指定行号也要限制读取量
                        raise ToolError("读取范围过大，请缩小行号范围")  # 提醒一次少读几行
                    lines.append(f"{i:>5}| {line.rstrip(chr(10)).rstrip(chr(13))}")  # 行号靠右排齐，去掉原行尾的换行符
        except UnicodeDecodeError:  # 文件无法按 UTF-8 读取
            raise ToolError("这不是 UTF-8 文本文件")  # 提示文件编码不符合要求
        return "\n".join(lines)  # 按原先顺序连成多行文本

    def _tool_write_file(self, path: str, content: str) -> str:  # 新建文件或覆盖整份内容
        target = _safe(self.root, path)  # 先查目标有没有越界
        if target.is_dir():  # 同名目录不能拿来写文本
            raise ToolError(f"{path} 是目录")  # 告诉用户要补上文件名
        target.parent.mkdir(parents=True, exist_ok=True)  # 缺少上级目录时一起建好
        target.write_text(content, encoding="utf-8")  # 按 UTF-8 写入全文
        return f"已写入 {path}（{len(content)} 字符）"  # 报出文件位置和写入字符数

    # 精确匹配旧文本后替换；空的新文本表示删除匹配内容。
    def _tool_replace_in_file(self, path: str, old_text: str, new_text: str, replace_all: bool = False) -> str:  # 按原文匹配，只替换选中的片段
        if not old_text:  # 没有原文就无法定位
            raise ToolError("old_text 不能为空")  # 拒绝用空串做查找条件
        target = _safe(self.root, path)  # 核对要改的文件位置
        if not target.is_file():  # 路径不存在或指向的不是文件
            raise ToolError(f"文件不存在：{path}")  # 目标必须是已有文件
        if type(replace_all) is not bool:  # 只接受真正的布尔开关
            raise ToolError("replace_all 必须是布尔值")  # 防止字符串形式的假值触发批量替换
        text = target.read_bytes().decode("utf-8")  # 直接读字节，保留原来的换行符
        if "\r\n" in text:  # 识别 Windows 的换行方式
            old_text = old_text.replace("\r\n", "\n").replace("\n", "\r\n")  # 把待查原文的换行调成一致
            new_text = new_text.replace("\r\n", "\n").replace("\n", "\r\n")  # 新内容也沿用文件的换行方式
        count = text.count(old_text)  # 统计能替换几处
        if count == 0:  # 一处都没找到
            raise ToolError("未找到要替换的文本，请先 read_file 确认内容")  # 请模型先核对文件里的真实内容
        if not replace_all and text.find(old_text, text.find(old_text) + 1) != -1:  # 从首次命中的下一个字符再找，连重叠匹配也要检查
            raise ToolError("命中多处，请提供更多上下文以唯一定位，或明确设置 replace_all=true")  # 有歧义时先停下，让模型补充上下文
        target.write_bytes(text.replace(old_text, new_text).encode("utf-8"))  # 替换后按原换行方式写回
        return f"已在 {path} 替换 {count} 处"  # 说明实际改了几处

    def _tool_run_command(self, argv, path=".", timeout=60):  # 启动命令，默认等一分钟
        return run_command(argv, _safe(self.root, path), timeout, self.confirm_command, self.should_stop)  # 检查启动目录，再把确认和停止操作交给执行器

    def _files(self, start):  # 逐个找出搜索范围内允许读取的文件
        # 自顶向下剪枝，子目录规则优先，并沿用搜索起点上方的忽略规则。
        rules = {}  # 按目录暂存要继承的忽略规则
        for folder, dirs, files in os.walk(self.root):  # 从根目录走起，才能读到上层的忽略规则
            if self.should_stop():  # 用户已经点了停止
                return  # 停止继续遍历
            base = Path(folder)  # 把当前目录换成路径对象
            specs = rules.pop(base, ())  # 取出父目录传下来的规则
            ignore = base / ".gitignore"  # 查看这里有没有自己的忽略文件
            if ignore.is_file() and not ignore.is_symlink():  # 只读普通文件，跳过符号链接
                with ignore.open(encoding="utf8", errors="replace") as stream:  # 个别乱码用占位符替代
                    specs += ((base, GitIgnoreSpec.from_lines(stream)),)  # 追加本层规则，记住它从哪里生效

            def allowed(item, directory):  # 判断文件或目录能不能进入搜索结果
                if item.is_symlink() or getattr(item, "is_junction", lambda: False)():  # 避免沿着链接或目录联接走到其他位置
                    return False  # 跳过这类路径
                if not item.resolve().is_relative_to(self.root):  # 再看一次真实位置是否仍在工作目录内
                    return False  # 目录外的内容不能搜
                for parent, spec in reversed(specs):  # 先看离目标最近的忽略规则
                    rel = item.relative_to(parent).as_posix() + ("/" if directory else "")  # 按规则所在位置算相对路径，目录补斜杠
                    match = spec.check_file(rel)  # 检查这条路径是否命中规则
                    if match.include is not None:  # 有明确结论就不用再查上一层
                        return not match.include  # 排除被忽略的项，允许例外项
                return True  # 没有规则匹配就放行

            dirs[:] = [d for d in dirs if d not in SKIP_DIRS  # 直接缩短待遍历目录列表，省去无用搜索
                       and (base.is_relative_to(start) or start.is_relative_to(base / d))  # 只保留通往起点的目录和起点下的内容
                       and allowed(base / d, True)]  # 还要通过忽略规则和路径检查
            for d in dirs:  # 逐个准备后续要访问的目录
                rules[base / d] = specs  # 让子目录沿用当前规则
            for name in files:  # 检查当前目录里的每个文件
                if self.should_stop():  # 用户已经点了停止
                    return  # 取消后不再返回新文件
                item = base / name  # 拼出文件的完整路径
                if item.is_relative_to(start) and allowed(item, False) and item.is_file():  # 必须在搜索范围内且允许读取
                    yield item  # 找到一个就交给搜索逻辑

    def _tool_search_files(self, query: str, path=".", mode="auto", glob=""):  # 搜文件名或文件里的文字
        start = _safe(self.root, path)  # 先确定搜索起点
        if not query.strip() or mode not in ("auto", "glob", "grep") or not start.exists():  # 检查关键词、搜索方式和起点是否有效
            raise ToolError("请检查搜索内容、模式和起始路径")  # 提示重新检查搜索条件
        names = mode == "glob" or (mode == "auto" and any(c in query for c in "*?["))  # 自动模式遇到通配符就按文件名搜
        pattern = GitIgnoreSpec.from_lines([query if names else glob or "*"])  # 文件名模式用关键词，正文模式用文件范围
        results = []  # 把找到的结果按顺序收集起来
        is_dir = start.is_dir()  # 起点也可以是单个文件
        for file in self._files(start):  # 只遍历允许搜索的文件
            rel = file.relative_to(self.root).as_posix()  # 统一用正斜杠显示相对路径
            if not pattern.match_file(file.relative_to(start).as_posix() if is_dir else file.name):  # 不匹配文件名范围就略过
                continue  # 只在符合文件名规则的文件中继续找
            if names:  # 只按文件名搜索
                results.append(rel)  # 记下路径即可，不用打开文件
            else:  # 要找的是正文
                try:  # 某个文件打不开也要能继续搜
                    with file.open("rb") as stream:  # 先看原始字节，便于识别二进制文件
                        if b"\0" in stream.peek(4096):  # 开头有空字节就跳过
                            continue  # 不在二进制文件里搜文本
                        # 跳过超长压缩行，避免单行占用整个文件大小的内存。
                        number = 0  # 每个文件重新数行
                        while raw := stream.readline(65536):  # 分段读取，避免超长行占满内存
                            number += 1  # 行号从 1 开始
                            if len(raw) == 65536 and not raw.endswith(b"\n"):  # 读满一块还没换行，说明这一行太长
                                while raw and not raw.endswith(b"\n"):  # 把这条长行剩下的部分读过去
                                    if self.should_stop():  # 用户已经点了停止
                                        return "搜索已停止"  # 跳过长行时也允许停止
                                    raw = stream.readline(65536)  # 继续读到下一个换行符
                                continue  # 超长行已跳过，从下一行重新找
                            if self.should_stop():  # 用户已经点了停止
                                return "搜索已停止"  # 收到取消请求就退出
                            line = raw.decode("utf8", errors="replace")  # 个别坏字节不影响后面查找
                            pos = line.find(query)  # 按原文查找第一次出现的位置
                            if pos >= 0:  # 这一行里找到了
                                results.append(f"{rel}:{number}: {line[max(0,pos-60):pos+160].strip()}")  # 附上路径、行号和命中处前后的一小段文字
                                if len(results) >= MAX_SEARCH_RESULT:  # 所有文件累计的命中数已达到上限
                                    break  # 这个文件后面的内容就不读了
                except OSError:  # 没有权限或文件刚被移走
                    continue  # 一个文件读不到，继续查下一个
            if len(results) >= MAX_SEARCH_RESULT:  # 换下一个文件前再检查一次上限
                results.append("结果已截断，请缩小范围")  # 提醒用户还有可能没显示的结果
                break  # 已经收集够了，不再打开其他文件
        return "\n".join(results) if results else "未找到匹配结果"  # 有结果就逐行显示，否则说明没找到
