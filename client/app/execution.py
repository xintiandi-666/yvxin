"""获批后启动本地进程。工作目录只决定起点，进程拥有当前用户权限。"""  # 执行前要让用户看到具体命令
import os  # 按操作系统选择停止进程的方式
import shutil  # 查出命令实际对应的程序
import signal  # 给进程发停止信号
import subprocess  # 启动外部程序
import threading  # 另开线程读取命令输出，避免日志堵住进程
import time  # 给命令计时，控制检查间隔
from pathlib import Path  # 核对程序和启动目录的位置


class ToolError(Exception):  # 调用方据此识别工具失败
    pass  # 直接沿用普通异常的错误消息


def _stop_tree(proc):  # 停掉命令和它启动的子进程
    if os.name == "nt":  # Windows 用系统自带的工具
        taskkill = Path(os.environ["SystemRoot"]) / "System32" / "taskkill.exe"  # 从系统目录找到 taskkill
        subprocess.run([str(taskkill), "/PID", str(proc.pid), "/T", "/F"],  # 按进程号强制结束整棵进程树
                       capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)  # 收起输出，也不弹命令窗口
    else:  # 其他系统按进程组停止
        try:  # 进程有可能刚好自己结束
            os.killpg(proc.pid, signal.SIGKILL)  # 向整组进程发停止信号
        except ProcessLookupError:  # 进程已经退出了
            pass  # 进程已经不在，无需再发信号
    if proc.poll() is None:  # 主进程如果还在运行
        proc.kill()  # 再单独结束它
    proc.wait()  # 等系统收回进程资源


def run_command(argv, cwd, timeout, approve, stopped):  # 先核对参数，再请用户批准
    if (not isinstance(argv, list) or not argv or not argv[0]  # 必须提供非空的参数列表，第一项是程序名
            or any(not isinstance(a, str) or not a.isprintable() for a in argv)  # 含有不可打印字符的参数会被拒绝
            or sum(len(a)+1 for a in argv) > 2048 or not cwd.is_dir()  # 限制总长度，同时检查工作目录
            or type(timeout) is not int or not 1 <= timeout <= 300):  # 只允许 1 到 300 秒的整数超时
        raise ToolError("请使用有效参数数组、目录和 1–300 秒的超时")  # 告诉模型该怎样传参
    if not approve or stopped():  # 无法请求确认或任务已停
        raise ToolError("未获得命令执行许可")  # 不启动任何程序
    program = argv[0]  # 第一项是要运行的程序
    if Path(program).name != program:  # 程序名里还带了目录
        program = str((cwd / program).resolve())  # 从工作目录算出完整位置
    exe = shutil.which(program)  # 查找系统实际会运行的文件
    if not exe or (os.name == "nt" and Path(exe).suffix.lower() != ".exe"):  # Windows 上只接受找到的 exe 文件
        raise ToolError("找不到可执行程序，请使用已安装的可执行文件")  # 提示检查程序是否安装
    cmd = [str(Path(exe).resolve()), *argv[1:]]  # 把真实路径和其余参数放在一起
    if not approve("run_command", dict(argv=cmd, path=str(cwd), timeout=timeout)) or stopped():  # 让用户核对完整命令、目录和等待时间
        raise ToolError("用户未批准命令，不要重试或绕过")  # 被拒绝后立即停下
    env = {k: v for k, v in os.environ.items()  # 从当前进程复制环境变量
           if not any(x in k.upper() for x in ("TOKEN", "PASSWORD", "SECRET", "API_KEY", "SMTP"))}  # 滤掉名称中含常见敏感字样的变量
    env["PYTHONIOENCODING"] = "utf-8"  # 让 Python 子进程按 UTF-8 输出
    proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL,  # 在指定目录启动，关闭交互输入
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,  # 标准输出和错误合并读取
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),  # Windows 下隐藏命令窗口
                            start_new_session=os.name != "nt")  # 其他平台单开会话，方便整组停止
    # 连续排空管道，内存只保留首尾，避免大量编译日志阻塞子进程。
    head, tail = bytearray(), bytearray()  # 分别保存输出开头和末尾

    def drain():  # 持续读取，避免管道塞满
        with proc.stdout as stream:  # 读完自动关闭管道
            while block := stream.read1(8192):  # 每次最多读 8 KB
                n = min(len(block), 4096 - len(head))  # 计算开头还能装多少字节
                head.extend(block[:n])  # 最前面的 4 KB 优先留下
                tail.extend(block[n:])  # 其余内容暂存到尾部
                if len(tail) > 8192:  # 尾部太长就裁掉中间部分
                    tail[:] = b"\n... [truncated] ...\n" + tail[-8000:]  # 加上省略标记，留下最近的输出

    reader = threading.Thread(target=drain, daemon=True)  # 单开线程收日志，不耽误检查停止请求
    reader.start()  # 马上开始读取
    deadline = time.monotonic() + timeout  # 用不受系统调时影响的时钟计时
    reason = ""  # 正常退出时没有中断原因
    while proc.poll() is None:  # 只要命令还在运行就继续检查
        if stopped() or time.monotonic() >= deadline:  # 用户取消或超过时限
            reason = "用户停止" if stopped() else "运行超时"  # 区分手动停止和运行超时
            _stop_tree(proc)  # 连带子进程一起停掉
            break  # 停掉命令后就不用再等了
        time.sleep(0.05)  # 稍等再检查，避免占满处理器
    reader.join(timeout=1)  # 给读取线程一秒钟收尾
    result = f"{reason} 退出码 {proc.returncode}\n" + (head + tail).decode("utf8", "replace")  # 拼上退出码，无法解码的字节用占位符表示
    if reason or proc.returncode:  # 中途停止或退出码非零
        raise ToolError(result)  # 把日志一起交给调用方排查
    return result  # 返回命令输出和退出码
