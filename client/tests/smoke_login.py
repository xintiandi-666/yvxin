# 检查登录凭据能否跨窗口复用
# 无需显示窗口，服务端要先启动
"""客户端集成冒烟测试：网页登录 → 令牌落注册表 → 静默恢复登录 → 主窗口。

需要服务端已启动。运行：QT_QPA_PLATFORM=offscreen python tests/smoke_login.py
"""  # 下方开始准备冒烟测试

# 登录冒烟脚本涉及本地服务与测试账号；请在测试环境运行，勿当作离线单元测试。

import os  # 访问系统环境和路径
import re  # 用正则表达式提取页面内容
import secrets  # 生成随机的测试标识
import sys  # 访问 Python 的运行参数和模块路径
import time  # 记录时间或等待异步操作
from pathlib import Path  # 用路径对象定位文件

import requests  # 向测试服务发送 HTTP 请求

CLIENT = Path(__file__).resolve().parents[1]  # 找到客户端源码目录
ROOT = CLIENT.parent  # 再上一级就是项目根目录
sys.path.insert(0, str(ROOT / "server-api"))  # 优先从项目里的服务端目录导入模块
sys.path.insert(0, str(CLIENT))  # 让脚本能导入客户端的 app 包

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # 默认在后台运行界面测试

from PyQt5.QtCore import QTimer  # noqa: E402  # 用定时器安排界面操作
from PyQt5.QtWidgets import QApplication  # noqa: E402  # 启动 Qt 事件循环

from app import registry_store, settings  # noqa: E402  # 读写客户端登录记录和设置
from app.api import ServerAPI  # noqa: E402  # 用客户端发起服务端请求
from app.ui.login_window import LoginWindow  # noqa: E402  # 创建真实的登录窗口

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:47821"  # 优先用命令行指定的服务，默认连本机
EMAIL = f"client_{int(time.time())}@test.local"  # 用时间戳区分每次注册的邮箱
PASSWORD = "ClientPassw0rd!"  # 只用于这个临时账号
DEVICE = registry_store.device_id()  # 沿用本机的设备标识


def csrf(text):  # 从表单取出防伪令牌
    m = re.search(r'name="csrf_token" value="([^"]+)"', text)  # 匹配隐藏字段的值
    return m.group(1) if m else ""  # 取出匹配到的值，没找到就返回空串


def prepare_account():  # 注册测试账号并换取登录令牌
    challenge = secrets.token_urlsafe(24)  # 生成这次网页登录专用的随机串
    s = requests.Session()  # 让后续请求沿用同一份 Cookie
    ServerAPI(BASE, device_id=DEVICE).poll_ticket(challenge)  # 先模拟客户端等待网页登录
    page = s.get(f"{BASE}/login?device_id={DEVICE}&challenge={challenge}", timeout=10)  # 带着同一组参数打开登录页
    token = csrf(page.text)  # 从页面里取出防伪令牌
    r = s.post(f"{BASE}/register", data={  # 提交注册表单
        "device_id": DEVICE, "challenge": challenge,  # 让网页和客户端能对上设备与本次登录
        "csrf_token": token, "email": EMAIL, "password": PASSWORD, "username": "客户端测试",  # 填入防伪令牌和新账号资料
    }, timeout=10)  # 请求超时设为 10 秒
    import db  # 调用服务端的数据库操作
    code_row = db.get_email_code(EMAIL, "register")  # 直接从测试库取注册验证码
    s.post(f"{BASE}/register/verify", data={  # 把验证码交给服务端核对
        "device_id": DEVICE, "challenge": challenge,  # 让网页和客户端能对上设备与本次登录
        "csrf_token": csrf(r.text), "email": EMAIL,  # 用验证页里的令牌和注册邮箱
        "code": code_row["code"] if code_row else "000000",  # 填入查到的验证码，查不到时用占位值
    }, timeout=10)  # 请求超时设为 10 秒
    r = s.post(f"{BASE}/login", data={  # 先用密码发起登录
        "csrf_token": token, "email": EMAIL, "password": PASSWORD, "device_id": DEVICE,  # 带上邮箱、密码和设备标识
        "challenge": challenge, "state": "", "device_name": registry_store.device_name(),  # 补齐本次登录参数和电脑名称
    }, allow_redirects=False, timeout=10)  # 保留首次响应的跳转信息，最多等 10 秒
    assert r.status_code == 200 and "验证码登录" in r.text  # 确认页面要求输入邮箱验证码
    login_code = db.get_email_code(EMAIL, "login")  # 从测试库取这次登录的验证码
    r = s.post(f"{BASE}/login", data={  # 再次提交登录表单
        "csrf_token": token, "email": EMAIL, "mode": "code", "code": login_code["code"],  # 切换到验证码登录
        "device_id": DEVICE, "challenge": challenge, "device_name": registry_store.device_name(),  # 让服务端认出是同一台电脑
    }, allow_redirects=False, timeout=10)  # 保留首次响应的跳转信息，最多等 10 秒
    assert r.status_code == 302, f"login failed HTTP {r.status_code}"  # 登录成功后应该跳转
    api = ServerAPI(BASE, device_id=DEVICE)  # 以当前设备的身份连接服务端
    ticket = api.poll_ticket(challenge).get("ticket", "")  # 取回网页登录产生的票据
    data = api.redeem_ticket(ticket, challenge, registry_store.device_name())  # 用票据换取访问和刷新令牌
    return data  # 交给主流程模拟下次登录


def main():  # 检查令牌落盘后能否自动登录
    saved = (registry_store.access_token(), registry_store.refresh_token(),  # 先备份用户现有的两个令牌
             registry_store.get("AccountEmail"), registry_store.remember_login())  # 也记下邮箱和记住登录的选项
    data = prepare_account()  # 准备已完成网页验证的账号
    registry_store.save_tokens(data["access_token"], data["refresh_token"], EMAIL)  # 把测试账号的令牌写进注册表
    print("[PASS] 令牌已写入注册表（DPAPI 加密）")  # 标记令牌写入步骤已完成

    app = QApplication([])  # 创建 Qt 应用
    window = LoginWindow(settings.load())  # 用本地设置构造登录窗口
    window.show()  # 显示窗口以触发自动登录

    result = {}  # 收集登录成功信号带回的数据

    def on_success(payload, api):  # 收到登录结果后保存关键字段
        result["email"] = payload["account"]["email"]  # 记录实际登录的邮箱
        result["license"] = payload["license"]["status"]  # 记录账号的授权状态
        app.quit()  # 结果已到，不必再等超时

    window.login_success.connect(on_success)  # 登录成功时调用上面的函数
    QTimer.singleShot(15000, app.quit)  # 超过 15 秒就停止等待
    app.exec_()  # 运行事件循环，等待登录结果

    if result.get("email") == EMAIL:  # 确认恢复的是刚才的测试账号
        print(f"[PASS] 静默登录恢复成功：{result['email']}，授权={result['license']}")  # 打印恢复的账号和授权状态
        ok = True  # 允许继续检查主窗口
    else:  # 没有恢复出预期的账号
        print("[FAIL] 静默登录未完成")  # 提示自动登录没有完成
        ok = False  # 跳过需要登录的窗口检查

    # 打开主窗口验证构造
    if ok:  # 登录成功后再创建主窗口
        from app.ui.main_window import MainWindow  # 此时才加载主窗口模块
        api = ServerAPI(BASE, access_token=registry_store.access_token(),  # 用注册表里恢复的访问令牌连接
                        refresh_token=registry_store.refresh_token(),  # 带上刷新令牌以便续期
                        device_id=DEVICE, on_tokens=lambda a, r: registry_store.save_tokens(a, r, EMAIL))  # 刷新时也把新令牌存回注册表
        me = api.me()  # 查询当前账号和授权
        win = MainWindow(api, {"account": me["account"], "license": me["license"]}, settings.load())  # 按实际登录流程组装主窗口参数
        win.show()  # 显示主窗口
        print("[PASS] 主窗口创建成功")  # 记录窗口已成功打开
        win.close()  # 检查完成后关闭窗口

    # 恢复测试开始前的登录态，避免清掉用户自己的免登录令牌
    if saved[0]:  # 测试前如果已有访问令牌
        registry_store.save_tokens(saved[0], saved[1], saved[2])  # 把用户之前的令牌和邮箱写回去
        print("[INFO] 已恢复原有登录令牌")  # 告知原登录信息已恢复
    else:  # 测试前未保存访问令牌
        registry_store.clear_tokens()  # 删除本次写入的测试凭据
        print("[INFO] 已清理测试令牌")  # 确认清理步骤已完成
    sys.exit(0 if ok else 1)  # 让命令行通过退出码判断测试结果


if __name__ == "__main__":  # 仅在直接运行脚本时执行
    main()  # 执行登录冒烟测试
