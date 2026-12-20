# 串起后台发卡、兑换与版本发布
# 运行前通过环境变量提供管理员密码
"""后台 / 卡密 / 版本 流程测试。

用法：ADMIN_PWD=xxx python tests/admin_test.py [server_url]
"""  # 下面准备测试用的账号和连接

# 后台集成检查：会访问本地服务并执行管理操作，应使用隔离的测试数据库。

import os  # 访问系统环境和路径
import re  # 用正则表达式提取页面内容
import secrets  # 生成随机的测试标识
import sys  # 访问 Python 的运行参数和模块路径
import time  # 记录时间或等待异步操作
from pathlib import Path  # 用路径对象定位文件

import requests  # 向测试服务发送 HTTP 请求

ROOT = Path(__file__).resolve().parents[2]  # 向上两级找到项目根目录
sys.path.insert(0, str(ROOT / "server-api"))  # 优先从项目里的服务端目录导入模块
sys.path.insert(0, str(ROOT / "client"))  # 优先加载项目里的客户端模块

import db as server_db  # noqa: E402  # 用服务端查询函数读取测试数据
from app.api import ApiError, ServerAPI  # noqa: E402  # 用客户端请求接口并捕捉业务错误

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:47821"  # 优先用命令行指定的服务，默认连本机
ADMIN_PWD = os.environ.get("ADMIN_PWD", "")  # 从环境变量取得管理员密码
EMAIL = f"card_{int(time.time())}@test.local"  # 给本次发卡测试分配新邮箱
PASSWORD = "CardPassw0rd!"  # 注册测试账号时使用的密码
DEVICE = "card-device-" + secrets.token_hex(6)  # 随机分配设备，避免和上次冲突

ok = fail = 0  # 分别统计通过和失败的检查


def check(name, cond, detail=""):  # 记录一项检查，出错时附上详情
    global ok, fail  # 使用整个脚本共用的计数
    if cond:  # 检查通过时
        ok += 1  # 累计通过项
        print(f"  [PASS] {name}")  # 打印通过的项目名称
    else:  # 检查没通过时
        fail += 1  # 累计失败项
        print(f"  [FAIL] {name} {detail}")  # 输出失败项和排查线索


def csrf(text):  # 从表单里读取防伪令牌
    m = re.search(r'name="csrf_token" value="([^"]+)"', text)  # 匹配隐藏字段的值
    return m.group(1) if m else ""  # 取出匹配到的值，没找到就返回空串


if not ADMIN_PWD:  # 没提供管理员密码就无法继续
    sys.exit("请设置 ADMIN_PWD 环境变量")  # 提示缺少的环境变量并退出

s = requests.Session()  # 让后续请求沿用同一份 Cookie
page = s.get(f"{BASE}/admin/login", timeout=10)  # 打开后台登录页，取得会话和表单
r = s.post(f"{BASE}/admin/login", data={  # 提交管理员凭据
    "csrf_token": csrf(page.text), "username": "admin", "password": ADMIN_PWD,  # 带上防伪令牌和管理员密码
}, allow_redirects=True, timeout=10)  # 跟随跳转打开登录后的页面
check("管理员登录", r.status_code == 200 and "总览" in r.text, f"HTTP {r.status_code}")  # 确认最终进入后台总览

# 生成月卡
page = s.get(f"{BASE}/admin/cards", timeout=10)  # 打开发卡页面
token = csrf(page.text)  # 从页面里取出防伪令牌
r = s.post(f"{BASE}/admin/cards", data={  # 请求后台生成卡密
    "csrf_token": token, "plan": "month", "count": "1",  # 选择月卡，只生成一张
}, timeout=10)  # 请求超时设为 10 秒
codes = re.findall(r"AIA-[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}", r.text)  # 在返回页面中找出完整卡号
check("后台生成卡密", len(codes) == 1, f"codes={codes}")  # 确认只有一张卡
card = codes[0] if codes else ""  # 把卡号留给后面的兑换请求

# 注册新账号并登录
challenge = secrets.token_urlsafe(24)  # 生成这次网页登录专用的随机串
s2 = requests.Session()  # 普通账号单独使用一份 Cookie
ServerAPI(BASE, device_id=DEVICE).poll_ticket(challenge)  # 先让测试设备发起票据轮询
page = s2.get(f"{BASE}/login?device_id={DEVICE}&challenge={challenge}", timeout=10)  # 模拟从客户端打开登录页
token2 = csrf(page.text)  # 读取这个浏览器的防伪令牌
r = s2.post(f"{BASE}/register", data={  # 为领卡用户注册账号
    "device_id": DEVICE, "challenge": challenge,  # 让网页和客户端能对上设备与本次登录
    "csrf_token": token2, "email": EMAIL, "password": PASSWORD, "username": "CardUser",  # 填写这次生成的账号资料
}, timeout=10)  # 请求超时设为 10 秒
code_row = server_db.get_email_code(EMAIL, "register")  # 从测试库取得注册验证码
r = s2.post(f"{BASE}/register/verify", data={  # 提交注册验证
    "device_id": DEVICE, "challenge": challenge,  # 让网页和客户端能对上设备与本次登录
    "csrf_token": csrf(r.text), "email": EMAIL,  # 用验证页的防伪令牌和同一邮箱
    "code": code_row["code"] if code_row else "000000",  # 填入查到的验证码，查不到时用占位值
}, timeout=10)  # 请求超时设为 10 秒
check("验证码注册卡密测试账号", "注册成功" in r.text, f"HTTP {r.status_code}")  # 确认邮箱验证后注册成功
r = s2.post(f"{BASE}/login", data={  # 先用密码登录
    "csrf_token": token2, "email": EMAIL, "password": PASSWORD,  # 带上普通账号的凭据和防伪令牌
    "device_id": DEVICE, "challenge": challenge, "state": "", "device_name": "卡密测试机",  # 关联本次登录的设备
}, allow_redirects=False, timeout=10)  # 保留首次响应的跳转信息，最多等 10 秒
check("登录等待邮箱验证", r.status_code == 200 and "验证码登录" in r.text)  # 确认服务端要求邮箱验证
login_code = server_db.get_email_code(EMAIL, "login")  # 从测试库读取登录验证码
r = s2.post(f"{BASE}/login", data={  # 继续完成第二步验证
    "csrf_token": token2, "email": EMAIL, "mode": "code", "code": login_code["code"],  # 改用邮箱验证码提交
    "device_id": DEVICE, "challenge": challenge, "state": "", "device_name": "卡密测试机",  # 沿用刚才的设备和登录参数
}, allow_redirects=False, timeout=10)  # 保留首次响应的跳转信息，最多等 10 秒
check("账号登录", r.status_code == 302, f"HTTP {r.status_code}")  # 登录通过后应返回跳转

api = ServerAPI(BASE, device_id=DEVICE)  # 用刚登录的设备创建客户端
ticket = api.poll_ticket(challenge).get("ticket", "")  # 查询网页登录生成的票据
data = api.redeem_ticket(ticket, challenge, "卡密测试机")  # 用票据换取两种令牌
api.access_token = data["access_token"]  # 后续请求携带访问令牌
api.refresh_token = data["refresh_token"]  # 保留刷新令牌供续期使用

# 兑换卡密
redeemed = api.request("POST", "/api/v1/license/redeem", json_body={"code": card})  # 以普通用户身份兑换刚生成的月卡
check("卡密兑换成功", redeemed["license"]["status"] == "active", str(redeemed)[:120])  # 确认兑换结果已生效
lic = api.license()  # 重新向服务端查询授权
check("授权状态生效", lic["status"] == "active" and lic["days_left"] >= 29, str(lic))  # 确认月卡有效且至少还剩 29 天

# 过期卡密拦截逻辑：手动把到期时间改到过去（直接写库）
import mysql.connector  # noqa: E402  # 直接连接 MySQL
sys.path.insert(0, str(ROOT / "server-api"))  # 优先从项目里的服务端目录导入模块
import config  # noqa: E402  # 读取服务端配置

conn = mysql.connector.connect(**config.DB_CONFIG)  # 用服务端配置连接测试库
cur = conn.cursor()  # 创建用于查询和更新的游标
cur.execute("SELECT id FROM accounts WHERE email=%s", (EMAIL,))  # 按邮箱定位刚注册的用户
account_id = cur.fetchone()[0]  # 取出账号编号
cur.execute("UPDATE licenses SET expires_at = NOW() - INTERVAL 1 DAY WHERE account_id=%s", (account_id,))  # 把到期日拨到昨天，模拟月卡已过期
conn.commit()  # 提交更改，让接口能读到新期限
cur.close()  # 释放数据库游标
conn.close()  # 断开测试库连接

pre = api.preflight("deepseek-v4-pro", True)  # 模拟带有个人密钥的模型请求
check("卡密过期后仅允许个人密钥", pre["route"] == "api_key")  # 过期后不能再用月卡额度

# 版本强制更新
page = s.get(f"{BASE}/admin/versions", timeout=10)  # 读取后台版本发布表单
release = ServerAPI(BASE, device_id=DEVICE).get_version("0.0.0")  # 模拟旧客户端查询当前版本
r = s.post(f"{BASE}/admin/versions", data={  # 重新发布已有版本信息
    "csrf_token": csrf(page.text), "version": release["version"],  # 沿用已发布的版本号
    "download_url": release["download_url"], "sha256": release["sha256"], "notes": release["notes"],  # 保留下载地址、文件摘要和说明
}, timeout=10)  # 请求超时设为 10 秒
check("后台发布版本", "已发布版本" in r.text, f"HTTP {r.status_code}")  # 检查页面是否提示发布成功
ver = ServerAPI(BASE, device_id=DEVICE).get_version("0.0.1")  # 以很旧的版本号请求更新
check("旧版本被强制更新", ver["force"] is True, str(ver)[:120])  # 确认服务端要求强制升级

# 后台解绑/封禁操作：解封之前 e2e 测试留下的账号
page = s.get(f"{BASE}/admin/accounts", timeout=10)  # 打开后台账号列表
token = csrf(page.text)  # 从页面里取出防伪令牌
m = re.search(r"e2e_\d+@test\.local", page.text)  # 在列表中寻找端到端测试留下的邮箱
if m:  # 找到测试账号后才执行解封
    acc = server_db.get_account_by_email(m.group(0))  # 按匹配的邮箱查询账号编号
    r = s.post(f"{BASE}/admin/accounts/{acc['id']}/unban", data={  # 向后台提交解封操作
        "csrf_token": token, "note": "自动测试解封",  # 携带防伪令牌并注明测试用途
    }, timeout=10)  # 请求超时设为 10 秒
    check("后台解封账号", r.status_code == 200, f"HTTP {r.status_code}")  # 确认解封请求完成

print(f"\n结果: {ok} 通过 / {fail} 失败")  # 汇总所有检查结果
sys.exit(1 if fail else 0)  # 只要有一项失败就以非零状态退出
