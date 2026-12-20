"""模拟上游流的独立用量帧、断流和普通 JSON。"""  # 检查模型回复的用量统计和断流处理
import json  # 读写 JSON 数据
import sys  # 访问 Python 的运行参数和模块路径
import unittest  # 使用标准库的测试用例和断言
from pathlib import Path  # 用路径对象定位文件
from unittest.mock import Mock, patch  # 模拟外部依赖并记录调用

from flask import Flask, g  # 搭建应用并读写当前请求的数据

root = Path(__file__).resolve().parents[1]  # 从测试文件定位项目根目录
sys.path[:0] = [str(root / "client"), str(root / "server-api")]  # 同时加载客户端和服务端的模型代码
from routes import api  # 加载客户端接口路由
from app import providers  # 调用实际的模型接口适配器


class UsageTests(unittest.TestCase):  # 检查用量日志和模型请求去向
    def setUp(self):  # 每个用例开始前重新准备环境
        self.app = Flask(__name__)  # 创建请求所需的 Flask 环境
        self.enterContext(patch.object(api.config, "UPSTREAM_API_KEY", "test"))  # 设置没有实际权限的上游密钥
        self.db = self.enterContext(patch.object(api, "db"))  # 用模拟对象记录数据库调用
        self.db.license_payload.return_value = {"status": "active"}  # 默认提供一份有效授权
        self.post = self.enterContext(patch.object(api.requests, "post"))  # 拦截真实的模型请求
        self.resp = self.post.return_value  # 取得要交给代理的模拟响应
        self.resp.status_code = 200  # 默认请求能正常到达上游
        self.usage = b'{"choices":[],"usage":{"prompt_tokens":123,"completion_tokens":45}}'  # 准备只包含用量、不包含回复文本的一帧

    def send(self, stream=True):  # 模拟一次聊天，默认采用流式回复
        body = dict(model=api.MODELS[0]["id"], messages=[{"role":"user","content":"test"}], stream=stream)  # 选清单中的第一个模型并附一条短消息
        with self.app.test_request_context("/chat", method="POST", json=body):  # 把请求体放入聊天接口的请求环境
            g.claims = {"jti":"test", "sub":1, "dev":"desktop"}  # 设置已验证的令牌信息
            g.account = {"id":1}  # 指定当前账号
            response = api.chat.__wrapped__()  # 直接调用认证之后的聊天处理函数
        return response  # 留给用例读取响应内容

    def test_all_card_routes(self):  # 逐个检查模型的卡密和个人密钥线路
        keys = {name: "test-" + p for p, name in api.config.PROVIDER_KEYS.items()}  # 给不同服务商配上可辨认的测试密钥
        self.enterContext(patch.multiple(api.config, **keys))  # 临时启用这些服务商的密钥
        self.enterContext(patch.object(api, "api_ok", side_effect=lambda data: data))  # 成功时直接返回数据，方便检查线路
        self.enterContext(patch.object(api, "api_err", side_effect=lambda code, *args, **kw: code))  # 失败时只保留错误码
        for item in api.MODELS:  # 遍历服务端支持的所有模型
            provider = item["provider"]  # 从模型清单查出真正的服务商
            body = dict(model=item["id"], messages=[{"role":"user", "content":"test"}],  # 构造这个模型的聊天请求
                        provider="wrong", base_url="https://example.invalid", has_api_key=True)  # 故意填写错误的服务商和地址
            with self.app.test_request_context(json=body):  # 模拟收到这份请求
                g.claims = {"jti":"test", "sub":1, "dev":"desktop"}  # 提供一份已验证的客户端身份
                g.account = {"id":1}  # 指定当前测试账号
                for status in ("expired", "none", "revoked"):  # 覆盖过期、未授权和已撤销
                    self.db.license_payload.return_value = {"status": status}  # 切换当前账号的授权状态
                    self.assertEqual(api.model_preflight.__wrapped__()["route"], "api_key")  # 没有有效授权时预检应选择个人密钥
                    self.assertEqual(api.chat.__wrapped__(), "card_required")  # 服务端代理仍应要求有效卡密
                self.post.assert_not_called()  # 请求不能到达上游
                self.db.license_payload.return_value = {"status": "active"}  # 恢复为有效授权
                self.assertEqual(api.model_preflight.__wrapped__()["route"], "card")  # 预检应改选卡密线路
                self.resp.iter_lines.return_value = [b"data: [DONE]"]  # 给上游回复放一个正常的结束标记
                api.chat.__wrapped__().get_data()  # 读完响应，确保实际触发代理请求
                args, kw = self.post.call_args  # 提取上游请求地址和参数
                self.assertEqual(args[0], api.PROVIDER_BASE_URLS[provider] + "/chat/completions")  # 必须使用服务商清单中的官方地址
                self.assertEqual(kw["headers"]["Authorization"], "Bearer test-" + provider)  # 发出的密钥要与服务商对应
                self.assertFalse(kw["allow_redirects"])  # 代理不应自动跟随跳转
                self.post.reset_mock()  # 清空记录，方便单独检查下一种情况
                with patch.object(api.config, api.config.PROVIDER_KEYS[provider], ""):  # 模拟该服务商暂未配置密钥
                    self.assertEqual(api.chat.__wrapped__(), "card_not_ready")  # 聊天接口应提示卡密线路未就绪
                    self.assertEqual(api.model_preflight.__wrapped__()["route"], "api_key")  # 预检应切到个人密钥
                    self.post.assert_not_called()  # 仍不应请求上游

    def test_usage_frame(self):  # 检查单独一帧返回的用量是否记账
        self.resp.iter_lines.return_value = [b"data: " + self.usage, b"", b"data: [DONE]", b""]  # 模拟先返回用量，再正常结束
        response = self.send()  # 发起流式请求
        self.assertIn(b"[DONE]", response.get_data())  # 结束标记应转给客户端
        self.assertTrue(self.post.call_args.kwargs["json"]["stream_options"]["include_usage"])  # 确认已向上游要求返回用量
        self.db.add_model_log.assert_called_once()  # 同一请求只应写一条日志
        self.assertEqual(self.db.add_model_log.call_args.args[3:], ("ok", 123, 45))  # 核对成功状态和输入、输出数量

    def test_missing_and_interrupted(self):  # 区分正常结束但缺少用量和意外断流
        for chunks, status in (([b"data: [DONE]"], "usage_missing"), ([b"data: {}"], "interrupted")):  # 前者有结束标记，后者只有数据
            self.resp.iter_lines.return_value = chunks  # 依次换成两种模拟回复
            self.send().get_data()  # 把回复完整读完，触发日志写入
            self.assertEqual(self.db.add_model_log.call_args.args[3], status)  # 检查记录的状态能区分两种情况

    def test_json_usage(self):  # 检查普通 JSON 回复中的用量
        self.resp.content = self.usage  # 把用量放在完整响应正文中
        self.assertEqual(self.send(False).get_data(), self.usage)  # 非流式回复应原样返回
        self.assertEqual(self.db.add_model_log.call_args.args[3:], ("ok", 123, 45))  # 日志也应记录正确的用量

    def test_flash_api_key_and_old_catalog(self):  # 检查个人密钥调用能否识别旧版 Flash 名称
        legacy = "deepseek-v4.1-flash"  # 保留旧清单中的模型名
        flash = next(m for m in api.MODELS if m["id"] == "deepseek-flash")  # 从当前模型表找到 Flash 的定义
        self.addCleanup(providers.apply_catalog, {})  # 用例结束时恢复默认模型清单
        providers.apply_catalog({"models": [dict(flash, id=legacy)],  # 模拟收到使用旧名称的模型清单
                                 "provider_urls": api.PROVIDER_BASE_URLS})  # 沿用服务端提供的地址
        self.assertEqual(providers.MODEL_CATALOG[0]["id"], "deepseek-flash")  # 加载后应改成当前模型名
        self.resp.iter_lines.return_value = [b'data: {"choices":[{"delta":{"content":"OK"}}]}',  # 模拟上游发来一小段文本
                                            b"data: [DONE]"]  # 接着正常结束
        result = list(providers.stream_provider("deepseek", "test", legacy,  # 用旧模型名发起个人密钥请求
                      [{"role":"user","content":"test"}], [{"type":"function"}]))  # 附上一条消息和工具定义
        self.assertEqual(result[0]["text"], "OK")  # 确认收到预期的文本内容
        payload = self.post.call_args.kwargs["json"]  # 读取实际发往上游的请求体
        self.assertEqual(payload["model"], "deepseek-flash")  # 上游应收到通用的新模型名
        self.assertEqual(payload["thinking"], {"type": "disabled"})  # 本次工具调用应关闭思考模式

    def test_flash_card_and_preflight(self):  # 检查卡密线路也能处理新旧模型名称
        for model in ("deepseek-v4.1-flash", "deepseek-flash"):  # 两种名称都跑一次
            body = dict(model=model, messages=[{"role":"user","content":"test"}],  # 构造本轮模型和用户消息
                        tools=[{"type":"function"}])  # 加入一个函数工具
            with self.app.test_request_context("/chat", method="POST", json=body):  # 在模拟的聊天请求中执行检查
                g.claims = {"jti":"test", "sub":1, "dev":"desktop"}  # 补上客户端的身份信息
                g.account = {"id":1}  # 指定当前登录账号
                self.assertEqual(api._request_model(body), "deepseek-flash")  # 预处理后应得到同一个标准模型名
                self.resp.iter_lines.return_value = [b"data: [DONE]"]  # 模拟上游正常结束
                api.chat.__wrapped__().get_data()  # 运行代理并读取完整回复
                payload = self.post.call_args.kwargs["json"]  # 提取实际发出的请求体
                self.assertEqual(payload["model"], "deepseek-flash")  # 发给上游的名称应一致
                self.assertEqual(payload["thinking"], {"type":"disabled"})  # 卡密请求同样要关闭思考模式

    def test_catalog(self):  # 检查模型清单更新和非法地址回退
        self.assertEqual(api.MODELS, providers.MODEL_CATALOG)  # 初始时客户端和服务端清单应相同
        original = list(providers.MODEL_CATALOG)  # 保留原清单用来比较
        self.addCleanup(providers.apply_catalog, {})  # 测试后恢复默认内容
        new = dict(original[0], id="new")  # 复制一个模型并改用新的标识
        providers.apply_catalog(dict(models=[new], provider_urls=api.PROVIDER_BASE_URLS))  # 用正确的服务商地址更新清单
        self.assertEqual(providers.MODEL_CATALOG, [new])  # 确认新清单已应用
        providers.apply_catalog(dict(models=[new], provider_urls={"deepseek": "https://example.invalid"}))  # 再用不受信任的服务地址尝试更新
        self.assertEqual(providers.MODEL_CATALOG, original)  # 发现地址异常时应恢复原清单
