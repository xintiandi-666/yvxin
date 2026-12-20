"""真实本地工具 + 模拟模型，不使用付费接口。"""  # 用模拟回复驱动实际的本地工具
import json  # 读写 JSON 数据
import sys  # 访问 Python 的运行参数和模块路径
import tempfile  # 把测试文件放在临时目录
import unittest  # 使用标准库的测试用例和断言
from pathlib import Path  # 用路径对象定位文件
from unittest.mock import Mock, patch  # 模拟外部依赖并记录调用

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "client"))  # 从项目里的客户端目录导入模块
from app.agent import Agent  # 用真正的对话循环调度工具
from app.context import compact, estimate  # 估算消息长度并压缩上下文
from app.tools import ToolRunner, ToolError  # 执行本地工具并检查异常
from app.workers import AgentWorker  # 用后台线程执行对话任务


class CoreTests(unittest.TestCase):  # 检查工具权限、消息压缩和对话流程
    def setUp(self):  # 每个用例开始前重新准备环境
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))  # 在临时目录里执行本地操作
        self.allow = Mock(return_value=True)  # 默认同意操作，并记录询问次数
        self.runner = ToolRunner(self.root, self.allow)  # 把工具的工作范围限定在临时目录
        self.file = self.root / "a.py"  # 指定用来测试修改的文件

    def test_unique_or_explicit_all(self):  # 检查多处匹配时是否需要明确同意全部替换
        self.file.write_bytes(b"x\r\nx\r\n")  # 准备两行相同内容和 Windows 换行
        args = dict(path="a.py", old_text="x", new_text="y")  # 要求把文件中的 x 换成 y
        for flag in (False, "false"):  # 分别传入布尔值和字符串，防止混淆
            with self.assertRaises(ToolError):  # 两种情况都不应批量替换
                self.runner.run("replace_in_file", dict(args, replace_all=flag))  # 尝试执行有多处匹配的替换
        self.assertEqual(self.file.read_bytes(), b"x\r\nx\r\n")  # 被拒绝后内容和换行都不能变
        self.runner.run("replace_in_file", dict(args, replace_all=True))  # 明确允许替换全部匹配项
        self.assertEqual(self.file.read_bytes(), b"y\r\ny\r\n")  # 两处都应替换，换行格式照旧

    def test_scoped_search(self):  # 检查搜索范围和忽略规则
        (self.root / ".gitignore").write_text("ignore/\n*.tmp\n")  # 在根目录排除整个目录和临时文件
        for folder in ("src", "ignore"):  # 准备普通目录与被忽略的目录
            path = self.root / folder  # 拼出各自的路径
            path.mkdir()  # 实际建好目录
            (path / ".gitignore").write_text("!ok.tmp\n")  # 让子目录重新包含指定临时文件
            for name in ("no.tmp", "ok.tmp", "code.py"):  # 每个目录准备三种文件
                (path / name).write_bytes(b"x\n"*110000 + b"literal[0]\n")  # 把待查文本放到大文件末尾
        self.assertEqual(self.runner.run("search_files", dict(query="*.tmp")), "src/ok.tmp")  # 只应找到普通目录里被重新包含的文件
        output = self.runner.run("search_files", dict(query="literal[0]", mode="grep", glob="**/*.py"))  # 只在 Python 文件中查找含方括号的原文
        self.assertEqual(output, "src/code.py:110001: literal[0]")  # 核对匹配的路径、行号和原文
        self.assertEqual(self.runner.run("search_files", dict(query="*.py", path="ignore")), "未找到匹配结果")  # 主动指定忽略目录也不能搜出内容

    def test_command_permissions(self):  # 确认未经许可不会启动外部程序
        args = dict(argv=[sys.executable, "-c", "print('example')"])  # 准备一条只打印文本的 Python 命令
        self.allow.return_value = False  # 模拟用户拒绝执行
        with patch("app.execution.subprocess.Popen") as launch:  # 拦截进程启动操作
            for runner in (self.runner, ToolRunner(self.root)):  # 分别测试明确拒绝和无人确认
                with self.assertRaises(ToolError):  # 两种情况都应报权限错误
                    runner.run("run_command", args)  # 尝试运行准备好的命令
            with self.assertRaises(ToolError):  # 工作目录越界也应被拒绝
                self.runner.run("run_command", dict(args, path=".."))  # 把运行目录指定为项目上一级
            launch.assert_not_called()  # 确保没有真正启动进程
        worker = AgentWorker(None, {}, "", "", "", "", str(self.root), True)  # 创建处理工具确认的工作线程对象
        worker.confirm_needed.connect(lambda i, msg: worker.resolve_confirm(i, False))  # 收到询问后立即回复拒绝
        self.assertFalse(worker._confirm("run_command", dict(args, path=".", timeout=3)))  # 检查工作线程确实收到拒绝结果

    def test_command_output_and_exit(self):  # 检查长输出截断和非零退出码
        def run(script):  # 封装重复的 Python 命令调用
            return self.runner.run("run_command", dict(argv=[sys.executable, "-c", script]))  # 通过工具运行传入的短脚本
        out = run("print('x'*50000);print('tail')")  # 生成大量输出，最后附上识别标记
        self.assertLess(len(out), 13000)  # 返回文本应限制长度
        self.assertIn("tail", out)  # 截断后仍应保留最后一行
        self.assertIn("truncated", out)  # 还要提醒调用方输出被截断
        with self.assertRaisesRegex(ToolError, "退出码 7"):  # 报错信息应包含实际退出码
            run("raise SystemExit(7)")  # 主动让子进程以 7 退出

    def test_timeout(self):  # 检查长时间运行的命令是否会被中止
        with self.assertRaisesRegex(ToolError, "超时"):  # 应该明确提示执行超时
            self.runner.run("run_command", dict(argv=[sys.executable, "-c", "import time;time.sleep(6)"], timeout=1))  # 命令要等六秒，但只允许执行一秒

    def test_budget_protocol(self):  # 确认压缩消息时不破坏工具调用关系
        history = [dict(role="system", content="s"), dict(role="user", content="old"*50000),  # 先放一条系统消息和很长的旧消息
                   dict(role="user", content="current"),  # 保留本轮用户提问作为参照
                   dict(role="assistant", tool_calls=[dict(id=i, function=dict(name="read_file")) for i in "ab"])]  # 模拟一次同时发起两个文件读取请求
        history += [dict(role="tool", tool_call_id=i, content="中"*200000) for i in "ab"]  # 给两个请求各配一条很长的中文结果
        sent = compact(history, [], 8000)  # 按八千的上下文预算压缩消息
        self.assertLess(estimate(sent), 8000)  # 估算压缩后是否已在预算之内
        self.assertEqual([x["tool_call_id"] for x in sent[-2:]], ["a", "b"])  # 两条工具结果仍需对应原来的请求顺序
        self.assertEqual(sent[-4]["content"], "current")  # 本轮用户的原问题应保留
        self.assertEqual(len(history[-1]["content"]), 200000)  # 压缩不能改掉原始历史

    def test_agent_edit_then_verify(self):  # 检查助手能否写完代码再运行验证
        agent = Agent(self.root, "deepseek-v4-pro", "api_key",  # 创建使用个人密钥线路的助手
                      confirm_write=self.allow, confirm_command=self.allow)  # 记录写文件和执行命令两次确认
        def tool(name, **args):  # 构造模型要求调用工具的模拟回复
            return iter([dict(type="tool_calls", calls=[  # 按流式接口返回一个工具请求
                dict(function=dict(name=name, arguments=json.dumps(args)))])])  # 填入函数名和 JSON 格式参数
        history = []  # 第一轮没有对话历史
        with patch.object(agent, "_stream", side_effect=[  # 按顺序模拟模型的三次响应
                tool("write_file", path="a.py", content="print(42)"),  # 第一次让助手写一个打印数字的脚本
                tool("run_command", argv=[sys.executable, "a.py"]),  # 第二次要求运行刚才的文件
                iter([dict(type="text", text="done")])]) as stream:  # 最后返回完成文本
            events = list(agent.run(history, "test"))  # 执行整轮对话并收集事件
        self.assertEqual(events[-1]["type"], "done")  # 最终应收到完成信号
        self.assertIn("42", stream.call_args.args[0][-1]["content"])  # 最后一次请求里应该带有脚本的真实输出
        self.assertEqual(self.allow.call_count, 2)  # 写文件和运行脚本应各确认一次
