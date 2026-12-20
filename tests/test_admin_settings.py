"""后台凭据设置使用临时目录和测试密钥，不访问真实 SMTP 或模型。"""  # 用临时配置检查后台保存和删除凭据
import json  # 读写 JSON 数据
import os  # 访问系统环境和路径
import sys  # 访问 Python 的运行参数和模块路径
import tempfile  # 把测试文件放在临时目录
import unittest  # 使用标准库的测试用例和断言
from pathlib import Path  # 用路径对象定位文件
from unittest.mock import patch  # 临时替换被测代码的依赖

from flask import Flask  # 创建测试用的 Flask 应用

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server-api"))  # 从测试目录回到项目根目录，加载服务端模块
import config  # 读取服务端配置
from routes import admin, landing  # 加载后台和官网路由


class SettingsTests(unittest.TestCase):  # 检查邮箱与模型密钥的设置页面
    def setUp(self):  # 每个用例开始前重新准备环境
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))  # 建一个用完即清理的临时目录
        self.path = folder / "secrets.enc"  # 指定测试用的加密文件
        self.enterContext(patch.multiple(config, BASE_DIR=folder, _ENC={}, SMTP_HOST="smtp.qq.com",  # 让配置只读写临时目录并使用测试邮箱
                                         SMTP_USER="old@qq.com", SMTP_PASSWORD="test-smtp",  # 模拟已有的邮箱绑定信息
                                         SMTP_PORT=465, UPSTREAM_API_KEY=""))  # 设置邮箱端口并清空模型密钥
        self.enterContext(patch.dict(os.environ, UPSTREAM_API_KEY=""))  # 避免受机器上已有环境变量影响
        self.enterContext(patch.multiple(admin.db, create_admin_session=lambda *args: None,  # 创建后台会话时跳过写库
                                         touch_admin_session=lambda *args: True,  # 模拟会话始终有效
                                         revoke_admin_session=lambda *args: None))  # 撤销时也不操作数据库
        self.enterContext(patch.object(admin.db, "get_admin_by_id", return_value={  # 模拟查到当前管理员
            "username": "admin", "password_hash": "mock"}))  # 提供测试用户名和密码摘要
        self.check = self.enterContext(patch.object(admin.security, "verify_password", return_value=True))  # 默认通过密码检查，失败用例再切换
        app = Flask(__name__)  # 创建独立的测试应用
        app.secret_key = "test"  # 用固定的测试密钥签名会话
        app.testing = True  # 把服务端异常直接交给测试处理
        app.register_blueprint(landing.bp)  # 接入官网路由
        app.register_blueprint(admin.bp)  # 接入后台路由
        self.client = app.test_client()  # 在进程内模拟浏览器发请求
        with self.client.session_transaction() as session:  # 直接准备管理员登录后的会话
            admin._begin_admin(session, 1, "tester")  # 让浏览器以管理员身份操作
            session["csrf_token"] = "csrf"  # 固定表单防伪令牌
        self.url = "/admin/settings"  # 保存后台设置页地址
        self.data = dict(action="api_key", current_password="test", csrf_token="csrf",  # 组装修改密钥所需的表单字段
                         api_key="sk-test-no-real-key")  # 使用没有实际权限的测试密钥

    def test_email_edit(self):  # 检查修改绑定邮箱失败时的显示
        page = self.client.get(self.url).text  # 读取已绑定邮箱的设置页
        self.assertIn("修改绑定邮箱", page)  # 应提供修改入口
        self.assertNotIn("验证并绑定邮箱", page)  # 已有邮箱时不再提示首次绑定
        self.assertNotIn('name="smtp_password"', page)  # 默认页面不显示授权码输入框
        form = self.client.get(self.url + "?edit=smtp").text  # 打开邮箱编辑表单
        self.assertIn("验证并保存修改", form)  # 确认保存前会先验证
        self.assertNotIn("test-smtp", form)  # 页面不能回填原授权码
        with patch.object(admin.mailer, "bind_qq", return_value=(False, "认证失败")):  # 模拟新邮箱认证失败
            result = self.client.post(self.url, data=dict(self.data, action="smtp",  # 尝试保存邮箱设置
                                      smtp_user="new@qq.com", smtp_password="test-smtp"))  # 提交新地址和测试授权码
        self.assertIn("认证失败", result.text)  # 应把失败原因告诉管理员
        self.assertIn("old@qq.com", result.text)  # 仍显示原来的绑定邮箱
        self.assertNotIn("test-smtp", result.text)  # 报错页面也不能泄露授权码
        config.SMTP_USER = ""  # 模拟从未绑定邮箱的状态
        self.assertIn("验证并绑定邮箱", self.client.get(self.url).text)  # 此时才应提供首次绑定入口

    def test_encrypted_update(self):  # 检查加密保存和保存失败时的旧值
        config.save_local_settings({"SMTP_PASSWORD": "test-smtp"})  # 先写入一个无关的邮箱凭据
        old = json.loads(self.path.read_text())["SMTP_PASSWORD"]  # 记下邮箱密码的原始密文
        result = self.client.post(self.url, data=self.data, follow_redirects=True)  # 提交模型密钥并跟随页面跳转
        self.assertIn("修改 API Key", result.text)  # 保存成功后应提供修改入口
        self.assertNotIn(self.data["api_key"], result.text)  # 响应中不得显示密钥明文
        self.assertNotIn(self.data["api_key"], self.path.read_text())  # 文件里也不能直接找到明文
        self.assertEqual(config._load_encrypted_secrets()["UPSTREAM_API_KEY"], self.data["api_key"])  # 解密后应能读回原密钥
        self.assertEqual(json.loads(self.path.read_text())["SMTP_PASSWORD"], old)  # 邮箱密码的密文应保持原样
        self.assertNotIn(self.data["api_key"], self.client.get(self.url + "?edit=api_key").text)  # 重新打开编辑页也不回填密钥
        with patch.object(config.crypto_util, "encrypt", side_effect=OSError()):  # 模拟系统加密操作失败
            response = self.client.post(self.url, data=dict(self.data, api_key="sk-replacement-test"))  # 尝试替换原密钥
        self.assertIn("保存失败", response.text)  # 界面应明确提示保存失败
        self.assertEqual(config.UPSTREAM_API_KEY, self.data["api_key"])  # 运行中的配置仍用原密钥
        self.assertEqual(config._load_encrypted_secrets()["UPSTREAM_API_KEY"], self.data["api_key"])  # 磁盘上也应保留原密钥

    def test_protection(self):  # 检查哪些情况下不允许保存
        self.assertEqual(self.client.post(self.url, data={}).status_code, 403)  # 缺少表单令牌时应拒绝
        self.check.return_value = False  # 模拟当前密码不正确
        self.assertIn("当前密码不正确", self.client.post(self.url, data=self.data).text)  # 确认页面提示密码错误
        self.check.return_value = True  # 恢复正常的密码校验
        with patch.dict(os.environ, UPSTREAM_API_KEY="from-env"):  # 模拟密钥由环境变量提供
            self.assertIn("环境变量", self.client.post(self.url, data=self.data).text)  # 提示管理员当前密钥的来源
        self.assertFalse(self.path.exists())  # 这些请求都不应生成配置文件

    def test_provider_keys(self):  # 检查各家模型密钥能否独立保存
        url = "/admin/api-keys"  # 指定密钥管理页面
        self.assertNotIn('name="api_key"', self.client.get(self.url).text)  # 普通设置页不再直接填密钥
        self.assertIn(url, self.client.get(self.url).text)  # 设置页应有独立的管理入口
        expected = {}  # 记录每家服务商预期写入的值
        # 临时清空配置里的各家密钥
        with patch.multiple(config, **dict.fromkeys(config.PROVIDER_KEYS.values(), "")), \
                patch.dict(os.environ, dict.fromkeys(config.PROVIDER_KEYS.values(), "")):  # 同时排除环境变量的干扰
            for provider, name in config.PROVIDER_KEYS.items():  # 逐一测试服务商与配置项的对应关系
                page = self.client.get(url + "?provider=" + provider).text  # 打开指定服务商的编辑页
                self.assertIn('name="provider" value="' + provider + '"', page)  # 表单必须保留当前选择
                expected[name] = "test-api-key-" + provider  # 给每家分配不同的测试密钥
                page = self.client.post(url, data=dict(self.data, provider=provider,  # 向管理页提交当前服务商
                                        api_key=expected[name]), follow_redirects=True).text  # 写入对应密钥并查看保存后的页面
                self.assertIn("已加密保存", page)  # 应提示密钥已加密
                self.assertNotIn(expected[name], page)  # 页面不应泄露刚保存的值
                self.assertEqual(config.provider_key(provider), expected[name])  # 按服务商读取时应取到正确密钥
            self.assertEqual(self.client.post(url, data=dict(self.data, provider="SMTP_PASSWORD")).status_code, 400)  # 不能借服务商名称改写邮箱配置
            self.assertEqual(config._load_encrypted_secrets(), expected)  # 解密文件后逐项核对所有密钥

    def test_replace_and_delete_provider(self):  # 检查更换和删除某一家密钥的全过程
        url = "/admin/api-keys"  # 指定密钥管理页面
        data = dict(self.data, provider="deepseek")  # 本次操作只针对 DeepSeek
        config.save_local_settings({"SMTP_PASSWORD": "test-mail"})  # 预存邮箱凭据，检查是否会被误删
        page = self.client.post(url, data=data, follow_redirects=True).text  # 第一次保存并读取管理页
        for label in ("已配置", "修改 API Key", "删除 API Key", "卡密线路已启用"):  # 逐项检查状态、操作入口和卡密提示
            self.assertIn(label, page)  # 页面上应能找到这个选项
        replacement = "test-replacement-key"  # 准备一把不同的测试密钥
        page = self.client.post(url, data=dict(data, api_key=replacement), follow_redirects=True).text  # 用新密钥覆盖原值
        self.assertNotIn(replacement, page)  # 页面不应展示新密钥明文
        self.assertEqual(config.provider_key("deepseek"), replacement)  # 运行时应已经切换到新密钥
        page = self.client.get(url + "?provider=deepseek&operation=delete").text  # 打开删除确认页
        self.assertIn("确认删除", page)  # 确认页面要求再次确认
        self.assertNotIn(replacement, page)  # 确认页也不能泄露密钥
        deletion = dict(provider="deepseek", operation="delete", csrf_token="csrf", current_password="test")  # 带上密码和令牌准备删除
        self.assertEqual(self.client.post(url, data=deletion).status_code, 400)  # 缺少二次确认时应被拒绝
        deletion["confirm_delete"] = "deepseek"  # 补上要删除的服务商名称
        self.check.return_value = False  # 模拟密码验证失败
        self.assertIn("当前密码不正确", self.client.post(url, data=deletion).text)  # 此时仍不能删除
        self.check.return_value = True  # 恢复正确密码的场景
        with patch.object(Path, "replace", side_effect=OSError()):  # 模拟替换配置文件时出错
            self.assertIn("删除失败", self.client.post(url, data=deletion).text)  # 确认页面提示删除失败
        self.assertEqual(config.provider_key("deepseek"), replacement)  # 失败后当前进程仍能读到原值
        self.assertEqual(config._load_encrypted_secrets()["UPSTREAM_API_KEY"], replacement)  # 磁盘上的加密值也应保留
        page = self.client.post(url, data=deletion, follow_redirects=True).text  # 恢复文件操作后重新提交删除
        self.assertIn("已删除本地密钥", page)  # 应提示本地密钥已移除
        self.assertFalse(config.provider_key("deepseek"))  # 运行时不再能取到这把密钥
        self.assertNotIn("UPSTREAM_API_KEY", config._ENC)  # 内存里的加密配置也要清掉
        self.assertEqual(config._load_encrypted_secrets(), {"SMTP_PASSWORD": "test-mail"})  # 最终文件里应只剩邮箱凭据
