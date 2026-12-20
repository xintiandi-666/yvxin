# 从网页登录一路检查到多设备封禁
# 命令行可以指定要联调的服务地址
"""端到端联调：网页登录 → 客户端换令牌 → 验签 API → 多设备违规。

运行：python tests/e2e_test.py [server_url]
"""  # 下面准备联调环境

# 端到端检查：覆盖账号、授权和模型接口，依赖运行中的服务及测试数据库。

import re  # 用正则表达式提取页面内容
import secrets  # 生成随机的测试标识
import sys  # 访问 Python 的运行参数和模块路径
import time  # 记录时间或等待异步操作
from pathlib import Path  # 用路径对象定位文件

import requests  # 向测试服务发送 HTTP 请求

ROOT = Path(__file__).resolve().parents[2]  # 向上两级找到项目根目录
sys.path.insert(0, str(ROOT / "server-api"))  # 优先从项目里的服务端目录导入模块
sys.path.insert(0, str(ROOT / "client"))  # 优先加载项目里的客户端模块

import db  # noqa: E402  # 调用服务端的数据库操作
from app.api import ApiError, ServerAPI  # noqa: E402  # 用客户端请求接口并捕捉业务错误

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:47821"  # 优先用命令行指定的服务，默认连本机
DEVICE1 = "e2e-device-" + secrets.token_hex(6)  # 给首次登录分配设备标识
DEVICE2 = "e2e-device-" + secrets.token_hex(6)  # 换一个独立标识模拟第二台电脑
DEVICE_NAME = "E2E 测试机"  # 给主设备取一个便于识别的名字
EMAIL = f"e2e_{int(time.time())}@test.local"  # 用时间戳区分每次注册的账号
PASSWORD = "E2ePassw0rd!"  # 测试账号的登录密码

ok_count = 0  # 记录通过了几项
fail_count = 0  # 记录失败了几项


def check(name, cond, detail=""):  # 统一记录每一步的检查结果
    global ok_count, fail_count  # 让各步骤共用两项计数
    if cond:  # 条件满足时
        ok_count += 1  # 累计通过项
        print(f"  [PASS] {name}")  # 打印通过的项目名称
    else:  # 条件没满足时
        fail_count += 1  # 累计失败项
        print(f"  [FAIL] {name} {detail}")  # 附上响应或错误码方便定位


def csrf_of(html_text):  # 从网页提取表单的防伪令牌
    m = re.search(r'name="csrf_token" value="([^"]+)"', html_text)  # 读取隐藏字段里的值
    return m.group(1) if m else ""  # 取出匹配到的值，没找到就返回空串


def web_session(device_id, challenge):  # 模拟一台设备打开网页登录页
    s = requests.Session()  # 让后续请求沿用同一份 Cookie
    ServerAPI(BASE, device_id=device_id).poll_ticket(challenge)  # 先让服务端收到客户端的轮询
    page = s.get(f"{BASE}/login?device_id={device_id}&challenge={challenge}",  # 用同一设备和随机串访问登录页
                 params={"device_name": DEVICE_NAME}, timeout=10)  # 附上设备名并设置请求超时
    return s, csrf_of(page.text)  # 一起返回浏览器会话和表单令牌


def complete_login(browser, form):  # 完成密码和邮箱验证码两步登录
    response = browser.post(f"{BASE}/login", data=form, allow_redirects=False, timeout=15)  # 先提交密码，保留原始响应
    assert response.status_code == 200 and "验证码登录" in response.text  # 页面应要求继续输入验证码
    row = db.get_email_code(EMAIL, "login")  # 直接读取测试库里的登录验证码
    assert row  # 没有生成验证码就停止测试
    form.pop("password")  # 第二次提交时去掉密码
    form.update(mode="code", code=row["code"])  # 换成验证码模式并填入收到的码
    return browser.post(f"{BASE}/login", data=form, allow_redirects=False, timeout=10)  # 返回验证结果，留给调用方检查跳转


print(f"服务端: {BASE}")  # 显示本次连接的服务地址
print(f"测试账号: {EMAIL}\n")  # 记下账号，方便事后查询

# 1. 注册
s1, token = web_session(DEVICE1, "challenge-1")  # 第一台设备打开注册入口
r = s1.post(f"{BASE}/register", data={  # 提交注册表单
    "device_id": DEVICE1, "challenge": "challenge-1",  # 把注册请求关联到第一台设备
    "csrf_token": token, "email": EMAIL, "password": PASSWORD, "username": "E2E",  # 填写账号资料和防伪令牌
}, timeout=10)  # 请求超时设为 10 秒
check("提交注册并生成验证码", r.status_code == 200 and "验证邮箱" in r.text,  # 检查是否进入邮箱验证页面
      f"HTTP {r.status_code}")  # 检查失败时显示实际状态码
code_row = db.get_email_code(EMAIL, "register")  # 获取这次注册的验证码
r = s1.post(f"{BASE}/register/verify", data={  # 提交邮箱验证表单
    "device_id": DEVICE1, "challenge": "challenge-1",  # 沿用注册时的设备参数
    "csrf_token": csrf_of(r.text), "email": EMAIL,  # 使用验证页签发的表单令牌
    "code": code_row["code"] if code_row else "000000",  # 填入查到的验证码，查不到时用占位值
}, timeout=10)  # 请求超时设为 10 秒
check("验证码注册成功", r.status_code == 200 and "注册成功" in r.text,  # 确认服务端已经创建账号
      f"HTTP {r.status_code}")  # 检查失败时显示实际状态码

# 2. 网页登录（触发绑定设备 + 票据）
challenge = secrets.token_urlsafe(24)  # 生成这次网页登录专用的随机串
s1, token = web_session(DEVICE1, challenge)  # 为第一台设备重新打开登录页
r = complete_login(s1, {  # 模拟用户完成两步验证
    "csrf_token": token, "email": EMAIL, "password": PASSWORD,  # 提交测试账号的邮箱和密码
    "device_id": DEVICE1, "challenge": challenge, "state": "e2e", "device_name": DEVICE_NAME,  # 保留设备信息与登录流程标识
})  # 取得完成登录后的原始响应
location = r.headers.get("Location", "")  # 读取响应头里的跳转地址
check("网页登录成功并跳转", r.status_code == 302 and "/login/success" in location,  # 确认重定向到了登录成功页
      f"HTTP {r.status_code} {location}")  # 失败时打印状态码和实际去向

# 3. 客户端轮询取票 → 换令牌
api = ServerAPI(BASE, device_id=DEVICE1)  # 模拟第一台设备上的客户端
poll = api.poll_ticket(challenge)  # 查询这次网页登录的结果
check("轮询拿到票据", poll.get("ready") and poll.get("ticket"), str(poll)[:120])  # 确认票据已就绪并且内容不为空
ticket = poll.get("ticket", "")  # 保存真票据，稍后再兑换
try:  # 先检查无效票据会怎样
    api.redeem_ticket("bad-ticket", challenge, DEVICE_NAME)  # 故意提交一张假票据
    check("伪造票据被拒绝", False)  # 如果没有抛错就说明错误地接受了假票据
except ApiError as exc:  # 读取服务端返回的业务异常
    check("伪造票据被拒绝", exc.code == "ticket_invalid", exc.code)  # 核对拒绝原因确实是票据无效

data = api.redeem_ticket(ticket, challenge, DEVICE_NAME)  # 再用刚才留好的真票据兑换
api.access_token = data["access_token"]  # 后续接口用它证明登录身份
api.refresh_token = data["refresh_token"]  # 访问令牌到期后可用它续期
check("换取访问令牌", bool(api.access_token and api.refresh_token))  # 确认两种令牌都已签发
check("登录返回授权状态", data["license"]["status"] == "none", str(data["license"]))  # 新注册的账号应当还没有授权

# 4. 验签 API
me = api.me()  # 用已登录的客户端查询账号
check("验签 GET /me", me["account"]["email"] == EMAIL)  # 验签通过后再核对邮箱
active_version = api.get_version("0.0.0")["version"]  # 从服务端获取当前生效的版本号
ver = api.get_version(active_version)  # 以当前版本再次检查更新
check("版本接口", ver["version"] == active_version and ver["force"] is False,  # 已是最新版时不应要求强制更新
      str(ver)[:120])  # 失败时只展示响应的开头
pre = api.preflight("deepseek-v4-pro", True)  # 模拟用户自带密钥发起模型请求
check("无卡密时走 API Key 线路", pre["route"] == "api_key", str(pre)[:120])  # 无卡密的账号应使用个人密钥

# 5. 篡改响应必须被客户端拒绝
body = requests.get(f"{BASE}/api/v1/health", timeout=10).json()  # 从健康检查取得一份真实的签名响应
try:  # 用改过的签名测试客户端
    from app.api import _verify_envelope  # 用客户端的验签函数检查响应
    _verify_envelope({"payload": body["payload"], "sig": "AAAA" + body["sig"][4:]})  # 保留原数据，只替换签名头四个字符
    check("篡改签名被拒绝", False)  # 客户端若接受篡改后的签名则测试失败
except ApiError as exc:  # 捕捉客户端的验签错误
    check("篡改签名被拒绝", exc.code == "bad_signature", exc.code)  # 确保失败原因就是签名不匹配

# 6. 多设备违规（第 1、2 次警告，第 3 次封禁 1 天）
for attempt in (1, 2, 3):  # 连续做三次异地设备登录尝试
    s2, token2 = web_session(DEVICE2, f"challenge-dev2-{attempt}")  # 每次用独立的登录标识打开网页
    r = complete_login(s2, {  # 仍然使用同一个账号登录
        "csrf_token": token2, "email": EMAIL, "password": PASSWORD,  # 带上新会话的令牌和原账号密码
        "device_id": DEVICE2, "challenge": f"challenge-dev2-{attempt}",  # 把这次尝试标为来自第二台电脑
        "state": "e2e", "device_name": "第二台设备",  # 指定第二台电脑的显示名称
    })  # 取回本次尝试的结果
    if attempt < 3:  # 前两次还没达到封禁次数
        check(f"第 {attempt} 次多设备登录被拦截（警告）", r.status_code == 409,  # 应当拒绝登录并给出冲突提示
              f"HTTP {r.status_code}")  # 检查失败时显示实际状态码
    else:  # 第三次达到封禁条件
        check("第 3 次多设备登录触发封禁", r.status_code == 403 and "封禁" in r.text,  # 同时检查拒绝状态码和封禁提示
              f"HTTP {r.status_code}")  # 检查失败时显示实际状态码

# 7. 封禁后令牌失效
try:  # 用封禁前的令牌再次访问
    api.me()  # 第一台电脑重新查询账号
    check("封禁后 API 被拒绝", False)  # 仍能获取资料就说明封禁没有生效
except ApiError as exc:  # 检查拒绝请求时的具体原因
    check("封禁后 API 被拒绝", exc.code == "banned", exc.code)  # 确认服务端明确返回账号已封禁

# 8. 错误密码
s3, token3 = web_session("e2e-device-x", "challenge-x")  # 另开一个独立会话测试错误密码
r = s3.post(f"{BASE}/login", data={  # 直接提交登录表单
    "csrf_token": token3, "email": EMAIL, "password": "wrong-password",  # 故意填错测试账号的密码
    "device_id": "e2e-device-x", "challenge": "challenge-x", "state": "", "device_name": "",  # 沿用刚创建的会话参数
}, timeout=10)  # 请求超时设为 10 秒
check("错误密码被拒绝", r.status_code == 401, f"HTTP {r.status_code}")  # 错误密码应返回未通过认证

# 9. 后台登录页可访问
r = requests.get(f"{BASE}/admin/login", timeout=10)  # 以未登录状态请求后台登录页
check("后台登录页", r.status_code == 200 and "管理员登录" in r.text, f"HTTP {r.status_code}")  # 检查响应正常且确实是管理员入口

print(f"\n结果: {ok_count} 通过 / {fail_count} 失败")  # 打印通过和失败的项目数
print(f"（测试账号留在数据库中：{EMAIL}，当前状态：封禁 1 天，可在后台解封）")  # 说明测试账号仍在库中，便于手动检查
sys.exit(1 if fail_count else 0)  # 用退出码把结果传给调用脚本
