"""耗时网络请求和 Agent 任务在 QThread 中运行；通过信号通知界面，避免阻塞主线程。"""  # 界面只收结果，不必等网络请求完成

import json  # 让用户核对运行命令的完整参数
import threading  # 在后台工作时也能接收停止请求
import time  # 控制登录轮询和操作确认的等待时间

from .i18n import english  # 按当前界面语言显示提示
from PyQt5.QtCore import QObject, QRunnable, QThread, pyqtSignal  # 在后台执行耗时任务，通过信号更新界面

from . import sessions  # 读写本地对话记录
from .agent import Agent  # 把对话交给智能体处理
from .api import ApiError  # 识别服务端返回的错误
from .version import APP_VERSION  # 取当前客户端版本号


class _StartupSignals(QObject):  # 启动时的后台任务共用两种通知
    result = pyqtSignal(dict)  # 成功时带回查到的资料
    failed = pyqtSignal(str)  # 出错时传一段提示


# 线程池持有尚未完成的检查，用户在更新提示处退出也能安全结束。
class VersionWorker(QRunnable):  # 在后台检查新版本
    def __init__(self, api):  # 沿用登录窗口的服务连接
        super().__init__()  # 初始化线程池任务
        self.signals = _StartupSignals()  # 给本次检查单独准备通知
        self.api = api  # 记下查询版本要用的接口

    def run(self):  # 线程池开始检查版本
        try:  # 检查时服务器可能连不上
            self.signals.result.emit(self.api.get_version(APP_VERSION))  # 带上当前版本，把查询结果送回窗口
        except ApiError as exc:  # 处理服务端返回的错误
            self.signals.failed.emit(exc.message)  # 让窗口显示失败原因


class MeWorker(QRunnable):  # 在后台恢复上次登录的账号
    """启动时用注册表里的令牌静默恢复登录。"""  # 能自动登录就不用再开浏览器

    def __init__(self, api):  # 传入带有上次登录凭据的接口
        super().__init__()  # 先把后台任务准备好
        self.signals = _StartupSignals()  # 恢复登录后用它通知窗口
        self.api = api  # 保留带登录信息的连接

    def run(self):  # 读取进入主窗口要用的资料
        try:  # 任一请求失败都要通知登录窗口
            me = self.api.me()  # 核实账号是否仍可登录
            models = self.api.models()  # 再查可用的模型
            payload = {  # 凑齐主窗口需要的信息
                "account": me["account"],  # 当前用户资料
                "license": me["license"],  # 账号绑定的卡密状态
                "models": models.get("models", []),  # 模型选择列表
                "provider_urls": models.get("provider_urls", {}),  # 各厂商提供服务的网址
                "access_token": self.api.access_token,  # 请求期间令牌可能已经刷新
                "refresh_token": self.api.refresh_token,  # 续期也要用新凭据
            }  # 这些内容和手动登录后的格式相同
            self.signals.result.emit(payload)  # 通知窗口可以继续了
        except ApiError as exc:  # 处理服务端返回的错误
            self.signals.failed.emit(exc.message)  # 把自动登录失败的原因交给界面


class _LoginSignals(QObject):  # 浏览器登录时要区分四种进展
    update_required = pyqtSignal()  # 旧版本需要先升级
    status = pyqtSignal(str)  # 更新窗口里的进度文字
    success = pyqtSignal(dict)  # 登录成功后交回账号数据
    failed = pyqtSignal(str)  # 失败时给出具体提示


class PollWorker(QRunnable):  # 桌面端定时查看网页登录结果
    """每次打开浏览器单独轮询；由线程池持有任务，窗口关闭后也能安全结束。"""  # 不同浏览器登录请求各等各的

    def __init__(self, api, challenge: str, device_name: str, timeout: int = 300):  # 默认等五分钟，网页还开着时可以续等
        super().__init__()  # 初始化后台轮询任务
        self.signals = _LoginSignals()  # 每个登录请求有自己的通知
        self.api = api  # 用它查询和兑换票据
        self.challenge = challenge  # 凭这串随机值匹配刚打开的网页
        self.device_name = device_name  # 兑换时告诉服务端本机名称
        self.timeout = timeout  # 记下每轮等待的最长时间
        self._stop = threading.Event()  # 窗口关闭时可以通知任务退出
        self._lock = threading.Lock()  # 让取消和兑换不能同时改状态
        self._redeeming = False  # 目前还在等网页登录

    def cancel_pending(self):  # 尝试取消尚未开始兑换的请求
        # 重试和兑换只能有一个先取得票据，避免两次登录同时创建会话。
        with self._lock:  # 先锁住状态，避免刚好收到票据
            if self._redeeming:  # 兑换请求已经开始
                return False  # 这时不能直接取消
            self._stop.set()  # 通知轮询停止等待
            return True  # 这次取消已被接受

    def run(self):  # 等网页端登录好，再换取客户端令牌
        deadline = time.monotonic() + self.timeout  # 计算这次等待到什么时候
        while time.monotonic() < deadline and not self._stop.is_set():  # 还没超时且用户没取消就继续查看
            try:  # 查票据时可能遇到网络错误
                poll = self.api.poll_ticket(self.challenge)  # 只查这一次登录对应的票据
            except ApiError as exc:  # 处理服务端返回的错误
                self.signals.failed.emit(exc.message)  # 告诉界面轮询出了什么问题
                return  # 结束这次等待
            if poll.get("ready"):  # 浏览器登录已经成功
                with self._lock:  # 和取消操作按先后次序处理
                    if self._stop.is_set():  # 任务收到了停止请求
                        return  # 已经取消就放弃兑换
                    self._redeeming = True  # 从这里起不再接受取消
                self.signals.status.emit("正在完成授权…")  # 提示用户正在换取登录凭据
                try:  # 兑换时还要检查客户端版本
                    data = self.api.redeem_ticket(poll["ticket"], self.challenge, self.device_name)  # 用票据、随机串和本机名称换取登录信息
                except ApiError as exc:  # 处理服务端返回的错误
                    if exc.code == "update_required":  # 服务端认为客户端版本过旧
                        self.signals.update_required.emit()  # 让窗口重新检查更新
                        return  # 升级前无法继续授权
                    self.signals.failed.emit(exc.message)  # 把其他兑换错误交给用户
                    return  # 失败后不重复使用同一张票据
                self.signals.success.emit(data)  # 把账号和新令牌交给窗口
                return  # 本次登录已完成
            # 已签发的票据优先。切回桌面不改变等待状态，由网页上报是否仍在登录。
            page_state = poll.get("page_state")  # 还没拿到票据，先看看网页是否在线
            if page_state == "closed":  # 用户关掉了网页
                self.signals.failed.emit("")  # 空提示表示安静地回到登录界面
                return  # 停止轮询
            if page_state == "disconnected":  # 页面长时间没有回应
                self.signals.failed.emit("与登录网页的连接已中断，请重新打开浏览器登录。")  # 提示用户重新打开登录页
                return  # 本次网页连接已作废
            if page_state == "open":  # 登录网页仍然活跃
                deadline = time.monotonic() + self.timeout  # 重新给用户留足操作时间
            self._stop.wait(1.5)  # 等一会儿再查，取消时可以立即唤醒
        if not self._stop.is_set():  # 排除用户主动取消的情况
            self.signals.failed.emit("本次登录已过期，可以重新打开浏览器登录。")  # 告诉用户这次等待超时了


# 连接 Agent 事件与 Qt 信号，并负责任务结束时保存会话。
class AgentWorker(QThread):  # 让智能体在单独的线程里处理本轮提问
    text = pyqtSignal(str)  # 收到一段回答就发给聊天区
    tool_call = pyqtSignal(str)  # 显示准备调用的工具
    tool_result = pyqtSignal(str, bool)  # 同时带回结果摘要和成功标志
    error = pyqtSignal(str)  # 把出错原因送回界面
    finished_ok = pyqtSignal()  # 通知窗口结束忙碌状态
    confirm_needed = pyqtSignal(int, str)  # 带上请求编号，避免确认错操作
    license_changed = pyqtSignal(dict)  # 用来同步授权变化

    def __init__(self, api, session: dict, user_text: str, model: str, route: str,  # 指定这次对话要用的模型和线路
                 api_key: str, root: str | None, auto_approve: bool, attachments=None):  # 把模型密钥、任务目录等交给工作线程
        super().__init__()  # 初始化 Qt 线程
        self.api = api  # 卡密线路要用服务端接口
        self.session = session  # 直接更新这份会话的消息
        self.user_text = user_text  # 记住本次提问
        self.attachments = attachments  # 保存本次提问附带的文件和图片
        self.model = model  # 本轮使用的模型
        self.route = route  # 预检选出的请求线路
        self.api_key = api_key  # 直连模型时使用
        self.root = root if root and root == sessions.workdir(session) else None  # 没选工作目录时不让任务继承其他目录
        self.auto_approve = auto_approve  # 是否允许自动批准文件改动
        self._stop = threading.Event()  # 用户点停止时置位
        self._request_id = 0  # 每次请求确认都要换编号
        self._confirm_event = threading.Event()  # 用来唤醒等用户选择的线程
        self._confirm_result = False  # 没有明确同意前都按拒绝处理

    def stop(self):  # 请求终止当前任务
        self._stop.set()  # 让执行中的工具知道要停
        self._confirm_event.set()  # 如果正等确认，也让它马上醒来

    # 由界面线程提交选择并唤醒等待中的工作线程。
    def resolve_confirm(self, request_id: int, approved: bool):  # 接收用户在确认框里的选择
        if self._request_id != request_id:  # 可能是上一次弹窗迟到的答复
            return  # 忽略过期选择
        self._confirm_result = approved  # 记下是否同意
        self._confirm_event.set()  # 让工作线程继续处理

    # ------------------------------------------------------------------
    # 工作线程等待界面确认；停止信号或超时都会拒绝写入。
    def _confirm(self, name: str, args: dict) -> bool:  # 决定一项操作能否继续
        if self._stop.is_set():  # 任务收到了停止请求
            return False  # 停止后不再批准新操作
        if self.auto_approve and name != "run_command":  # 自动批准只适用于文件修改，命令每次都要问
            return True  # 直接允许这次文件改动
        preview = args.get("path", "")  # 先告诉用户要操作哪个位置
        extra = ""  # 按操作类型补上预览
        if name == "replace_in_file":  # 局部替换时展示修改前后
            old = str(args.get("old_text", ""))[:400]  # 原文最多展示 400 个字符
            new = str(args.get("new_text", ""))[:400]  # 新内容也只取开头一段
            extra = (f"\n\nBefore:\n{old}\n\nAfter:\n{new}" if english() else  # 英文确认框并排说明修改前后的内容
                     f"\n\n原内容：\n{old}\n\n新内容：\n{new}")  # 中文确认框也保留完整的原文和替换内容
        elif name == "write_file":  # 整份文件写入时另作提示
            content = str(args.get("content", ""))  # 取出准备写入的文本
            extra = (f"\n\nWriting {len(content)} characters." if english() else  # 英文提示里注明要写多少个字符
                     f"\n\n将写入 {len(content)} 字符。")  # 中文界面显示同样的写入长度
        self._request_id += 1  # 给这次询问分配新编号
        self._confirm_event.clear()  # 清掉上次的唤醒信号
        self._confirm_result = False  # 不能沿用上一次的同意
        if name == "run_command":  # 运行命令需要单独说明权限
            if english():  # 按窗口语言准备执行前的确认文字
                message = (f"Working directory  {preview}\nTimeout  {args['timeout']}s\n"  # 列出实际运行目录和命令
                           f"Arguments  {json.dumps(args['argv'], ensure_ascii=False)}\n\n"  # 参数单独显示，方便看清每个值
                           "This command may access files outside the workspace and the network. "  # 提醒用户命令可能访问工作目录之外的文件
                           "Output will be sent to the model. Allow once?")  # 运行结果也会作为模型的输入
            else:  # 中文界面用下面这段说明
                message = (f"运行目录  {preview}\n超时  {args['timeout']} 秒\n"  # 先显示本次命令执行的位置
                       f"参数  {json.dumps(args['argv'], ensure_ascii=False)}\n\n"  # 完整列出参数，保留中文
                       "命令可访问工作区外的文件和网络，输出将发送给模型。是否仅允许这一次？")  # 提醒命令能访问的范围和输出去向
        else:  # 其他操作按文件修改来问
            scope = "（全部匹配）" if args.get("replace_all") is True else ""  # 批量替换时特别标出来
            message = f"Agent 请求修改文件{scope}：{preview}{extra}\n\n是否允许？"  # 把修改范围和预览放到一起
            if english():  # 英文文件确认框也要区分替换范围
                scope = " (all matches)" if scope else ""  # 需要全部替换时特别标明
                message = f"File edit requested{scope}: {preview}{extra}\n\nAllow this edit?"  # 告诉用户将要改哪个文件及改动范围
        self.confirm_needed.emit(self._request_id, message)  # 请主窗口显示本次确认
        deadline = time.monotonic() + 180  # 最多等用户三分钟
        while not self._stop.is_set() and time.monotonic() < deadline:  # 任务没停止且还在等待期内
            if self._confirm_event.wait(timeout=0.1):  # 每隔一小段时间检查有没有回复
                return self._confirm_result and not self._stop.is_set()  # 用户同意且任务仍在继续才放行
        return False  # 超时或停止一律不执行

    def run(self):  # 启动本轮智能体任务
        agent = Agent(  # 为本次提问准备执行环境
            root=self.root, model=self.model, route=self.route,  # 带上工作目录和选中的模型线路
            api_key=self.api_key, server_api=self.api, confirm_write=self._confirm, confirm_command=self._confirm,  # 两条线路各取所需，写文件和运行命令都走确认入口
            should_stop=self._stop.is_set,  # 把停止按钮和工具执行连起来
        )  # 智能体已准备好接收提问
        try:  # 任务中断也得保存已经收到的消息
            for event in agent.run(self.session["messages"], self.user_text, self.attachments):  # 把本轮附件和问题一起传给智能体
                if self._stop.is_set():  # 任务收到了停止请求
                    continue  # 停止后不再把迟到的内容发给界面
                kind = event["type"]  # 先区分这次收到了什么
                if kind == "text":  # 模型发来了正文
                    self.text.emit(event["text"])  # 把片段追加到聊天窗口
                elif kind == "tool_call":  # 准备使用某个工具
                    self.tool_call.emit(_describe(event))  # 把工具操作整理成简短说明
                elif kind == "tool_result":  # 工具已经执行完
                    self.tool_result.emit(_short(event["result"]), event["ok"])  # 只向界面展示简短结果和成功状态
                elif kind == "error":  # 智能体主动报告了问题
                    self.error.emit(event["message"])  # 显示具体错误
        except Exception as exc:  # noqa: BLE001  # 出现意外错误也要通知聊天窗口
            self.error.emit(f"运行异常：{exc}")  # 其他运行异常也要让窗口知道
        finally:  # 无论结束原因是什么，都要通知界面收尾
            try:  # 无论如何都试着保存当前对话
                sessions.save(self.session)  # 把最新消息写到本地
            except OSError:  # 磁盘写入失败也要结束忙碌状态
                pass  # 存盘失败也不能让发送按钮一直锁住
            self.finished_ok.emit()  # 通知界面可以再次发送


def _describe(event: dict) -> str:  # 把一次工具调用写成一行提示
    args = event.get("args")  # 取出这次传给工具的参数
    if not isinstance(args, dict):  # 只接受键值对形式的参数
        return f"{event.get('name', '工具')} {str(args)[:100]}"  # 参数格式不对时只展示开头
    if event.get("name") == "run_command":  # 命令要单独显示运行内容
        return ("Run " if english() else "运行 ") + str(args.get("argv", []))[:180]  # 按当前语言显示运行命令的提示
    path = args.get("path") or args.get("query") or ""  # 优先显示文件路径，搜索时显示关键词
    return f"{event.get('name', '工具')} {path}".strip()  # 把操作名和目标拼在一起


# 仅截断展示摘要，原始工具结果仍保留在对话消息中。
def _short(text: str, limit: int = 600) -> str:  # 控制工具结果在界面上的长度
    text = str(text)  # 统一按文字展示
    return text if len(text) <= limit else text[:limit] + "\n…（结果已截断）"  # 短内容原样显示，长内容标明省略
