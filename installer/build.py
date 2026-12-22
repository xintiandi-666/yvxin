"""一键构建：客户端 → 卸载程序 → 安装程序。

用法：python installer/build.py
产物：installer/dist/YvxinAgent-Setup.exe、installer/dist/YvxinAgent-Uninstall.exe
"""  # 这里列的是构建命令和默认输出文件

# 打包入口：生成客户端、卸载器和安装器，再写出发布元数据与 SHA256 校验文件。

import shutil  # 复制资源和清理上次构建的文件
import subprocess  # 调用打包和签名工具
import sys  # 取当前 Python 解释器的位置
import os  # 从环境变量里读打包配置
import hashlib  # 给下载文件算 SHA-256 校验值
import json  # 生成版本清单
import ipaddress  # 检查服务地址能不能随安装包发布
from urllib.parse import urlsplit  # 把服务地址拆成协议、主机和路径等部分
from pathlib import Path  # 拼接各个构建目录

ROOT = Path(__file__).resolve().parents[1]  # 从脚本所在位置往上两级就是项目根目录
INSTALLER = ROOT / "installer"  # 安装器源码放在这里
CLIENT = ROOT / "client"  # 客户端源码目录
BUILD = INSTALLER / "build"  # 每次构建用的临时目录
DIST = BUILD / "staged_dist"  # 先把待发布文件放在这里
PUBLIC_DIST = INSTALLER / "dist"  # 官网实际提供下载的目录
ICON = ROOT / "src" / "assets" / "app_icon.ico"  # 几个程序共用的图标


def run(cmd, cwd):  # 到指定目录执行一条命令
    print("\n$", " ".join(str(c) for c in cmd))  # 先把命令打印出来，方便排查打包问题
    subprocess.run(cmd, cwd=str(cwd), check=True)  # 命令失败就中止构建


def pyinstaller(args, cwd):  # 给每个程序写好 Windows 文件属性后再打包
    name = args[args.index("--name") + 1]  # 从命令参数里找到要生成的程序名
    version = read_version()  # 读取客户端当前版本
    numbers = tuple(int(n) for n in version.split("."))  # 把点分隔的版本号拆成整数
    numbers = (numbers + (0, 0, 0, 0))[:4]  # Windows 文件版本用四段，不足补零，多余截掉
    metadata = BUILD / f"{name}-version.txt"  # 给每个程序单独准备一份版本文件
    strings = {"CompanyName": "huangyvxin", "FileDescription": name,  # 公司名和文件说明
               "FileVersion": version, "ProductVersion": version,  # 文件版本和产品版本保持一致
               "ProductName": "Yvxin Agent", "OriginalFilename": name + ".exe"}  # 产品名和原始文件名
    entries = ",".join(f"StringStruct({k!r}, {v!r})" for k, v in strings.items())  # 转成 PyInstaller 能读的字符串条目
    metadata.write_text(  # 把文件属性写到构建目录
        f"VSVersionInfo(ffi=FixedFileInfo(filevers={numbers!r}, prodvers={numbers!r}, "  # 用四段数字填写两个版本字段
        "mask=0x3f, flags=0, OS=0x40004, fileType=1, subtype=0, date=(0,0)), "  # 标明这是 Windows 应用程序
        f"kids=[StringFileInfo([StringTable('040904B0',[{entries}])]), "  # 把上面的文字属性放进字符串表
        "VarFileInfo([VarStruct('Translation',[1033,1200])])])", encoding="utf-8")  # 标明语言和字符编码，用 UTF-8 保存文件
    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--noupx",  # 用当前 Python 打包，清理旧缓存并关闭 UPX 压缩
         "--version-file", str(metadata), *args], cwd)  # 连同版本文件一起传入本次打包参数


def sign_executable(path):  # 按构建环境的设置给程序签名
    """使用 Windows 证书库的证书签名；未配置时明确保留未签名状态。"""  # 签名开关取决于有没有配置证书
    thumbprint = os.environ.get("YVXIN_SIGN_CERT_SHA1")  # 读取用来查找证书的指纹
    if not thumbprint:  # 没有指定签名证书时
        print(f"未签名（未设置 YVXIN_SIGN_CERT_SHA1）：{path.name}")  # 打印本次跳过签名的文件名
        return  # 保留未签名的程序
    run([os.environ.get("YVXIN_SIGNTOOL", "signtool"), "sign", "/sha1", thumbprint,  # 调用签名工具，用指纹选证书
         "/fd", "SHA256", "/tr", os.environ.get("YVXIN_TIMESTAMP_URL", "http://timestamp.digicert.com"),  # 文件摘要用 SHA-256，时间戳地址可单独配置
         "/td", "SHA256", str(path)], ROOT)  # 时间戳也用 SHA-256，最后传入要签名的文件


def read_version() -> str:  # 从客户端源码取得版本号
    ns = {}  # 单独准备一个地方存版本文件里的变量
    exec((CLIENT / "app" / "version.py").read_text(encoding="utf-8"), ns)  # 运行版本文件，读出其中的定义
    return ns["APP_VERSION"]  # 返回打包要用的版本号


def public_server_url():  # 确定要写进客户端的服务地址
    """只向客户端传递公开的 HTTP(S) 源地址，禁止分发本机回环地址或凭据。"""  # 只接受供其他电脑访问的服务地址
    url = os.environ.get("PUBLIC_BASE_URL", "")  # 先查打包环境里有没有指定地址
    env = ROOT / ".env"  # 再找项目根目录下的配置文件
    if not url and env.is_file():  # 环境变量没提供地址才读文件
        for line in env.read_text(encoding="utf-8-sig").splitlines():  # 逐行读取，兼容带 BOM 的 UTF-8 文件
            key, _, value = line.partition("=")  # 只按第一个等号拆成名称和值
            if key.strip() == "PUBLIC_BASE_URL":  # 只读取对外公开的服务地址
                url = value.strip().strip(chr(34)).strip("'")  # 去掉两边的空白和引号
                break  # 找到第一项就停止查找
    url = url.strip().rstrip("/")  # 去掉首尾空白和末尾的斜杠
    parsed = urlsplit(url)  # 拆开地址，逐项检查
    host = (parsed.hostname or "").rstrip(".")  # 取主机名，忽略域名末尾的点
    if (parsed.scheme not in ("http", "https") or not host or parsed.username is not None  # 检查协议、主机名和地址里夹带的账号
            or parsed.path or parsed.query or parsed.fragment or parsed.port == 0  # 排除路径、查询参数、片段和零端口
            or host == "localhost" or host.endswith(".localhost")  # 排除 localhost 及其子域名
            or any(c.isspace() or c == chr(92) for c in url)):  # 排除空白字符和反斜杠
        raise ValueError("请将 PUBLIC_BASE_URL 配置为其他电脑可访问的服务地址")  # 提示改用其他电脑也能访问的地址
    try:  # 尝试按 IP 地址解析主机名
        addr = ipaddress.ip_address(host)  # 识别 IPv4 或 IPv6 地址
    except ValueError:  # 不能直接当作 IP 解析时
        return url  # 按主机名保留原地址
    addr = getattr(addr, "ipv4_mapped", None) or addr  # 遇到映射地址就取出里面的 IPv4 再检查
    if addr.is_loopback or addr.is_unspecified:  # 判断是否指向本机回环或未指定地址
        raise ValueError("发布版不能使用回环地址或监听通配地址")  # 阻止把这类地址写进发布包
    return url  # 返回检查后的地址


def main(*, preview=False):  # 按开关生成预览包或官网安装包
    version = read_version()  # 读取这次要构建的版本
    server = public_server_url()  # 先检查客户端将要连接的地址
    print(f"构建 Yvxin Agent {version}")  # 打印本次构建的版本

    for path in (BUILD,):  # 处理上次留下的构建目录
        if path.resolve().parent != INSTALLER.resolve() or path.is_symlink() or path.is_junction():  # 清理前核对父目录，排除符号链接和目录联接
            raise ValueError(f"构建目录超出 installer：{path}")  # 目录位置异常就停止，防止误删
        if path.exists():  # 有旧目录才清理
            shutil.rmtree(path)  # 删除上一次的中间文件
    (BUILD / "spec").mkdir(parents=True)  # 创建存放打包配置的目录
    DIST.mkdir(parents=True)  # 新建临时发布目录
    endpoint = BUILD / "server-url.txt"  # 给服务地址准备一个独立文件
    endpoint.write_text(server, encoding="utf-8")  # 只把选定的地址写进去

    # 图标放进客户端资源目录，保证打包后可读取
    (CLIENT / "assets").mkdir(exist_ok=True)  # 确保客户端资源目录存在
    shutil.copy2(ICON, CLIENT / "assets" / "app_icon.ico")  # 把图标复制到客户端运行时查找的位置

    # 1. 客户端（onefile，单文件，安装目录不出现 _internal）
    pyinstaller([  # 先打包桌面客户端
        "--onefile", "--windowed", "--name", "YvxinAgent",  # 生成不带控制台的单文件客户端
        "--icon", str(ICON),  # 设置程序图标
        "--add-data", f"{ICON};assets",  # 把图标放进包内的资源目录
        "--add-data", f"{CLIENT / 'assets' / 'img'};assets/img",  # 一并打包各个模型的图标
        "--add-data", f"{endpoint};.",  # 把服务地址文件放在包内根目录
        "--add-data", f"{ROOT / 'server-api' / 'models.json'};.",  # 随客户端带上可用模型清单
        "--distpath", str(BUILD / "client_dist"),  # 指定客户端输出目录
        "--workpath", str(BUILD / "work_client"),  # 客户端的中间文件单独存放
        "--specpath", str(BUILD / "spec"),  # 指定打包配置的保存位置
        "main.py",  # 从客户端入口脚本开始打包
    ], CLIENT)  # 以客户端目录为工作目录
    sign_executable(BUILD / "client_dist" / "YvxinAgent.exe")  # 按配置给客户端签名

    # 2. 卸载程序（onefile）
    pyinstaller([  # 接着打包卸载程序
        "--onefile", "--windowed", "--uac-admin", "--name", "YvxinAgent-Uninstall",  # 生成单文件卸载器，启动时请求管理员权限
        "--icon", str(ICON),  # 设置卸载器图标
        "--add-data", f"{ICON};.",  # 把窗口图标放在包内根目录
        "--distpath", str(BUILD / "uninstaller_dist"),  # 单独存放打包好的卸载器
        "--workpath", str(BUILD / "work_uninstaller"),  # 指定卸载器的临时文件目录
        "--specpath", str(BUILD / "spec"),  # 指定打包配置目录
        "uninstaller_app.py",  # 从卸载程序入口开始打包
    ], INSTALLER)  # 在安装工具目录里运行
    sign_executable(BUILD / "uninstaller_dist" / "YvxinAgent-Uninstall.exe")  # 按配置给卸载器签名

    # 3. 组装安装包 payload（客户端为单文件 exe）
    payload = BUILD / "payload"  # 准备实际要安装到用户电脑的文件
    payload.mkdir(parents=True)  # 新建待安装文件目录
    shutil.copy2(BUILD / "client_dist" / "YvxinAgent.exe", payload / "YvxinAgent.exe")  # 放入打包好的客户端
    shutil.copy2(BUILD / "uninstaller_dist" / "YvxinAgent-Uninstall.exe",  # 取刚生成的卸载器
                 payload / "Uninstall.exe")  # 安装到用户电脑时改用这个短文件名
    (payload / "version.txt").write_text(version, encoding="utf-8")  # 带上版本文件，方便以后检查升级

    # 4. 安装程序（onefile，单个 Setup.exe，无 _internal）
    pyinstaller([  # 把前面准备的文件封装成安装程序
        "--onefile", "--windowed", "--uac-admin", "--name", "YvxinAgent-Setup",  # 生成单文件图形安装器，启动时请求管理员权限
        "--paths", str(CLIENT),  # 让安装器打包时也能找到客户端模块
        "--add-data", f"{endpoint};.",  # 把服务地址文件一起放进安装包
        "--icon", str(ICON),  # 设置安装器图标
        "--add-data", f"{ICON};.",  # 带上安装窗口需要的图标
        "--add-data", f"{payload};payload",  # 把待安装文件整个放进安装包
        "--distpath", str(DIST),  # 先输出到临时发布目录
        "--workpath", str(BUILD / "work_setup"),  # 安装器的中间文件放在这里
        "--specpath", str(BUILD / "spec"),  # 指定打包配置目录
        "installer_app.py",  # 指定安装程序入口
    ], INSTALLER)  # 在安装工具目录里打包
    sign_executable(DIST / "YvxinAgent-Setup.exe")  # 按配置给安装器签名

    shutil.copy2(BUILD / "uninstaller_dist" / "YvxinAgent-Uninstall.exe",  # 另外准备一份可单独下载的卸载器
                 DIST / "YvxinAgent-Uninstall.exe")  # 发布时保留带产品名的文件名
    (DIST / "SHA256SUMS.txt").write_text("\n".join(  # 写出下载文件的校验清单
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}" for p in sorted(DIST.glob("*.exe"))  # 按文件名排序，每行列出校验值和文件名
    ) + "\n", encoding="utf-8")  # 最后补一个换行，用 UTF-8 保存
    release = {"version": version, "sha256": hashlib.sha256((DIST / "YvxinAgent-Setup.exe").read_bytes()).hexdigest()}  # 版本清单里记录版本号和安装器的校验值
    # dist 会在下一轮构建前清空，单独保存每个成功构建的清单供后台补录。
    destination = INSTALLER / "preview" / version if preview else PUBLIC_DIST  # 预览包分版本存放，正式包放进官网下载目录
    archive = destination if preview else INSTALLER / "releases"  # 正式发布时另存历史版本清单
    archive.mkdir(parents=True, exist_ok=True)  # 确保归档目录存在
    # 构建失败时官网仍可提供原版本，所有可执行文件成功生成后才发布。
    destination.mkdir(exist_ok=True)  # 准备好最终的下载目录
    for item in DIST.iterdir():  # 逐个取出已打包的文件
        item.replace(destination / item.name)  # 用这次的文件替换目标目录下的同名文件
    manifests = [destination / "release.json"]  # 下载目录里始终保留一份当前版本清单
    if not preview:  # 正式发布还要留档
        manifests.append(archive / f"{version}.json")  # 把按版本号命名的文件也加入写入列表
    for manifest in manifests:  # 分别写出各份清单
        temp = manifest.with_suffix(".tmp")  # 先写同目录的临时文件
        temp.write_text(json.dumps(release, indent=2), encoding="utf-8")  # 清单按两格缩进，方便查看
        temp.replace(manifest)  # 写完再替换，避免读到半份清单

    print("\n构建完成：")  # 提示构建结束
    for item in sorted(destination.iterdir()):  # 按文件名列出最终目录里的文件
        print(f"  {item}  ({item.stat().st_size / 1024 / 1024:.1f} MB)")  # 显示每个文件的位置和大小
    print("仅生成测试包，官网未变更。" if preview else "官网安装包已更新。")  # 说清本次有没有更新官网


if __name__ == "__main__":  # 直接运行脚本时才开始构建
    import argparse  # 读取命令行参数
    parser = argparse.ArgumentParser()  # 创建构建命令的参数解析器
    parser.add_argument("--preview", action="store_true", help="构建独立测试包，不发布到官网")  # 预览开关用于单独生成测试包
    main(preview=parser.parse_args().preview)  # 按传入的开关执行构建
