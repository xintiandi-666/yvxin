"""Yvxin Agent 客户端入口。"""  # 从这里启动桌面程序

# 应用入口：先配置日志和单实例通信，再由 Controller 管理登录窗口与主窗口的切换。

# ---------------------------------------------------------------------------
# 必须在导入 requests / urllib3 之前执行：
# 系统若设置了 SSLKEYLOGFILE 但指向不可写路径（例如 C:\sslkeys.log），
# urllib3 初始化 SSLContext 时会直接抛 PermissionError，导致程序无法启动。
# ---------------------------------------------------------------------------
import os  # 检查系统设置的调试日志路径

_keylog = os.environ.get("SSLKEYLOGFILE")  # 查看系统是否指定了 TLS 调试日志
if _keylog:  # 配置过日志文件才检查
    try:  # 先试试这个路径能否写入
        with open(_keylog, "ab"):  # 只尝试追加打开，保留已有内容
            pass  # 只检查能否打开，不往日志里写内容
    except OSError:  # 日志路径不可写
        os.environ.pop("SSLKEYLOGFILE", None)  # 本次运行忽略这个设置，避免网络库启动失败

import logging  # 记录运行情况和异常
import sys  # 读取启动参数，接管未处理的异常
import traceback  # 保留出错时的调用过程
from logging.handlers import RotatingFileHandler  # 日志写满后换文件，保留最近几份

from PyQt5.QtCore import Qt, QTimer  # 用定时器等新窗口显示后再激活
from PyQt5 import sip  # 判断 Qt 对象有没有被销毁
from PyQt5.QtGui import QIcon  # 加载窗口图标
from PyQt5.QtNetwork import QLocalServer, QLocalSocket  # 让重复启动的程序能通知已有窗口
from PyQt5.QtWidgets import QApplication, QMessageBox  # 创建应用和提示框

from app import settings as app_settings  # 读取桌面端的偏好设置
from app.paths import ICON_PATH, log_dir  # 找程序图标和日志目录
from app.ui.login_window import LoginWindow  # 登录时显示这个窗口
from app.ui.main_window import MainWindow  # 登录成功后进入主窗口
from app.ui.styles import stylesheet  # 按当前主题生成界面样式
from app.ui.activation import activate_window  # 把已有窗口调到前台
from app.version import APP_VERSION  # 读取客户端版本


def setup_logging():  # 准备客户端自己的日志
    handler = RotatingFileHandler(log_dir() / "client.log", maxBytes=2 * 1024 * 1024,  # 每个日志文件最多约 2 MB
                                  backupCount=2, encoding="utf-8")  # 留两份旧日志，用 UTF-8 保存中文
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))  # 每条记录带上时间、级别和正文
    logger = logging.getLogger("yvxin-agent")  # 应用各模块共用这个名字
    logger.setLevel(logging.INFO)  # 记录一般运行信息和更严重的问题
    logger.addHandler(handler)  # 让日志写进刚才准备的文件
    return logger  # 供启动和异常处理使用


logger = setup_logging()  # 窗口打开前就开始记日志


class Controller:  # 管理登录窗口与主窗口的切换
    def __init__(self, app: QApplication):  # 接收已经创建好的 Qt 应用
        self.app = app  # 所有窗口关闭后用它退出程序
        self.settings = app_settings.load()  # 读取本机保存的设置
        self.login = None  # 登录窗口稍后创建
        self.main = None  # 登录成功前还没有主窗口
        self.transitioning = False  # 切换窗口期间不要误判成退出

    def start(self):  # 启动界面流程
        self.show_login()  # 先让登录窗口检查版本和登录状态

    def show_login(self):  # 打开一个新的登录窗口
        self.login = LoginWindow(app_settings.load())  # 重新读取设置，避免沿用旧地址
        self.login.login_success.connect(self.open_main)  # 登录成功就打开主窗口
        self.login.destroyed.connect(self._login_destroyed)  # 登录窗口销毁时检查是否该退出
        self.login.show()  # 让用户看到登录页

    def open_main(self, payload, api):  # 登录通过，准备展示工作区
        self.transitioning = True  # 暂时别因旧窗口关闭而退出
        self.main = MainWindow(api, payload, app_settings.load())  # 把账号、接口和最新偏好交给主窗口
        self.main.logout_requested.connect(self.logout)  # 接收用户主动退出登录的请求
        self.main.session_ended.connect(self._return_to_login)  # 登录过期时回到登录页
        self.main.destroyed.connect(self._main_destroyed)  # 窗口销毁后检查是否还有其他界面
        self.main.show()  # 先显示主窗口
        if self.login:  # 原来的登录窗口还在
            self.login.close()  # 现在可以关掉登录页了
            self.login = None  # 不再保留旧窗口引用
        # 先关闭登录窗口，再在窗口创建事件处理完毕后提升主窗口。
        # 否则关闭旧窗口可能把刚取得的焦点又交回浏览器。
        window = self.main  # 记住这次刚创建的窗口
        QTimer.singleShot(0, lambda: activate_window(window)  # 等 Qt 处理完显示事件再把窗口调到前台
                          if not sip.isdeleted(window) else None)  # 回调执行前确认窗口还在
        self.transitioning = False  # 切换完成，恢复正常退出逻辑
        logger.info("main window opened: %s", payload.get("account", {}).get("email"))  # 记下哪个账号进入了主窗口

    def logout(self):  # 用户退出当前账号
        self.transitioning = True  # 先标记正在切换界面
        self.show_login()  # 重新显示登录窗口
        if self.main:  # 主窗口还没销毁
            self.main.close()  # 关闭原账号的界面
            self.main = None  # 清掉主窗口引用
        self.transitioning = False  # 允许关闭登录窗口后正常退出
        logger.info("logged out")  # 把退出动作记进日志

    def _return_to_login(self, message):  # 处理服务端通知的登录失效
        self.logout()  # 同样先回到登录页
        self.login.status.setText(message)  # 把失效原因留在状态栏
        QMessageBox.information(self.login, "登录已失效", message)  # 弹窗提醒用户需要重新登录

    def _login_destroyed(self, *_):  # 登录窗口被销毁时会来到这里
        if not self.transitioning and not self.main:  # 没有在切换窗口，也没有主界面
            self.app.quit()  # 整个客户端可以退出

    def _main_destroyed(self, *_):  # 主窗口被销毁时检查是否退出
        if not self.transitioning and not self.login:  # 只有登录界面也不在时才真正退出
            self.app.quit()  # 结束应用的事件循环


def _excepthook(exc_type, exc_value, tb):  # 统一处理没有被其他地方接住的异常
    text = "".join(traceback.format_exception(exc_type, exc_value, tb))  # 整理错误类型和完整调用过程
    logger.error("unhandled exception:\n%s", text)  # 把排查细节写进日志
    QMessageBox.critical(None, "程序异常", f"发生未处理的错误：\n{exc_value}\n\n日志位置：{log_dir()}")  # 弹窗里给用户看原因和日志位置


SINGLE_INSTANCE_NAME = "YvxinAgent-SingleInstance"  # 同一台机器上的程序靠这个名字互相联系


def _notify_existing_instance() -> bool:  # 看看是否已经开着一个客户端
    """已有实例在运行时，通知它置顶并退出当前进程。"""  # 有旧窗口就请它显示出来
    for _ in range(8):  # 多试几次，给另一个进程留出启动时间
        socket = QLocalSocket()  # 建立本机进程间连接
        socket.connectToServer(SINGLE_INSTANCE_NAME)  # 查找同名的客户端监听端
        if socket.waitForConnected(200):  # 每次最多等 200 毫秒
            socket.write(b"show")  # 请已有实例显示窗口
            socket.flush()  # 立即送出这条通知
            socket.waitForBytesWritten(300)  # 稍等消息写完
            socket.disconnectFromServer()  # 用完就断开连接
            return True  # 新进程可以退出了
        socket.abort()  # 没有连上，放弃这次连接
    return False  # 暂时没有发现其他实例


def _install_single_instance(controller):  # 监听后来启动的客户端
    server = QLocalServer()  # 创建本机通信端点
    QLocalServer.removeServer(SINGLE_INSTANCE_NAME)  # 清理异常退出可能留下的同名记录
    if not server.listen(SINGLE_INSTANCE_NAME):  # 尝试占用这个监听名称
        return server  # 监听失败时也把对象交还上层

    def activate():  # 收到另一次启动请求就唤起窗口
        connection = server.nextPendingConnection()  # 取出正在等待处理的连接
        if connection is not None:  # 确实有进程连了进来
            connection.waitForReadyRead(200)  # 稍等通知到达
            connection.readAll()  # 读完这次消息
            connection.disconnectFromServer()  # 不需要保持长连接
        window = None  # 先看哪个窗口正在显示
        if controller.main is not None and controller.main.isVisible():  # 已经进入主界面
            window = controller.main  # 优先唤起主窗口
        elif controller.login is not None and controller.login.isVisible():  # 还停留在登录页
            window = controller.login  # 这时唤起登录窗口
        if window is not None:  # 找到可见的界面
            activate_window(window)  # 把它带到用户眼前

    server.newConnection.connect(activate)  # 下次有人连接时执行上面的唤醒逻辑
    return server  # 让应用持有监听对象，避免提前释放


def main():  # 程序启动的主要步骤
    # PyQt5 默认关闭高 DPI 缩放：在 125% / 150% 缩放的显示器上，
    # 界面仍按 96 DPI 渲染，字体明显偏小。这两行必须在 QApplication 之前调用。
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)  # 让界面适应高分辨率屏幕
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)  # 图标也随屏幕像素密度调整

    app = QApplication(sys.argv)  # 把启动参数交给 Qt
    app.setApplicationName("Yvxin Agent")  # 设置系统看到的应用名
    app.setOrganizationName("huangyvxin")  # 标明应用所属组织
    app.setWindowIcon(QIcon(str(ICON_PATH)))  # 所有窗口共用程序图标
    current = app_settings.load()  # 读取上次保存的外观偏好
    app.setStyleSheet(stylesheet(current.get("theme", "light"),  # 按选中的主题生成样式
                                 app_settings.font_scale(current)))  # 同时套用用户设置的字号
    app.setQuitOnLastWindowClosed(True)  # 关掉最后一个窗口时退出
    sys.excepthook = _excepthook  # 把未处理的错误交给统一入口
    logger.info("client %s starting", APP_VERSION)  # 记下本次启动的客户端版本

    if _notify_existing_instance():  # 如果另一个窗口已经在运行
        logger.info("another instance is running, activated it and exited")  # 记录这次重复启动
        sys.exit(0)  # 当前进程正常退出

    controller = Controller(app)  # 交给控制器管理窗口
    controller.start()  # 启动登录流程
    single_server = _install_single_instance(controller)  # noqa: F841  保持引用
    sys.exit(app.exec_())  # 进入事件循环，关闭后返回退出码


if __name__ == "__main__":  # 直接运行这个文件时才启动
    main()  # 运行客户端
