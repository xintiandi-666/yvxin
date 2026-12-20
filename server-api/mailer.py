"""邮件发送（QQ / Gmail / 企业 SMTP）。未配置时返回失败，验证码仍可在后台查看。"""  # 集中处理验证码邮件和发件账号的验证

# 邮件验证码发送出口；SMTP 连接参数来自配置，调用前可用 configured 检查是否已配置。

import logging  # 记录发件服务器是否接受了请求
import os  # 检查环境变量里已有的发件设置
import smtplib  # 连接发件服务器并提交邮件
import ssl  # 为邮件连接准备 TLS 加密
from contextlib import contextmanager  # 让调用方能用 with 借用连接
from email import policy  # 按 SMTP 要求组织邮件格式
from email.message import EmailMessage  # 组装邮件头和两种正文
from email.utils import formataddr, formatdate, make_msgid  # 生成发件人、发送时间和邮件编号

import config  # 读取当前生效的邮箱和站点配置

logger = logging.getLogger("ai-agent")  # 沿用服务端的日志记录器


def configured() -> bool:  # 检查发送邮件需要的资料是否齐全
    return bool(config.SMTP_HOST and config.SMTP_USER and config.SMTP_PASSWORD)  # 服务器地址、账号和密码都要有值


@contextmanager  # 用 with 管理登录后的连接
def smtp_connection(host, port, user, password):  # 按给定的邮箱设置建立发件连接
    """465 直接建立加密连接，其他端口先升级为 TLS 再认证。"""  # 端口不同，开始加密的时机也不同
    context = ssl.create_default_context()  # 采用系统默认的证书校验设置
    if port == 465:  # 465 端口从连接开始就加密
        connection = smtplib.SMTP_SSL(host, port, timeout=10, context=context)  # 直接建立加密连接，超时设为 10 秒
    else:  # 其他端口要先连接再升级
        connection = smtplib.SMTP(host, port, timeout=10)  # 先建立普通 SMTP 连接，超时同样是 10 秒
    with connection as server:  # 处理结束后由连接对象退出会话
        if port != 465:  # 检查当前连接是否还需要升级
            server.starttls(context=context)  # 先启用 TLS 加密
        server.login(user, password)  # 再用发件账号和密码登录
        yield server  # 把已登录的连接临时交给调用方


def bind_qq(user, password):  # 核对 QQ 邮箱授权码后再保存发件配置
    """仅认证 QQ 发件账号，验证成功后原子替换 SMTP 配置，保留其他机密的原始密文。"""  # 这个步骤只验证登录，不发送测试邮件
    host, port = "smtp.qq.com", 465  # QQ 邮箱使用 465 加密端口
    values = {"SMTP_HOST": host, "SMTP_PORT": str(port), "SMTP_USER": user, "SMTP_PASSWORD": password}  # 整理四项待保存的配置，端口也按文字存
    if any(os.getenv(key) and os.getenv(key) != value for key, value in values.items()):  # 检查与环境里已有的设置是否冲突
        return False, "环境变量或 .env 中已有 SMTP 配置，请先移除冲突项并重启服务。"  # 提醒先处理冲突，避免保存后仍用旧配置
    try:  # 在写文件前先试着登录
        with smtp_connection(host, port, user, password):  # 尝试连接并认证发件账号
            pass  # 登录成功就退出连接
    except smtplib.SMTPAuthenticationError:  # 邮件服务器拒绝了账号或授权码
        return False, "QQ 邮箱验证失败，请检查 SMTP 服务是否开启，以及邮箱地址和授权码是否正确。"  # 提示检查 SMTP 开关、账号和授权码
    except (OSError, ValueError, smtplib.SMTPException):  # 连接、参数或邮件协议出了问题
        return False, "无法连接 QQ 邮箱，请检查服务器网络后重试。"  # 提醒检查服务器的网络情况

    try:  # 验证通过后再尝试写入
        config.save_local_settings(values)  # 交给配置模块加密保存并立即生效
    except (OSError, ValueError, TypeError):  # 处理文件或配置格式相关错误
        return False, "保存加密配置失败，请检查服务端文件权限。"  # 告诉用户本地配置没有保存成功
    return True, "QQ 邮箱已验证并绑定"  # 向后台返回绑定成功的消息


def send_code(to_email: str, code: str, purpose: str) -> tuple[bool, str]:  # 按用途生成验证码邮件并返回发件结果
    title = {  # 不同操作需要不同的邮件标题
        "register": "注册验证码",  # 新用户注册时用的标题
        "login": "登录验证码",  # 登录账号时用的标题
        "reset": "修改密码验证码",  # 修改密码时用的标题
        "delete": "注销账号验证码",  # 注销账号时用的标题
    }.get(purpose, "验证码")  # 其他用途统一显示验证码
    html = (  # 先拼出支持富文本的邮件正文
        f'<div style="font-family:-apple-system,Segoe UI,Microsoft YaHei,sans-serif;'  # 按收件设备选择系统字体
        f'background:#f7f7f4;padding:28px;">'  # 给整封信加浅色背景和留白
        f'<div style="max-width:460px;margin:0 auto;background:#fff;border:1px solid #e9e8e3;'  # 让白色内容卡片居中，限制最大宽度
        f'border-radius:14px;padding:28px;">'  # 给卡片加圆角和内边距
        f'<h2 style="margin:0 0 10px;font-size:20px;color:#1d1d1b;">{config.SITE_NAME}</h2>'  # 在卡片顶部显示站点名
        f'<p style="color:#6b6b65;font-size:13px;">你的{title}：</p>'  # 说明这次验证码用在哪个操作上
        f'<div style="font-size:30px;font-weight:700;letter-spacing:8px;color:#1d1d1b;'  # 放大加粗验证码，并拉开数字间距
        f'padding:12px 0 18px;">{code}</div>'  # 填入验证码，跟上下文字隔开
        f'<p style="color:#8a8a85;font-size:12px;line-height:1.7;">'  # 安全提示用较小的浅灰字
        f'有效期 {config.EMAIL_CODE_TTL_MIN} 分钟，请勿泄露给他人。<br>'  # 显示配置规定的有效时间，提醒不要泄露
        f'如非本人操作，请忽略本邮件。</p>'  # 补上非本人操作时的处理提示
        f'</div></div>'  # 结束内容卡片和外层背景
    )  # 合成完整的 HTML 正文
    text = (f"你的{title}是 {code}，{config.EMAIL_CODE_TTL_MIN} 分钟内有效。\n"  # 纯文本邮件也写明用途、验证码和有效时间
            f"请勿向他人透露验证码。如非本人操作，请忽略本邮件。\n{config.SITE_NAME}")  # 补上安全提醒和站点署名
    return _deliver(to_email, title, text, html, purpose)  # 把两种正文一起交给发件函数


def _deliver(to_email, title, text, html, purpose):  # 用当前发件账号向指定收件人投递邮件
    with config.settings_lock:  # 读取配置时避免后台同时更换发件账号
        if not configured():  # 检查必要的发件参数
            return False, "邮件服务未配置"  # 配置没配齐就直接返回失败
        host, port = config.SMTP_HOST, config.SMTP_PORT  # 记下这次使用的服务器和端口
        user, password = config.SMTP_USER, config.SMTP_PASSWORD  # 同时记下匹配的账号和密码
    # 使用标准 SMTP 换行，提供纯文本和 HTML 两种正文，便于收件服务解析。
    message = EmailMessage(policy=policy.SMTP)  # 创建符合 SMTP 格式的邮件
    message["Subject"] = f"{config.SITE_NAME} {title}"  # 邮件主题包含站点名和验证码用途
    message["From"] = formataddr((config.SMTP_FROM_NAME, user))  # 把发件人名称和邮箱拼成标准地址
    message["To"] = to_email  # 填入收件邮箱
    message["Date"] = formatdate(localtime=True)  # 按本地时间写入发送日期
    message["Message-ID"] = make_msgid(domain=user.rsplit("@", 1)[-1])  # 用发件邮箱的域名生成本封邮件的唯一编号
    message.set_content(text, charset="utf-8", cte="base64")  # 先放纯文本，供不显示 HTML 的邮箱阅读
    message.add_alternative(html, subtype="html", charset="utf-8", cte="base64")  # 再附上有排版的 HTML 正文
    accepted = False  # 先假定发件服务器还没收下邮件
    try:  # 捕获登录、发送或退出连接时的错误
        with smtp_connection(host, port, user, password) as server:  # 建立并登录本次发件连接
            server.sendmail(user, [to_email], message.as_bytes())  # 把完整邮件转成字节后交给发件服务器
            accepted = True  # 服务器已接受邮件，收件箱到达时间另算
    except (OSError, ValueError, smtplib.SMTPException) as exc:  # 处理网络、参数和 SMTP 错误
        # DATA 已获确认后，即使退出连接失败也不要作废用户手上的验证码。
        if not accepted:  # 只在服务器还没收下邮件时报告失败
            status = getattr(exc, "smtp_code", None)  # 尝试提取服务器返回的状态码
            if isinstance(exc, smtplib.SMTPRecipientsRefused):  # 收件地址被拒绝时，错误按收件人保存
                status = exc.recipients.get(to_email, (None,))[0]  # 单独取出当前地址对应的错误码
            logger.warning("SMTP failed purpose=%s error=%s status=%s", purpose, type(exc).__name__, status)  # 日志只记录用途、错误类型和状态码
            return False, "验证码邮件发送失败，请稍后重试或联系客服。"  # 提示稍后重试或联系支持
    logger.info("SMTP accepted purpose=%s", purpose)  # 记录服务器接受了哪类邮件
    return True, "发件服务器已接受邮件"  # 返回服务器已接受的结果
