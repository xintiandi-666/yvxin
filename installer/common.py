"""安装/卸载共用逻辑。"""  # 两个程序都从这里取路径、版本和注册表信息

# 安装基础操作：资源定位、目录校验、快捷方式和卸载注册项；文件替换与失败回滚也集中在此。

import os  # 读取 Windows 环境变量和当前进程编号
import shutil  # 复制安装文件并保留文件属性
import subprocess  # 调用 Windows 系统工具
import sys  # 判断当前是源码运行还是打包后的程序
import winreg  # 读写 Windows 注册表
from pathlib import Path  # 拼接和检查文件路径

APP_NAME = "Yvxin Agent"  # 快捷方式和卸载列表里显示的名称
PUBLISHER = "huangyvxin"  # 系统应用列表里显示的发布者
EXE_NAME = "YvxinAgent.exe"  # 客户端主程序的文件名
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\YvxinAgent"  # Windows 从这里读取卸载信息
APP_KEY = r"Software\YvxinAgent"  # 客户端存放登录状态等信息的位置


def resource(name: str) -> Path:  # 找出安装器自带的资源文件
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))  # 打包后从解压目录取，开发时从脚本目录取
    path = base / name  # 拼出要找的资源路径
    if not path.exists() and not getattr(sys, "frozen", False):  # 源码运行时才尝试其他位置
        if name == "app_icon.ico":  # 图标在源码目录里另有存放位置
            icon = base.parent / "src" / "assets" / name  # 到项目的公共资源目录找图标
            if icon.is_file():  # 确认找到的是文件
                return icon  # 返回源图标的位置
        fallback = base / "build" / name  # 其他资源再到构建目录里找
        if fallback.exists():  # 构建目录里有这份资源
            return fallback  # 返回备用路径
    return path  # 默认把最初拼出的路径交给调用方


# 优先选择 64 位 Program Files，避免落入当前工作目录。
def default_install_dir() -> Path:  # 选一个默认的程序安装位置
    return Path(os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles", r"C:\Program Files")) / "YvxinAgent"  # 尽量用 64 位程序目录，并在下面单独建应用目录


def desktop_dir() -> Path:  # 查当前用户桌面真正所在的目录
    try:  # 桌面可能被移动过，先读系统记录
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,  # 打开当前用户的注册表
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:  # 在资源管理器的文件夹设置里找
            return Path(os.path.expandvars(winreg.QueryValueEx(key, "Desktop")[0]))  # 取出桌面路径，展开里面的环境变量
    except OSError:  # 注册表打不开或没有桌面记录时
        pass  # 继续尝试默认位置
    return Path(os.environ.get("USERPROFILE", Path.home())) / "Desktop"  # 用用户主目录下的 Desktop 作为备用地址


def start_menu_dir() -> Path:  # 找到当前用户开始菜单里的程序目录
    base = os.environ.get("APPDATA") or str(Path.home())  # 优先用用户的漫游数据目录
    return Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs"  # 补上系统存放开始菜单快捷方式的路径


# 使用 Windows 快捷方式接口；路径传入 PowerShell 前统一转义。
def make_shortcut(link: Path, target: Path, icon: Path | None = None, args: str = "") -> None:  # 为目标程序创建 Windows 快捷方式
    link.parent.mkdir(parents=True, exist_ok=True)  # 先建好存放快捷方式的目录
    icon = icon or target  # 没另指定图标就用程序自己的图标
    script = (  # 拼一段创建快捷方式的 PowerShell 命令
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut({link});"  # 通过 Windows 脚本接口创建快捷方式对象
        "$s.TargetPath={target};$s.Arguments={args};$s.IconLocation={icon};"  # 填写目标文件、启动参数和图标
        "$s.WorkingDirectory={work};$s.Save()"  # 指定启动目录后保存
    ).format(  # 把实际路径和参数填进命令
        link=_ps(link), target=_ps(target), args=_ps(args),  # 分别引用快捷方式路径、程序路径和参数
        icon=_ps(f"{icon},0"), work=_ps(target.parent),  # 取第一个图标，启动目录设为程序所在目录
    )  # 创建快捷方式的命令拼好了
    subprocess.run(  # 单独启动 PowerShell 执行命令
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],  # 不读个人配置，也不等待交互输入
        capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW,  # 收集输出，不弹出命令行窗口
        check=True,  # 命令失败就报告错误
    )  # 等快捷方式创建完成


def _ps(value) -> str:  # 把一个值写成 PowerShell 的单引号字符串
    text = str(value).replace("'", "''")  # 内部单引号要连续写两次
    return f"'{text}'"  # 再把整个值包在单引号里


def write_uninstall_entry(install_dir: Path, version: str) -> None:  # 把客户端登记到 Windows 应用列表
    exe = install_dir / EXE_NAME  # 找到用来显示图标的主程序
    uninstaller = install_dir / "Uninstall.exe"  # 拼出系统卸载时要运行的文件路径
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY, 0, winreg.KEY_WRITE) as key:  # 在当前用户下创建或打开卸载项
        values = {  # 准备系统需要的各个字段
            "DisplayName": APP_NAME,  # 列表里显示的应用名
            "DisplayVersion": version,  # 当前安装的版本
            "Publisher": PUBLISHER,  # 发布者姓名
            "DisplayIcon": str(exe),  # 用主程序自带的图标
            "InstallLocation": str(install_dir),  # 程序实际安装的位置
            "UninstallString": f'"{uninstaller}"',  # 给卸载路径加引号，兼容带空格的目录
            "NoModify": 1,  # 不提供修改安装的入口
            "NoRepair": 1,  # 不提供修复入口
            "InstallDate": "",  # 安装日期暂时留空
        }  # 这些信息会一起写进卸载项
        for name, value in values.items():  # 逐项写入名称和值
            if isinstance(value, int):  # 系统开关用整数表示
                winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, value)  # 按 Windows 的 DWORD 类型保存
            else:  # 其余字段都是文本
                winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)  # 按普通注册表字符串保存


def remove_uninstall_entry() -> None:  # 从 Windows 应用列表移除本程序
    try:  # 尝试删除当前用户的卸载记录
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)  # 移除应用对应的注册表项
    except OSError:  # 记录不存在或系统拒绝删除时
        pass  # 继续其余清理工作


def version_tuple(text: str) -> tuple:  # 把版本号转成能按数字比较的形式
    import re  # 用正则找出数字部分
    return tuple(int(x) for x in re.findall(r"\d+", text or "")[:4]) or (0,)  # 最多取四段数字，没找到时按零处理


def _read_version_dir(folder: Path) -> str:  # 从程序目录读取版本号
    manifest = folder / "version.txt"  # 版本号保存在这个文本文件里
    if manifest.exists():  # 有文件才打开
        try:  # 尝试读取其中的文字
            return manifest.read_text(encoding="utf-8").strip()  # 去掉首尾空白和换行
        except OSError:  # 遇到文件读取错误时
            pass  # 改用下面的默认版本
    return "0.0.0"  # 读取不到版本号时按初始值处理


def installed_info() -> dict | None:  # 寻找电脑上已经安装的客户端
    """检测系统里是否已安装（当前用户 + 所有用户 + 常见目录）。"""  # 先看注册表，再检查常见的安装目录
    hives = [  # 按这个顺序查找系统记录
        (winreg.HKEY_CURRENT_USER, 0),  # 先查当前用户的安装信息
        (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY),  # 再查整台电脑的 64 位记录
        (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY),  # 最后查整台电脑的 32 位记录
    ]  # 同一个程序名可能出现在以上三个位置
    for hive, flag in hives:  # 分别尝试这几个注册表位置
        try:  # 某个位置找不到时还可以查下一个
            with winreg.OpenKey(hive, UNINSTALL_KEY, 0,  # 只打开本程序的卸载记录
                                winreg.KEY_READ | flag) as key:  # 按对应位数的视图只读访问
                try:  # 先查安装路径
                    location = winreg.QueryValueEx(key, "InstallLocation")[0]  # 取出系统记录的实际安装位置
                except OSError:  # 没有记录安装目录时
                    location = ""  # 先留空，稍后用默认位置
                try:  # 再查记录的版本号
                    version = winreg.QueryValueEx(key, "DisplayVersion")[0]  # 取系统应用列表里的显示版本
                except OSError:  # 版本号查不到时
                    version = ""  # 稍后尝试读目录里的版本文件
                folder = Path(location) if location else default_install_dir()  # 有记录就用记录值，否则试默认目录
                exe = folder / EXE_NAME  # 定位客户端主程序
                if exe.exists():  # 找到主程序才算安装记录有效
                    return {"version": version or _read_version_dir(folder),  # 优先返回系统记录的版本，缺失时再读版本文件
                            "location": folder, "exe": exe}  # 同时带上安装目录和主程序路径
        except OSError:  # 这个注册表位置无法读取时
            continue  # 换下一个位置继续找

    program_files = os.environ.get("ProgramFiles", r"C:\Program Files")  # 找出系统的常规程序目录
    for folder in (default_install_dir(), Path(program_files) / "YvxinAgent"):  # 再到两个常用安装位置里检查
        exe = folder / EXE_NAME  # 拼出可能的主程序路径
        if exe.exists():  # 检查这个位置是否已有客户端
            return {"version": _read_version_dir(folder), "location": folder, "exe": exe}  # 返回目录里读到的版本和文件位置
    return None  # 所有位置都没找到已安装的客户端


def client_running() -> bool:  # 判断客户端进程还在不在
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {EXE_NAME}"],  # 让系统只列出与客户端同名的进程
                         capture_output=True, text=True, errors="ignore",  # 把输出当作文本读取，跳过无法解码的字符
                         creationflags=subprocess.CREATE_NO_WINDOW)  # 查询时不弹出命令行窗口
    return EXE_NAME.lower() in (out.stdout or "").lower()  # 忽略大小写，看结果里有没有程序名


def stop_client(wait_seconds: float = 2.0) -> bool:  # 请求结束客户端并等待进程退出
    """结束正在运行的客户端，返回是否已停止。"""  # 返回值表示现在是否已经停下
    import time  # 用来计算等待期限和检查间隔

    subprocess.run(["taskkill", "/F", "/IM", EXE_NAME],  # 按程序名强制结束客户端进程
                   capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)  # 收集命令输出，不打开控制台
    deadline = time.time() + wait_seconds  # 算出最晚等到什么时候
    while time.time() < deadline:  # 在期限内反复检查
        if not client_running():  # 进程列表里已经没有客户端
            return True  # 确认已退出
        time.sleep(0.2)  # 隔 0.2 秒再查
    return not client_running()  # 超时后再确认最后一次


PROGRAM_FILES = (EXE_NAME, "Uninstall.exe", "version.txt")  # 安装和卸载时只按这份程序文件清单操作


# 拒绝磁盘根目录等过宽目标，避免安装或卸载影响无关文件。
def validate_install_dir(target: Path) -> Path:  # 检查选中的路径能否作为应用专用目录
    target = target.resolve()  # 把相对路径和链接解析到实际位置
    protected = {Path(target.anchor), Path.home().resolve(),  # 保护磁盘根目录和用户主目录
                 default_install_dir().parent.resolve(),  # 保护存放其他应用的程序目录
                 Path(os.environ.get("WINDIR", r"C:\Windows")).resolve()}  # 保护 Windows 系统目录
    if target in protected:  # 选中的目录正好是这些位置之一时
        raise ValueError("请选择专用的 YvxinAgent 子目录")  # 提醒改选单独的应用子目录
    return target  # 返回核对过的实际位置


# 只替换程序管理的文件；失败时回滚，不删除用户额外放入的文件。
def install_payload(payload: Path, target: Path, progress=None) -> None:  # 把安装包里的程序文件换到目标目录
    """先暂存完整文件，再替换；失败时恢复原文件，保留用户数据。"""  # 临时副本和旧文件备份都放在安装目录下
    import tempfile  # 用临时目录保存新旧文件
    target = validate_install_dir(target)  # 动手前先确认安装位置
    for name in PROGRAM_FILES:  # 逐个核对程序文件
        if not (payload / name).is_file():  # 检查包里有没有缺文件
            raise FileNotFoundError(f"安装包缺少 {name}")  # 报告具体缺少哪一个
        if (target / name).is_symlink():  # 目标文件不能指向别处
            raise ValueError("安装文件不能是符号链接")  # 遇到符号链接就停止
    target.mkdir(parents=True, exist_ok=True)  # 新安装时创建所需的各级目录
    with tempfile.TemporaryDirectory(prefix=".yvxin-stage-", dir=target) as temp:  # 在目标目录里暂存文件，方便同盘替换
        stage = Path(temp)  # 记录临时目录的路径
        for index, name in enumerate(PROGRAM_FILES, 1):  # 从 1 开始为准备好的文件计数
            shutil.copy2(payload / name, stage / name)  # 先把文件复制到临时目录
            if progress:  # 界面传入了进度回调才通知
                progress(10 + index * 15, "正在准备新版文件…")  # 每准备好一个文件就增加 15 个百分点
        replaced = []  # 记住已经开始替换的文件
        try:  # 替换或改权限失败时需要恢复旧文件
            for index, name in enumerate(PROGRAM_FILES, 1):  # 按清单顺序逐个替换
                dest = target / name  # 文件最终要放到这里
                backup = stage / (name + ".old")  # 旧文件备份以 .old 结尾
                if dest.exists():  # 已有同名文件就先留份备份
                    dest.replace(backup)  # 把旧版移到临时目录
                replaced.append(name)  # 先记录文件名，方便替换失败时恢复
                (stage / name).replace(dest)  # 把刚复制的新版文件移到正式位置
                if progress:  # 有回调时更新界面
                    progress(55 + index * 10, "正在替换程序文件…")  # 每换好一个文件就增加 10 个百分点
            # TemporaryDirectory uses a private ACL on Windows. Moving a file
            # retains that ACL, so restore inheritance from the install folder.
            for name in PROGRAM_FILES:  # 逐个恢复安装目录的权限继承
                subprocess.run(["icacls", str(target / name), "/reset"],  # 用 Windows 工具重置文件权限
                               check=True, capture_output=True,  # 命令失败就触发下面的恢复流程
                               creationflags=subprocess.CREATE_NO_WINDOW)  # 不显示控制台窗口
        except Exception:  # 替换文件或重置权限时出了错
            for name in reversed(replaced):  # 从最后一个动过的文件开始还原
                dest = target / name  # 找到该文件在安装目录的位置
                dest.unlink(missing_ok=True)  # 移除换上去的新版，文件不存在也没关系
                backup = stage / (name + ".old")  # 找回临时目录里的旧文件
                if backup.exists():  # 有旧版备份才需要还原
                    backup.replace(dest)  # 将原文件移回安装位置
            raise  # 恢复后把原来的错误交给上层处理


# 验证主程序存在后启动；工作目录使用用户目录，避免 Program Files 写入失败。
def launch_client(exe: Path) -> None:  # 启动指定位置的客户端
    if not exe.is_file():  # 先确认主程序文件还在
        raise FileNotFoundError("找不到客户端主程序。请检查安全软件的检测记录，或重新安装。")  # 找不到时提示检查拦截记录或重新安装
    try:  # 尝试创建客户端进程
        subprocess.Popen([str(exe)], cwd=str(Path.home()))  # 用用户主目录作启动目录
    except PermissionError as exc:  # 单独处理系统拒绝启动的情况
        raise PermissionError("Windows 拒绝启动客户端。请记录系统提示，检查文件权限与安全软件的拦截记录。") from exc  # 保留原始错误，同时给出排查提示


def resolve_install_dir() -> Path:  # 确定这次卸载应该处理的安装目录
    if getattr(sys, "frozen", False):  # 运行打包后的卸载器时
        local = Path(sys.executable).resolve().parent  # 先看卸载器自身所在的文件夹
        if (local / EXE_NAME).is_file() and (local / "version.txt").is_file():  # 同时找到主程序和版本文件才采用这里
            return validate_install_dir(local)  # 核对后返回这个目录
    info = installed_info()  # 否则查找系统里记录的安装位置
    if info:  # 查到了有效的安装记录
        return validate_install_dir(info["location"])  # 验证记录里的路径再交给卸载器
    raise ValueError("未找到已安装的 Yvxin Agent，无法卸载")  # 没找到安装目录就停止卸载


def schedule_self_delete(install_dir: Path, clean_data: bool = False) -> None:  # 安排卸载器退出后再清理被占用的文件
    """在卸载器退出后由独立 PowerShell 重试清理，不占用安装目录。"""  # 由独立进程等待文件释放
    import tempfile  # 查找系统临时目录
    import uuid  # 给每次卸载生成不同的脚本名
    root = validate_install_dir(install_dir)  # 先核对待清理的安装位置
    if not (root / EXE_NAME).is_file() or not (root / "version.txt").is_file():  # 检查主程序和版本文件是否都还在
        raise ValueError("安装目录验证失败")  # 缺少识别安装目录的文件就停止
    files = [root / name for name in PROGRAM_FILES]  # 只把程序清单里的文件列入清理范围
    # 旧 onedir 版本的运行库和旧对话目录，只删除明确归属应用的路径。
    directories = [root / "_internal"]  # 把旧版运行库目录也列进去
    if clean_data:  # 用户勾选清理本地数据时
        directories += [root / "agent-talking", Path(os.environ.get("APPDATA", Path.home())) / "YvxinAgent"]  # 加入旧对话目录和当前用户的应用数据目录
    for path in files + directories:  # 逐个检查准备删除的文件和目录
        if path.is_symlink() or path.is_junction():  # 识别可能跳转到其他位置的路径
            raise ValueError(f"拒绝清理重定向路径：{path}")  # 遇到重定向路径就停止清理
        expected = root if path.parent == root else Path(os.environ.get("APPDATA", Path.home())).resolve()  # 程序文件应在安装目录内，用户数据应在应用数据目录内
        if path.resolve().parent != expected:  # 核对解析后的父目录
            raise ValueError(f"清理路径超出应用目录：{path}")  # 实际位置超出范围就拒绝删除
    script = Path(tempfile.gettempdir()) / f"yvxin-uninstall-{uuid.uuid4().hex}.ps1"  # 把清理脚本放在系统临时目录
    lines = [f"Wait-Process -Id {os.getpid()} -ErrorAction SilentlyContinue",  # 脚本先等这次卸载进程退出
             "$ErrorActionPreference = 'Stop'", "$complete = $false",  # 遇错就中断当前尝试，先标记为尚未完成
             "for ($attempt = 0; $attempt -lt 60; $attempt++) {", "  try {"]  # 最多重试 60 次
    for path in files:  # 给清单里的每个文件生成一条清理命令
        lines.append(f"    if (Test-Path -LiteralPath {_ps(path)}) {{ Remove-Item -LiteralPath {_ps(path)} -Force }}")  # 确认文件存在后按完整路径移除
    for path in directories:  # 再处理指定的几个目录
        lines.append(f"    if (Test-Path -LiteralPath {_ps(path)}) {{ Remove-Item -LiteralPath {_ps(path)} -Recurse -Force }}")  # 只递归清理前面核对过的目录
    lines += ["    $complete = $true", "    break", "  } catch { Start-Sleep -Seconds 1 }", "}",  # 成功就退出循环，出错就等一秒再试
              f"if ($complete -and (Test-Path -LiteralPath {_ps(root)})) {{",  # 文件清理成功后再看安装目录是否还在
              f"  if (@(Get-ChildItem -LiteralPath {_ps(root)} -Force).Count -eq 0) {{ [System.IO.Directory]::Delete({_ps(root)}, $false) }}", "}",  # 连隐藏文件都没有时才删除这个空目录
              "Remove-Item -LiteralPath $PSCommandPath -Force"]  # 脚本执行完后删除自身
    script.write_text("\n".join(lines), encoding="utf-8-sig")  # 带上 UTF-8 标记，方便 Windows 识别中文路径
    subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",  # 另开一个无需交互的 PowerShell 进程
                      "-File", str(script)], cwd=tempfile.gettempdir(),  # 从临时目录执行，避免占用安装目录
                     creationflags=subprocess.CREATE_NO_WINDOW)  # 后台清理时不弹出控制台
