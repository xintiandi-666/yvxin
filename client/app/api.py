"""服务端 API 客户端 —— 强制校验 Ed25519 签名信封。

任何被篡改的响应都会在本层被拒绝，不会进入业务逻辑。
"""  # 普通接口先验签，再把数据交给界面

# 普通 API 响应必须先验签再使用；卡密聊天返回流式响应，由调用方负责关闭连接。

import base64  # 在二进制数据和可保存的文本之间转换
import json  # 把验过签的原文读成业务数据

import requests  # 发送 HTTP 请求
from cryptography.exceptions import InvalidSignature  # 单独处理签名对不上的情况
from cryptography.hazmat.primitives import serialization  # 读取或导出 PEM 格式的密钥
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey  # 使用 Ed25519 签名算法

from .server_pubkey import SERVER_PUBLIC_KEY_PEM  # 用随客户端分发的公钥验签
from .version import APP_VERSION  # 取当前客户端版本号

_PUBLIC_KEY = serialization.load_pem_public_key(SERVER_PUBLIC_KEY_PEM.encode())  # 启动时把内置公钥读进来
if not isinstance(_PUBLIC_KEY, Ed25519PublicKey):  # 确认公钥类型和服务端一致
    raise RuntimeError("内置服务端公钥无效")  # 公钥不对就无法核实响应来源

TIMEOUT = (8, 60)  # 连接等 8 秒，读数据等 60 秒


class ApiError(Exception):  # 让界面能按错误类型分别处理
    def __init__(self, code: str, message: str, status: int = 0, data: dict | None = None):  # 保留出错时的状态和响应
        super().__init__(message)  # 异常本身也能直接显示提示
        self.code = code  # 程序用这个代号判断原因
        self.message = message  # 给用户看的说明
        self.status = status  # 服务器返回的 HTTP 状态
        self.data = data or {}  # 保留其他详情，比如解封时间


# 先验证签名字节再解析业务数据，拒绝未经验证的响应。
def _verify_envelope(body: dict) -> dict:  # 拆开服务端签过名的响应
    try:  # 缺字段和验签失败分开处理
        raw = base64.b64decode(body["payload"])  # 还原签名时用的原始字节
        sig = base64.b64decode(body["sig"])  # 取出随数据发来的签名
        _PUBLIC_KEY.verify(sig, raw)  # 用内置公钥核对原文
        return json.loads(raw)  # 通过后才按 JSON 读取
    except (KeyError, ValueError, TypeError, json.JSONDecodeError) as exc:  # 响应缺字段或格式有误
        raise ApiError("bad_signature", "服务端响应签名无效，可能存在中间人篡改") from exc  # 响应结构不完整，无法确认来源
    except InvalidSignature as exc:  # 原文与签名对不上
        raise ApiError("bad_signature", "服务端响应签名校验失败，请检查网络环境") from exc  # 签名和原文不一致，丢弃这份响应


class ServerAPI:  # 把桌面端用到的接口集中在一起
    def __init__(self, base_url: str, access_token: str = "", refresh_token: str = "",  # 记下服务地址和两种令牌
                 device_id: str = "", on_tokens=None):  # 允许界面跟着更新登录信息
        self.base_url = base_url.rstrip("/")  # 去掉末尾的斜杠，方便拼接路径
        self.access_token = access_token  # 平时请求用这个令牌
        self.refresh_token = refresh_token  # 访问令牌失效时用它换新
        self.device_id = device_id  # 请求里要带上本机编号
        self.on_tokens = on_tokens  # 回调：刷新后持久化 (access, refresh)

    # ------------------------------------------------------------------
    def _headers(self, auth: bool) -> dict:  # 准备每次请求都要用的请求头
        headers = {"Accept": "application/json", "X-Device-Id": self.device_id,  # 声明接收 JSON，并报上设备编号
                   "X-Client-Version": APP_VERSION}  # 服务端据此判断是否需要升级
        if auth and self.access_token:  # 需要登录且手头有令牌时才带上
            headers["Authorization"] = f"Bearer {self.access_token}"  # 按 Bearer 格式发送访问令牌
        return headers  # 交给具体请求使用

    def _raw(self, method: str, path: str, *, json_body=None, auth=True,  # 统一发送请求，默认带登录信息
             timeout=TIMEOUT, stream=False):  # 允许按接口调整超时和读取方式
        try:  # 先处理连接层面的问题
            resp = requests.request(  # 调用网络库发请求
                method, f"{self.base_url}{path}",  # 合成完整网址并指定请求方式
                headers=self._headers(auth), json=json_body,  # 附上身份信息和要提交的数据
                timeout=timeout, stream=stream,  # 按调用方的要求等候和读取
            )  # 有了响应就可以检查内容
        except requests.RequestException as exc:  # 连接、超时等网络问题
            raise ApiError("network", f"无法连接服务器：{exc}") from exc  # 保留底层错误，便于定位
        if stream:  # 流式回答需要边收边读
            return resp  # 把响应交给调用方读取和关闭
        try:  # 普通接口应当返回 JSON
            body = resp.json()  # 先读出外层结构
        except ValueError as exc:  # 可能收到的是错误网页等内容
            raise ApiError("bad_response", f"服务器返回了非 JSON 数据（HTTP {resp.status_code}）") from exc  # 附上状态码方便排查
        payload = _verify_envelope(body)  # 核实响应确实来自服务端
        return resp.status_code, payload  # 一并交回状态码和已验证的数据

    # 失效令牌最多刷新并重试一次，防止认证失败形成递归请求。
    def request(self, method: str, path: str, json_body=None, auth=True, _retried=False, timeout=TIMEOUT):  # 对外提供自动续登录的请求入口
        status, payload = self._raw(method, path, json_body=json_body, auth=auth, timeout=timeout)  # 先按原来的令牌请求一次
        if payload.get("ok"):  # 服务端确认成功
            return payload.get("data")  # 调用方只需要业务数据
        if status == 401 and auth and not _retried and payload.get("code") in ("token_invalid", "session_revoked"):  # 仅在指定的登录错误下允许重试一次
            if self.refresh():  # 拿到了新令牌
                return self.request(method, path, json_body=json_body, auth=auth, _retried=True, timeout=timeout)  # 重发原请求并标明已经重试过
        raise ApiError(payload.get("code", "error"), payload.get("message", "请求失败"),  # 取服务端给出的错误和提示
                       status, payload)  # 带上原始状态和详情

    # ------------------------------------------------------------------
    def refresh(self) -> bool:  # 手动续期时调用这里
        return self._do_refresh()  # 告诉调用方有没有成功

    # 刷新成功后替换两种令牌，并调用回调持久化。
    def _do_refresh(self) -> bool:  # 用旧的刷新令牌换一对新令牌
        if not self.refresh_token:  # 没有续期凭据
            return False  # 得请用户重新登录
        try:  # 一次请求完成续期
            resp = requests.post(  # 直接发请求，避免再触发自动重试
                f"{self.base_url}/api/v1/auth/refresh",  # 访问专门的刷新接口
                headers={"Authorization": f"Bearer {self.refresh_token}",  # 这里要用刷新令牌
                         "X-Device-Id": self.device_id},  # 同时说明来自哪台设备
                timeout=TIMEOUT,  # 沿用普通接口的等待时间
            )  # 等服务端返回新凭据
            payload = _verify_envelope(resp.json())  # 先验签再接受新的登录信息
        except (requests.RequestException, ValueError, ApiError):  # 网络、响应格式或验签出了问题
            return False  # 这次没能确认刷新结果
        if not payload.get("ok"):  # 服务端报告请求失败
            return False  # 服务端拒绝续期
        data = payload["data"]  # 取出成对返回的令牌
        self.access_token = data["access_token"]  # 以后请求改用新令牌
        self.refresh_token = data["refresh_token"]  # 下次续期也要换用新的
        if self.on_tokens:  # 调用方提供了保存令牌的方法
            self.on_tokens(self.access_token, self.refresh_token)  # 让界面把新凭据存到本机
        return True  # 续期完成

    # ------------------------------------------------------------------
    def check_session(self, refresh_token, *, include_license=False):  # 在后台检查登录状态
        """只接受验签后的封禁或撤销结果；短暂断网由下次检查重试。"""  # 断网不代表账号被踢下线
        try:  # 只读状态，避免和续期请求冲突
            response = requests.get(  # 发一次轻量查询
                f"{self.base_url}/api/v1/auth/status",  # 访问会话状态接口
                params={"license": "1"} if include_license else None,  # 按需顺带查一下卡密
                headers={"Authorization": f"Bearer {refresh_token}", "X-Device-Id": self.device_id},  # 让服务端核对设备和刷新令牌
                timeout=(3, 5),  # 缩短等待，避免后台检查拖太久
            )  # 收到结果后再决定是否退出
            payload = _verify_envelope(response.json())  # 只信任签名正确的答复
        except (requests.RequestException, ValueError, ApiError):  # 网络、响应格式或验签出了问题
            return None  # 暂时查不到，等下次再试
        if include_license and payload.get("ok"):  # 要求查卡密且请求成功
            return (payload.get("data") or {}).get("license")  # 把卡密详情交回界面
        if not payload.get("ok") and payload.get("code") in {  # 只处理明确要求结束会话的错误
            "banned", "disabled", "unauthorized", "session_revoked", "token_invalid", "device_mismatch",  # 包括账号受限、令牌失效和设备不符
        }:  # 命中其中一项就告知用户
            return payload.get("message") or "登录状态已失效，请重新登录"  # 优先显示服务端给出的原因
        return None  # 没有需要显示的错误

    def health(self):  # 检查服务是否在线
        return self.request("GET", "/api/v1/health", auth=False)  # 登录前也可以测试连通性

    def get_version(self, current: str):  # 查询当前客户端是否要更新
        data = self.request("GET", f"/api/v1/version?current={current}", auth=False, timeout=(3, 6))  # 把本机版本告诉服务端
        if not isinstance(data, dict) or not isinstance(data.get("version"), str):  # 返回的数据里必须有版本字符串
            raise ApiError("bad_version", "版本信息不完整")  # 没有可靠的版本号就不能决定是否升级
        return data  # 带回下载地址等版本信息

    def poll_ticket(self, challenge: str):  # 查看浏览器是否已完成登录
        return self.request("POST", "/api/v1/auth/poll", auth=False,  # 还没登录，不携带访问令牌
                            json_body={"device_id": self.device_id, "challenge": challenge})  # 用设备和本次随机串找票据

    def redeem_ticket(self, ticket: str, challenge: str, device_name: str):  # 用一次性票据换取登录凭据
        return self.request("POST", "/api/v1/auth/ticket", auth=False, json_body={  # 提交刚刚取到的票据
            "ticket": ticket, "challenge": challenge,  # 用随机串确认是同一次登录
            "device_id": self.device_id, "device_name": device_name,  # 同时登记设备编号和名称
        })  # 由服务端返回账号和令牌等信息

    def me(self):  # 查看自己的账号资料
        return self.request("GET", "/api/v1/me")  # 查询当前登录用户

    def license(self):  # 查询卡密是否有效
        return self.request("GET", "/api/v1/license")  # 取授权状态和到期信息

    def redeem_card(self, code):  # 用当前登录身份兑换卡密
        return self.request("POST", "/api/v1/license/redeem", json_body={"code": code})  # 将卡密交给服务端校验

    def send_delete_code(self):  # 申请注销专用的邮箱验证码
        return self.request("POST", "/api/v1/account/delete-code", json_body={})  # 发给登录账号绑定的邮箱

    def delete_account(self, code, confirm_text):  # 用验证码和手动确认文字提交注销
        return self.request("POST", "/api/v1/account/delete", json_body={  # 让服务端同时核对两项确认信息
            "code": code, "confirm_text": confirm_text, "confirmed": True,  # 同时带上验证码和用户手动输入的确认语
        })  # 提交前面准备好的注销资料

    def models(self):  # 读取可选模型
        return self.request("GET", "/api/v1/models")  # 跟服务端同步模型清单

    def preflight(self, model: str, has_api_key: bool = False):  # 发送消息前先问该走哪条线路
        return self.request("POST", "/api/v1/model/preflight",  # 请服务端核对当前使用权限
                            json_body={"model": model, "has_api_key": has_api_key})  # 只说明有无个人密钥，不上传密钥内容

    def logout(self):  # 通知服务端退出登录
        try:  # 尽量撤销已有会话
            self.request("POST", "/api/v1/auth/logout")  # 发送退出请求
        except ApiError:  # 连接失败也允许本地退出
            pass  # 不用为了退出失败再要求用户登录

    # 返回未消费的响应，由流解析器读取并负责释放连接。
    def card_chat_stream(self, model: str, messages: list, tools: list | None = None):  # 用卡密时由服务端代为请求模型
        body = {"model": model, "messages": messages, "stream": True, "temperature": 0.4}  # 要求分段返回回答，固定采样温度
        if tools:  # 有工具可用时才把清单发给模型
            body["tools"] = tools  # 附上模型能调用的工具
        resp = self._raw("POST", "/api/v1/chat", json_body=body, stream=True,  # 保留连接，让调用方逐段读取
                         timeout=(8, 300))  # 生成回答可能很慢，读取可等 5 分钟
        if resp.status_code != 200:  # 对方没有返回正常响应
            text = resp.text[:300]  # 先截取一小段错误内容备用
            try:  # 优先读取服务端给出的错误
                payload = _verify_envelope(resp.json())  # 同样先核对签名
                raise ApiError(payload.get("code", "error"),  # 保留接口给出的错误代号
                               payload.get("message", "卡密线路调用失败"), resp.status_code, payload)  # 带回失败原因和状态码
            except ApiError:  # 已识别的接口错误照常往外传
                raise  # 继续把原来的错误往上抛
            except Exception:  # 连出错信息都无法正常解析
                raise ApiError("upstream", f"卡密线路调用失败（HTTP {resp.status_code}）：{text}")  # 读不出标准错误时附上状态和响应片段
        return resp  # 把响应交给调用方读取和关闭
