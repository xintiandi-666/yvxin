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
import time  # 短暂等待先启动的进程准备好接收消息
import traceback  # 保留出错时的调用过程
from logging.handlers import RotatingFileHandler  # 日志写满后换文件，保留最近几份

from PyQt5.QtCore import QLockFile, Qt, QTimer  # 用文件锁控制单实例，用定时器安排窗口切换
from PyQt5 import sip  # 判断 Qt 对象有没有被销毁
from PyQt5.QtGui import QIcon  # 加载窗口图标
from PyQt5.QtNetwork import QLocalServer, QLocalSocket  # 让重复启动的程序能通知已有窗口
from PyQt5.QtWidgets import QApplication, QMessageBox  # 创建应用和提示框

from app import settings as app_settings  # 读取桌面端的偏好设置
from app.i18n import tr  # 切换登录状态时也使用当前语言
from app.paths import ICON_PATH, data_dir, log_dir  # 从应用数据目录取得实例锁和图标需要的路径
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
        self.login = None  # 登录窗口稍后创建
        self.main = None  # 登录成功前还没有主窗口

    def start(self):  # 启动界面流程
        self.show_login()  # 先让登录窗口检查版本和登录状态

    def show_login(self):  # 打开一个新的登录窗口
        if self.login is not None:  # 已经有登录窗口时直接复用
            activate_window(self.login)  # 把原来的登录窗口唤到前台
            return  # 避免重复打开两个登录窗口
        self.login = LoginWindow(app_settings.load())  # 第一次登录或退出账号后才创建新窗口
        self.login.setAttribute(Qt.WA_DeleteOnClose)  # 关闭后交给 Qt 销毁，防止旧窗口残留
        self.login.login_success.connect(self.open_main)  # 收到登录结果后再进入主界面
        self.login.show()  # 让用户看到登录页

    def open_main(self, payload, api):  # 登录通过，准备展示工作区
        login = self.login  # 暂存这次登录使用的窗口
        if login is None or self.main is not None or login._closed:  # 忽略已经处理过的登录回调
            return  # 不能重复创建主窗口
        window = MainWindow(api, payload, app_settings.load())  # 用刚取得的登录信息创建聊天窗口
        window.logout_requested.connect(self.logout)  # 主动退出登录时回到登录界面
        window.session_ended.connect(self._return_to_login)  # 登录过期也由控制器统一收尾
        self.main = window  # 记下当前有效的主窗口
        window.show()  # 先显示主窗口，避免切换时应用退出
        self.login = None  # 清除对旧登录窗口的引用
        login.close()  # 主窗口就绪后再关闭登录窗口
        # 主窗口已可见，旧窗口的延迟销毁不应再影响本轮或下一轮登录。
        QTimer.singleShot(0, lambda: activate_window(window)  # 等当前一轮窗口事件结束后再把主界面置前
                          if self.main is window and not sip.isdeleted(window) else None)  # 只操作仍然有效的当前窗口
        logger.info("main window opened")  # 记下进入主界面的时间，方便排查重复启动

    def logout(self):  # 用户退出当前账号
        if self.main is None:  # 主窗口已关闭时不必重复退出
            return  # 忽略迟到的退出通知
        window = self.main  # 保留旧窗口，稍后还要释放它
        self.main = None  # 清掉主界面引用，让下一次登录可以正常创建
        self.show_login()  # 先把登录窗口显示出来
        window.close()  # 随后关闭旧的聊天窗口
        window.deleteLater()  # 等本轮事件处理完再释放窗口
        logger.info("logged out")  # 把退出动作记进日志

    def _return_to_login(self, message):  # 处理服务端通知的登录失效
        self.logout()  # 同样先回到登录页
        self.login._copy(self.login.status, message)  # 把登录失效的原因显示在登录页
        if not message.startswith(("账户已注销", "Your account was deleted")):  # 按提示内容决定还要不要单独弹窗
            QMessageBox.information(self.login, tr("登录已失效"), tr(message))  # 用当前语言说明登录状态的变化


def _excepthook(exc_type, exc_value, tb):  # 统一处理没有被其他地方接住的异常
    text = "".join(traceback.format_exception(exc_type, exc_value, tb))  # 整理错误类型和完整调用过程
    logger.error("unhandled exception:\n%s", text)  # 把排查细节写进日志
    QMessageBox.critical(None, "程序异常", f"发生未处理的错误：\n{exc_value}\n\n日志位置：{log_dir()}")  # 弹窗里给用户看原因和日志位置


SINGLE_INSTANCE_NAME = "YvxinAgent-SingleInstance"  # 同一台机器上的程序靠这个名字互相联系


def _notify_existing_instance(attempts=1) -> bool:  # 尝试通知已经运行的客户端显示窗口
    """已有实例在运行时，通知它置顶并退出当前进程。"""  # 第二次启动只负责唤醒已运行的程序
    for attempt in range(attempts):  # 第一次启动可能还没来得及监听，允许重试
        if attempt:  # 第一次连接不必等待
            time.sleep(0.05)  # 后面的尝试之间留五十毫秒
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
    if not server.listen(SINGLE_INSTANCE_NAME):  # 尝试监听其他进程发来的激活请求
        raise RuntimeError(server.errorString())  # 监听失败时保留本地服务给出的原因

    def activate():  # 收到另一次启动请求就唤起窗口
        connection = server.nextPendingConnection()  # 取出正在等待处理的连接
        if connection is not None:  # 确实有进程连了进来
            connection.disconnectFromServer()  # 处理完激活请求就断开本次连接
            connection.deleteLater()  # 让 Qt 在事件结束后回收连接对象
        window = None  # 先看哪个窗口正在显示
        if controller.main is not None and controller.main.isVisible():  # 已经进入主界面
            window = controller.main  # 优先唤起主窗口
        elif controller.login is not None and controller.login.isVisible():  # 还停留在登录页
            window = controller.login  # 这时唤起登录窗口
        if window is not None:  # 找到可见的界面
            activate_window(window)  # 把它带到用户眼前

    server.newConnection.connect(activate)  # 下次有人连接时执行上面的唤醒逻辑
    return server  # 让应用持有监听对象，避免提前释放


def _run_instance(app):  # 只有取得单实例资格的进程才进入主界面
    # Windows 允许多个服务监听同名管道。先原子占位，再创建窗口和启动登录请求。
    lock = QLockFile(str(data_dir() / "desktop.lock"))  # 锁文件放在当前用户的数据目录里
    lock.setStaleLockTime(0)  # 长时间运行的实例不能因锁文件老化而失效。
    if not lock.tryLock(0):  # 立即试着拿锁，不阻塞界面启动
        if lock.error() != QLockFile.LockFailedError:  # 区分别人已经拿锁和文件系统本身出错
            raise RuntimeError("Cannot lock the application data directory")  # 锁文件无法使用时不要冒险再开一个实例
        if _notify_existing_instance(attempts=40):  # 尝试唤回已经启动的程序
            logger.info("activated existing instance")  # 记录这次只激活了旧窗口
            return 0  # 当前进程到这里就可以退出
        # 如果前一个实例恰好已经退出，重新竞争一次；绝不在无锁情况下打开登录页。
        if not lock.tryLock(0):  # 连接期间旧实例可能刚好退出，再试一次拿锁
            logger.warning("another instance is still starting or busy")  # 仍被占用说明另一个进程还在启动
            return 0  # 让先启动的进程继续，当前进程退出
    try:  # 进入持锁区，后面任何一步失败都要释放锁
        # 兼容尚未退出的旧版客户端，它们只有本地通信管道。
        if _notify_existing_instance():  # 兼容已经运行但没有使用这把锁的旧版本
            return 0  # 原窗口能响应就不需要再启动
        controller = Controller(app)  # 创建负责登录和主窗口切换的控制器
        server = _install_single_instance(controller)  # 显示第一个窗口前就开始接收重复启动通知
        try:  # 确保退出时关闭本地监听服务
            controller.start()  # 现在才进入登录或自动登录流程
            return app.exec_()  # 运行 Qt 事件循环并保留退出码
        finally:  # 窗口都关掉后开始清理监听服务
            server.close()  # 不再接收新的窗口激活请求
    finally:  # 即使启动过程中抛错也要释放实例锁
        lock.unlock()  # 允许用户下次重新打开程序


def main():  # 在显示登录窗口前先确认本机是否已经启动
    # PyQt5 默认关闭高 DPI 缩放：在 125% / 150% 缩放的显示器上，
    # 界面仍按 96 DPI 渲染，字体明显偏小。这两行必须在 QApplication 之前调用。
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)  # 让界面适应高分辨率屏幕
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)  # 图标也随屏幕像素密度调整

    app = QApplication(sys.argv)  # 把启动参数交给 Qt
    app.setApplicationName("Yvxin Agent")  # 设置系统看到的应用名
    app.setOrganizationName("huangyvxin")  # 标明应用所属组织
    app.setWindowIcon(QIcon(str(ICON_PATH)))  # 所有窗口共用程序图标
    current = app_settings.load()  # 读取上次保存的外观偏好
    app.setStyleSheet(stylesheet(current.get("theme", "dark"),  # 让应用刚启动时就使用保存的主题和缩放比例
                                 app_settings.font_scale(current)))  # 同时套用用户设置的字号
    app.setQuitOnLastWindowClosed(True)  # 关掉最后一个窗口时退出
    sys.excepthook = _excepthook  # 把未处理的错误交给统一入口
    logger.info("client %s starting", APP_VERSION)  # 记下本次启动的客户端版本

    sys.exit(_run_instance(app))  # 将单实例启动流程的退出码交还给系统


if __name__ == "__main__":  # 直接运行这个文件时才启动
    main()  # 运行客户端
