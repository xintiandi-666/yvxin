"""用户完成登录或再次打开程序时，将主窗口恢复到前台。"""  # 把已经打开的主窗口带回用户眼前

import ctypes  # 调用 Windows 提供的窗口函数
import logging  # 记录窗口激活失败的原因
import sys  # 判断当前系统是否为 Windows
from ctypes import wintypes  # 使用 Windows 的句柄和布尔类型

from PyQt5.QtWidgets import QApplication  # 通过 Qt 在任务栏提醒用户


def _raise_native(hwnd):  # 按系统窗口句柄请求前台显示
    """短暂提升 Z 序后立即撤销置顶，不让客户端永久遮挡其他应用。"""  # 只借用一下置顶状态，以免挡住其他程序
    user32 = ctypes.WinDLL("user32", use_last_error=True)  # 加载管理窗口的系统库并保留错误信息
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND,  # 前两个参数指定目标窗口和层级位置
                                   ctypes.c_int, ctypes.c_int, ctypes.c_int,  # 接下来是横坐标、纵坐标和宽度
                                   ctypes.c_int, wintypes.UINT]  # 最后是高度和控制标记
    user32.SetWindowPos.restype = wintypes.BOOL  # 用布尔值表示位置设置是否成功
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]  # 前台切换只需要目标窗口的句柄
    user32.SetForegroundWindow.restype = wintypes.BOOL  # 返回系统是否同意切换
    # NOMOVE | NOSIZE：保留窗口位置、尺寸和最大化状态。
    flags = 0x0002 | 0x0001  # 只改变前后顺序，保持位置和尺寸不动
    try:  # 即使提升失败也要执行后续清理
        user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, flags)  # 临时把窗口放到最前面
    finally:  # 无论前一步结果如何
        user32.SetWindowPos(hwnd, -2, 0, 0, 0, 0, flags)  # 立即取消置顶，让用户可以切换到别的窗口
    return bool(user32.SetForegroundWindow(hwnd))  # 向系统申请焦点，并返回申请结果


def activate_window(window):  # 登录完成或再次启动时唤起现有窗口
    """恢复最小化窗口并请求焦点；系统拒绝焦点时以任务栏提醒兜底。"""  # 抢不到焦点时改为在任务栏提醒
    if window.isMinimized():  # 如果用户之前把窗口最小化了
        window.showNormal()  # 先把它还原到桌面
    else:  # 窗口仍在正常显示或最大化时
        window.show()  # 保持原有窗口状态并显示
    window.raise_()  # 把窗口提到同级窗口前方
    window.activateWindow()  # 让 Qt 尝试把键盘焦点交给它
    if sys.platform == "win32":  # 仅在 Windows 上额外调用系统接口
        try:  # 系统功能不可用时仍能继续运行
            if not _raise_native(int(window.winId())):  # 如果系统没有同意激活这个窗口
                QApplication.alert(window, 3000)  # 让任务栏提醒用户三秒
        except (OSError, AttributeError):  # 处理调用失败或接口不存在的情况
            logging.getLogger("yvxin-agent").exception("无法提升主窗口到前台")  # 留下异常信息，便于排查系统差异
            QApplication.alert(window, 3000)  # 仍通过任务栏告诉用户窗口已就绪
