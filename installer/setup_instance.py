"""所有安装包版本及安装、静默安装和更新入口共用一个 Windows 互斥对象。"""  # 不同版本的安装器共用一个运行标记

import ctypes  # 调用 Windows 提供的窗口和进程接口
from contextlib import contextmanager  # 离开安装流程时自动清理句柄
from ctypes import wintypes  # 用 Windows 对应的参数类型传值


@contextmanager  # 让调用方可以用 with 管理互斥对象
def setup_instance(name=r"Global\YvxinAgent.Setup"):  # 所有安装入口都使用相同的互斥对象名
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)  # 获取支持读取系统错误码的内核接口
    create = kernel.CreateMutexW  # 找到创建互斥对象的函数
    create.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]  # 按系统要求传入权限、占用标记和名称
    create.restype = wintypes.HANDLE  # 让系统返回完整的句柄值
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]  # 关闭时也按句柄类型传参
    ctypes.set_last_error(0)  # 清掉上一次系统调用留下的错误
    handle = create(None, False, name)  # 尝试创建或打开同名互斥对象
    error = ctypes.get_last_error()  # 立即记录系统返回的状态
    if not handle:  # 检查是否拿到了有效句柄
        raise ctypes.WinError(error)  # 创建失败时保留系统提供的原因
    try:  # 无论安装流程如何结束都要释放资源
        # 原子创建，句柄随进程退出释放。即使安装器异常结束也不会留下锁文件。
        yield error != 183  # ERROR_ALREADY_EXISTS
    finally:  # 正常退出和抛出异常都走到这里
        kernel.CloseHandle(handle)  # 关闭本进程持有的句柄


def activate_setup():  # 重复运行时尝试唤回之前的安装窗口
    user = ctypes.WinDLL("user32")  # 取得窗口管理接口
    user.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]  # 按窗口类名和标题查找窗口
    user.FindWindowW.restype = wintypes.HWND  # 查询结果是窗口句柄
    user.IsIconic.argtypes = [wintypes.HWND]  # 检查窗口是否最小化需要传入句柄
    user.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]  # 还原窗口时还要指定显示方式
    user.SetForegroundWindow.argtypes = [wintypes.HWND]  # 前台切换操作接收目标窗口句柄
    for title in ("Yvxin Agent 更新", "Yvxin Agent 安装程序"):  # 安装和更新窗口都可能已经打开
        hwnd = user.FindWindowW(None, title)  # 查找标题匹配的现有窗口
        if hwnd:  # 只对实际找到的窗口操作
            if user.IsIconic(hwnd):  # 先判断要不要从任务栏还原
                user.ShowWindowAsync(hwnd, 9)  # SW_RESTORE
            user.SetForegroundWindow(hwnd)  # 请求系统把已有窗口调到前台
            return  # 唤回一个窗口后就不再查找
