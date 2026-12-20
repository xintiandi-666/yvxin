"""初始化 / 更新服务端机密。

用法：
    python setup_secrets.py --init                 # 生成缺失的密钥，随机管理员密码（只打印一次）
    python setup_secrets.py --set-admin            # 交互式修改管理员密码
    python setup_secrets.py --set-db               # 交互式修改数据库密码
    python setup_secrets.py --init-db              # 建库 + 建表 + 写入初始版本记录

所有机密写入 secrets.enc（Windows DPAPI 加密，绑定本机本用户），
源码、.env、日志中都不出现明文。
"""  # 上面列出常用命令和本机密钥文件的用途

# 管理命令入口：初始化本机加密配置、签名密钥和数据库；执行子命令会修改对应配置或数据库。

import argparse  # 根据命令行开关选择要执行的操作
import getpass  # 输入密码时不把内容显示在屏幕上
import json  # 读写按名称保存的加密配置
import secrets  # 生成随机密码和应用密钥
import string  # 准备可选的英文字母与数字
import sys  # 参数或输入不合要求时退出命令
from pathlib import Path  # 定位服务端密钥和客户端公钥文件

import bcrypt  # 给管理员密码加盐后计算哈希
from cryptography.hazmat.primitives import serialization  # 把密钥转换成文件能保存的格式
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # 创建用于签署服务端响应的私钥

import crypto_util  # 调用本机的配置加解密接口

BASE_DIR = Path(__file__).resolve().parent  # 以当前脚本所在的服务端目录为起点
ROOT_DIR = BASE_DIR.parent  # 上一级是整个项目的目录
SECRETS_FILE = BASE_DIR / "secrets.enc"  # 本机加密配置保存在这里
PRIVATE_KEY_FILE = BASE_DIR / "keys" / "server_private_key.pem"  # 单独导出的服务端私钥文件
PUBLIC_KEY_FILE = BASE_DIR / "keys" / "server_public_key.pem"  # 与签名私钥配套的公钥文件
CLIENT_PUBKEY_FILE = ROOT_DIR / "client" / "app" / "server_pubkey.py"  # 供客户端打包时读取的公钥模块


def load_encrypted() -> dict:  # 读取本机已经保存的配置
    if not SECRETS_FILE.exists():  # 第一次初始化时可能还没有文件
        return {}  # 从空配置开始
    raw = json.loads(SECRETS_FILE.read_text(encoding="utf-8"))  # 先把密文文件读成键值表
    out = {}  # 单独收集解密成功的配置
    for k, v in raw.items():  # 按配置名逐项处理密文
        try:  # 单项失败时仍然可以尝试其他项
            out[k] = crypto_util.decrypt(v)  # 解密后保存在原来的配置名下
        except Exception:  # 当前配置值没有成功解密时
            pass  # 跳过这一项，继续处理其余项
    return out  # 返回成功取出的配置


def save_encrypted(secrets_map: dict) -> None:  # 把当前配置重新加密保存
    encrypted = {k: crypto_util.encrypt(v) for k, v in secrets_map.items() if v}  # 只处理有值的配置，逐条加密
    SECRETS_FILE.write_text(json.dumps(encrypted, indent=2), encoding="utf-8")  # 将加密结果排好格式写入本机文件
    try:  # 尝试收紧配置文件的访问权限
        SECRETS_FILE.chmod(0o600)  # 请求只允许文件所有者读写
    except OSError:  # 系统不支持或无法修改权限时
        pass  # 不因这一步失败中断初始化


def ensure_signing_key(secrets_map: dict, force: bool = False) -> None:  # 准备签名密钥并同步客户端需要的公钥
    if secrets_map.get("SIGNING_PRIVATE_KEY") and not force:  # 已有签名私钥且没要求重新生成时
        pem = secrets_map["SIGNING_PRIVATE_KEY"].encode()  # 把原有 PEM 文本转回字节继续用
    else:  # 首次配置或明确要求换密钥时
        key = Ed25519PrivateKey.generate()  # 生成新的 Ed25519 签名私钥
        pem = key.private_bytes(  # 把私钥转换为便于保存的字节
            encoding=serialization.Encoding.PEM,  # 用 PEM 文本编码
            format=serialization.PrivateFormat.PKCS8,  # 用 PKCS#8 格式保存私钥
            encryption_algorithm=serialization.NoEncryption(),  # 导出的 PEM 本身不设密码
        )  # 得到可写入文件的私钥内容
        secrets_map["SIGNING_PRIVATE_KEY"] = pem.decode()  # 把文字形式的私钥放回待加密配置中

    key = serialization.load_pem_private_key(pem, password=None)  # 按 PEM 格式读回私钥对象
    pub_pem = key.public_key().public_bytes(  # 从这把私钥取得配套的公钥
        encoding=serialization.Encoding.PEM,  # 公钥也保存为 PEM 文本
        format=serialization.PublicFormat.SubjectPublicKeyInfo,  # 使用标准的公钥信息格式
    ).decode()  # 把公钥字节转成字符串
    PRIVATE_KEY_FILE.parent.mkdir(parents=True, exist_ok=True)  # 创建存放公私钥文件的目录
    PRIVATE_KEY_FILE.write_text(pem.decode(), encoding="utf-8")  # 另存一份未加密的私钥文件
    PUBLIC_KEY_FILE.write_text(pub_pem, encoding="utf-8")  # 把公钥写到服务端的密钥目录
    CLIENT_PUBKEY_FILE.parent.mkdir(parents=True, exist_ok=True)  # 确保客户端模块目录存在
    CLIENT_PUBKEY_FILE.write_text(  # 重新生成客户端使用的公钥模块
        '"""由 server-api/setup_secrets.py 自动生成，用于校验服务端响应签名。"""\n\n'  # 在生成文件里说明这份公钥的来源和用途
        f"SERVER_PUBLIC_KEY_PEM = {pub_pem!r}\n",  # 把含换行的公钥写成 Python 字符串常量
        encoding="utf-8",  # 用 UTF-8 保存，兼容中文说明
    )  # 客户端下次打包会用到这份公钥


def random_password(length: int = 16) -> str:  # 生成初始管理员密码，默认 16 位
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*"  # 候选字符包括大小写字母、数字和符号
    while True:  # 如果某类字符没抽到就重新生成
        pwd = "".join(secrets.choice(alphabet) for _ in range(length))  # 按指定长度随机选取字符
        if (any(c.islower() for c in pwd) and any(c.isupper() for c in pwd)  # 检查小写和大写字母是否都有
                and any(c.isdigit() for c in pwd) and any(not c.isalnum() for c in pwd)):  # 再检查有没有数字和特殊符号
            return pwd  # 四类都齐全才返回密码


def cmd_init() -> None:  # 初始化缺少的服务端登录和签名配置
    secrets_map = load_encrypted()  # 先把已经保存的配置读出来
    changed = []  # 记录这次新补上的配置名

    if not secrets_map.get("DB_PASSWORD"):  # 缺少数据库密码时才询问
        pwd = getpass.getpass("MySQL root 密码（仅本机加密保存，不回显）：")  # 让管理员输入 MySQL 密码，输入过程不回显
        if not pwd:  # 检查是否直接按了回车
            sys.exit("数据库密码不能为空")  # 空密码就退出初始化
        secrets_map["DB_PASSWORD"] = pwd  # 把密码放入待加密的配置
        changed.append("DB_PASSWORD")  # 记下本次补了数据库密码

    if not secrets_map.get("FLASK_SECRET_KEY"):  # 已有 Flask 密钥就继续沿用
        secrets_map["FLASK_SECRET_KEY"] = secrets.token_hex(32)  # 用 32 个随机字节生成新密钥
        changed.append("FLASK_SECRET_KEY")  # 把新增的密钥名加入结果列表

    if not secrets_map.get("ADMIN_PASSWORD_HASH"):  # 还没有管理员密码记录时
        admin_pwd = random_password()  # 生成一份初始随机密码
        secrets_map["ADMIN_PASSWORD_HASH"] = bcrypt.hashpw(  # 计算管理员密码的 bcrypt 哈希
            admin_pwd.encode(), bcrypt.gensalt(rounds=12)  # 给密码配新盐，计算成本设为 12
        ).decode()  # 把结果转成方便存储的文字
        changed.append("ADMIN_PASSWORD_HASH")  # 记下已新增管理员登录凭据
        print("\n=== 初始管理员密码（只显示这一次，请立即保存并尽快修改） ===")  # 提醒用户立刻保存这次显示的初始密码
        print(f"    用户名: admin")  # 打印初始用户名
        print(f"    密码  : {admin_pwd}")  # 把刚生成的密码显示给执行初始化的人
        print("    修改命令: python setup_secrets.py --set-admin\n")  # 同时给出以后修改密码的命令
    else:  # 已经存在管理员密码记录时
        print("管理员密码已存在，保持不变（可用 --set-admin 修改）")  # 保留现有密码，提示可用的修改命令

    ensure_signing_key(secrets_map)  # 确保签名私钥可用，重新导出对应公钥
    save_encrypted(secrets_map)  # 把补齐的配置加密写回本机文件

    # 检查是否有可用的 DEEPSEEK_API_KEY（卡密线路用，可选）
    if not secrets_map.get("UPSTREAM_API_KEY"):  # 检查有没有设置默认的上游密钥
        print("提示：未配置 UPSTREAM_API_KEY，卡密线路暂不可用（API Key 线路不受影响）。")  # 提示哪些模型接入方式会受影响
        print("      需要时运行: python setup_secrets.py --set-upstream")  # 输出补配上游密钥的命令

    print("已写入:", SECRETS_FILE)  # 打印加密配置的保存位置
    print("公钥已同步到:", CLIENT_PUBKEY_FILE)  # 告诉开发者客户端的公钥写到了哪里
    print("更新项:", ", ".join(changed) or "无")  # 只列出新增的配置名，没有变更时显示无


def cmd_set_admin() -> None:  # 交互式修改管理员密码
    secrets_map = load_encrypted()  # 先读旧配置，保留其他设置
    pwd = getpass.getpass("新的管理员密码（至少 10 位）：")  # 输入新密码时不回显
    if len(pwd) < 10:  # 确认密码长度至少为 10 个字符
        sys.exit("密码太短")  # 不够长就停止修改
    if pwd != getpass.getpass("再次输入："):  # 要求再输入一遍，防止打错
        sys.exit("两次输入不一致")  # 两次输入不同就不保存
    secrets_map["ADMIN_PASSWORD_HASH"] = bcrypt.hashpw(  # 重新计算密码的 bcrypt 哈希
        pwd.encode(), bcrypt.gensalt(rounds=12)  # 新密码使用新的随机盐
    ).decode()  # 把哈希结果转成字符串
    save_encrypted(secrets_map)  # 先更新本机加密配置
    try:  # 再尝试更新数据库里的管理员记录
        import db  # 到需要同步时才加载数据库模块
        if db.update_first_admin_password(secrets_map["ADMIN_PASSWORD_HASH"]):  # 把新哈希同步给数据库中的首个管理员
            print("数据库中的管理员密码也已同步更新。")  # 同步成功后在控制台说明
    except Exception:  # 数据库更新过程中出现异常时
        print("提示：数据库暂不可用，后台密码将在下次初始化数据库后同步。")  # 提示之后初始化数据库时再同步
    print("管理员密码已更新。")  # 确认本机管理员密码设置已更新


def cmd_set_db() -> None:  # 修改服务连接 MySQL 使用的密码
    secrets_map = load_encrypted()  # 读出当前本机配置
    pwd = getpass.getpass("新的 MySQL 密码（不回显）：")  # 让管理员输入新的连接密码
    if not pwd:  # 检查有没有提供密码
        sys.exit("密码不能为空")  # 空值不能覆盖旧密码
    secrets_map["DB_PASSWORD"] = pwd  # 替换本机保存的数据库连接密码
    save_encrypted(secrets_map)  # 将修改后的配置加密写回
    print("数据库密码已更新。")  # 提示连接密码设置已更新


def cmd_set_upstream() -> None:  # 更新卡密线路使用的默认上游密钥
    secrets_map = load_encrypted()  # 保留本机其他配置
    pwd = getpass.getpass("卡密线路上游 API Key（不回显）：")  # 隐藏输入的 API Key
    if not pwd:  # 检查有没有输入密钥
        sys.exit("Key 不能为空")  # 没有提供新密钥就退出
    secrets_map["UPSTREAM_API_KEY"] = pwd  # 更新默认上游这一项
    save_encrypted(secrets_map)  # 加密后写回密钥文件
    print("上游 API Key 已加密保存。")  # 确认新的模型密钥已保存


def cmd_set_smtp() -> None:  # 修改验证码邮箱的发件凭据
    secrets_map = load_encrypted()  # 先读出已有的设置
    pwd = getpass.getpass("SMTP 授权码 / 密码（QQ 邮箱填授权码，不回显）：")  # 输入邮箱授权码或发件密码
    if not pwd:  # 检查凭据是否为空
        sys.exit("密码不能为空")  # 拒绝保存空的发件凭据
    secrets_map["SMTP_PASSWORD"] = pwd  # 替换 SMTP 登录所需的密码
    save_encrypted(secrets_map)  # 重新加密配置并保存
    print("SMTP 密码已加密保存。请在 .env 中配置 SMTP_HOST / SMTP_PORT / SMTP_USER。")  # 提醒还要配上服务器、端口和账号


def cmd_init_db() -> None:  # 准备数据库和初次使用的版本记录
    import db  # 按需加载数据库操作

    db.init_schema()  # 创建或补齐服务端需要的数据库结构
    print("数据库结构已就绪。")  # 告诉执行者数据库初始化成功
    if not db.get_active_version():  # 当前没有生效版本时才补一条
        db.upsert_version(  # 准备写入第一条版本记录
            version="0.3.0",  # 用 0.3.0 作为初始版本
            min_version="0.3.0",  # 把初始最低版本也设为 0.3.0
            download_url="/download/YvxinAgent-Setup.exe",  # 使用官网安装程序的下载路径
            sha256="",  # 此时还没填入安装包校验值
            notes="首个开发版本",  # 给这条记录加上开发版本备注
        )  # 提交初始版本信息
        print("已写入初始版本记录 0.3.0")  # 提示初始记录已写入
    else:  # 已有生效版本时
        print("版本记录已存在，跳过。")  # 保留现有记录


if __name__ == "__main__":  # 直接执行管理脚本时才处理命令参数
    parser = argparse.ArgumentParser(description="初始化服务端机密")  # 为初始化命令提供帮助说明
    parser.add_argument("--init", action="store_true", help="生成缺失的密钥")  # 登记补齐机密设置的开关
    parser.add_argument("--set-admin", action="store_true", help="修改管理员密码")  # 登记管理员改密开关
    parser.add_argument("--set-db", action="store_true", help="修改数据库密码")  # 登记数据库连接密码修改开关
    parser.add_argument("--set-upstream", action="store_true", help="设置卡密线路上游 Key")  # 登记上游模型密钥设置开关
    parser.add_argument("--set-smtp", action="store_true", help="设置 SMTP 授权码")  # 登记发件授权码设置开关
    parser.add_argument("--init-db", action="store_true", help="建库建表")  # 登记数据库初始化开关
    args = parser.parse_args()  # 把用户输入的命令行转成选项

    if args.set_admin:  # 同时传多个开关时，只执行最先匹配的一项
        cmd_set_admin()  # 进入管理员改密流程
    elif args.set_db:  # 选择修改数据库密码时
        cmd_set_db()  # 更新本机数据库连接配置
    elif args.set_upstream:  # 选择设置上游密钥时
        cmd_set_upstream()  # 保存卡密线路使用的密钥
    elif args.set_smtp:  # 选择设置发件凭据时
        cmd_set_smtp()  # 保存 SMTP 授权码或密码
    elif args.init_db:  # 选择准备数据库时
        cmd_init_db()  # 建好数据库结构并检查版本记录
    elif args.init:  # 选择初始化服务端机密时
        cmd_init()  # 生成或补齐本机配置
    else:  # 没有指定操作时
        parser.print_help()  # 显示命令用法和所有开关
