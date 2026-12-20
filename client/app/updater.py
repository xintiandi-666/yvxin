"""根据已验签的发行信息下载并校验 Windows 安装程序。"""  # 文件校验通过后才能交给安装器

import hashlib  # 给安装包计算 SHA-256 校验值
import os  # 请求 Windows 启动安装器
from pathlib import Path  # 定位缓存的安装包和已安装程序
import re  # 用正则表达式检查文本格式
import subprocess  # 启动外部程序
import sys  # 查找当前正在运行的程序文件
import tempfile  # 创建临时文件，写完后再替换正式文件
import threading  # 在后台工作时也能接收停止请求
from urllib.parse import urljoin, urlsplit  # 拆分网址，检查协议和主机名

import requests  # 发送 HTTP 请求
from PyQt5.QtCore import QObject, QRunnable, pyqtSignal  # 在后台下载，用信号把进度送回窗口

from .paths import data_dir  # 找到本机存放数据的位置


class UpdateSignals(QObject):  # 下载线程用这些信号通知界面
    progress = pyqtSignal(int, str)  # 带回百分比和进度文字
    ready = pyqtSignal(str)  # 下载完成后给出安装包路径
    failed = pyqtSignal(str)  # 失败时带上原因


class UpdateDownload(QRunnable):  # 把下载放在后台，登录窗口仍能响应
    def __init__(self, base_url, release):  # 传入服务器地址和发行信息
        super().__init__()  # 先初始化 Qt 后台任务
        self.signals = UpdateSignals()  # 每次下载单独通知进度
        self.base_url = base_url  # 用来补全相对下载地址
        self.release = release  # 里面有下载链接和预期校验值
        self.cancelled = threading.Event()  # 界面可以通过这个标记取消任务

    def run(self):  # 线程池从这里开始工作
        try:  # 根据出错的环节给出不同提示
            path = self.download()  # 下载并核对文件
            if path and not self.cancelled.is_set():  # 任务取消后不再通知安装
                self.signals.ready.emit(str(path))  # 把可用的安装包路径发给界面
        except requests.RequestException:  # 网络连接中断
            self.signals.failed.emit("下载中断，请检查网络后重试。")  # 提示检查网络后重试
        except OSError:  # 创建或写入文件时出错
            self.signals.failed.emit("无法保存更新，请检查磁盘空间和目录权限。")  # 提示检查空间和写入权限
        except ValueError as exc:  # 发行信息或安装包校验有误
            self.signals.failed.emit(str(exc))  # 直接显示具体原因

    def download(self):  # 获取可信的安装文件
        expected = self.release.get("sha256")  # 取发行记录里给出的校验值
        target = self.release.get("download_url")  # 取安装包链接
        if not isinstance(expected, str) or not re.fullmatch("[a-fA-F0-9]{64}", expected):  # SHA-256 应该有 64 个十六进制字符
            raise ValueError("发行信息缺少有效的 SHA-256 校验值，请联系管理员。")  # 没有可靠的对照值就不下载
        if not isinstance(target, str) or not target:  # 还要有可用的链接
            raise ValueError("发行信息缺少下载地址。")  # 提示补全发行信息
        url = urljoin(self.base_url + "/", target)  # 相对路径按当前服务地址补齐
        if urlsplit(url).scheme not in ("http", "https"):  # 只接受网页下载地址
            raise ValueError("更新地址无效。")  # 拒绝其他协议

        cache = data_dir() / "updates"  # 更新文件放在用户自己的目录
        cache.mkdir(exist_ok=True)  # 第一次更新时建好目录
        setup = cache / "YvxinAgent-Setup.exe"  # 验证过的文件用这个固定名称
        # 取消管理员确认后再次点击更新，可复用校验通过的缓存。
        if setup.is_file():  # 之前可能已经下载过
            with setup.open("rb") as source:  # 按二进制读取旧包
                cached = hashlib.sha256()  # 准备重新计算校验值
                for chunk in iter(lambda: source.read(1024 * 1024), b""):  # 每次读 1 MB，节省内存
                    cached.update(chunk)  # 把这一块也算进去
                if cached.hexdigest() == expected.lower():  # 跟本次发布的校验值完全一样
                    return setup  # 直接复用，不重复下载

        digest = hashlib.sha256()  # 新下载的内容重新计算摘要
        received = 0  # 从零开始统计下载字节
        last_percent = -1  # 还没向界面报告过进度
        with tempfile.TemporaryDirectory(dir=cache) as folder:  # 临时目录用完后自动清理
            partial = Path(folder) / "setup.part"  # 没下完的文件不能当安装包用
            with requests.get(url, stream=True, timeout=(6, 20)) as response, partial.open("wb") as out:  # 边接收边写盘，避免一次占用大量内存
                response.raise_for_status()  # 服务器报错就停止写入
                total = int(response.headers.get("Content-Length") or 0)  # 服务器没给大小时记为零
                for chunk in response.iter_content(256 * 1024):  # 每次接收最多 256 KB
                    if self.cancelled.is_set():  # 用户取消了这次更新
                        return None  # 退出时临时文件会被清理
                    out.write(chunk)  # 把这一块写到磁盘
                    digest.update(chunk)  # 同步更新校验值
                    received += len(chunk)  # 累计实际收到的字节
                    if received > 1024 ** 3:  # 限制异常大的下载
                        raise ValueError("安装包超过 1 GB，请检查发行信息。")  # 超出限制就终止
                    percent = min(100, received * 100 // total) if total else -1  # 已知总大小才算百分比
                    if percent != last_percent or not total:  # 百分比变化或总量未知时更新界面
                        text = f"正在下载  {received / 1048576:.1f} MB"  # 先显示已经下载多少
                        if total:  # 知道完整大小时可以多显示两项
                            text += f" / {total / 1048576:.1f} MB  ·  {percent}%"  # 补上总量和进度
                        self.signals.progress.emit(percent, text)  # 通知界面刷新进度条
                        last_percent = percent  # 记住上次显示的百分比
            if not received or digest.hexdigest() != expected.lower():  # 空文件或摘要不同都不能安装
                raise ValueError("安装包校验失败，请重新检查版本。")  # 让用户重新检查版本
            partial.replace(setup)  # 校验通过才替换缓存里的安装包
        return setup  # 返回可以启动的安装文件


def start_update(setup, version):  # 请 Windows 启动升级安装
    """只对已安装的客户端请求系统提权，取消 UAC 时保留登录窗口。"""  # 管理员授权由系统询问
    exe = Path(sys.executable).resolve()  # 找出当前程序实际所在的位置
    if not getattr(sys, "frozen", False) or exe.name.lower() != "yvxinagent.exe":  # 防止从源码调试环境启动覆盖安装
        raise ValueError("请从已安装的 Yvxin Agent 中执行更新。")  # 提示从正式客户端发起更新
    args = subprocess.list2cmdline(["--update", str(exe.parent), version])  # 把原安装目录和目标版本传给安装器
    os.startfile(setup, "runas", args, str(exe.parent))  # 请求管理员权限，在原目录启动安装
