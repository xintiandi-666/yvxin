"""所有安装包版本及安装、静默安装和更新入口共用一个 Windows 互斥对象。"""

import ctypes
from contextlib import contextmanager
from ctypes import wintypes


@contextmanager
def setup_instance(name=r"Global\YvxinAgent.Setup"):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateMutexW
    create.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    create.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    ctypes.set_last_error(0)
    handle = create(None, False, name)
    error = ctypes.get_last_error()
    if not handle:
        raise ctypes.WinError(error)
    try:
        # 原子创建，句柄随进程退出释放。即使安装器异常结束也不会留下锁文件。
        yield error != 183  # ERROR_ALREADY_EXISTS
    finally:
        kernel.CloseHandle(handle)


def activate_setup():
    user = ctypes.WinDLL("user32")
    user.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user.FindWindowW.restype = wintypes.HWND
    user.IsIconic.argtypes = [wintypes.HWND]
    user.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
    user.SetForegroundWindow.argtypes = [wintypes.HWND]
    for title in ("Yvxin Agent 更新", "Yvxin Agent 安装程序"):
        hwnd = user.FindWindowW(None, title)
        if hwnd:
            if user.IsIconic(hwnd):
                user.ShowWindowAsync(hwnd, 9)  # SW_RESTORE
            user.SetForegroundWindow(hwnd)
            return
