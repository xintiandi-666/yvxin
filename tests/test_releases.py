"""使用临时发行目录检查官网、签名版本接口和登录限制。"""  # 模拟新旧版本并存时的升级限制

import sys  # 访问 Python 的运行参数和模块路径
import tempfile  # 把测试文件放在临时目录
import unittest  # 使用标准库的测试用例和断言
from pathlib import Path  # 用路径对象定位文件
from unittest.mock import patch  # 临时替换被测代码的依赖

from flask import Flask  # 创建测试用的 Flask 应用

ROOT = Path(__file__).resolve().parents[1]  # 取测试目录的上一级作为项目根目录
sys.path[:0] = [str(ROOT / 'client'), str(ROOT / 'server-api')]  # 同时加载客户端验签和服务端版本逻辑
from app.api import _verify_envelope  # 用客户端的验签函数检查响应
from routes import api, landing  # 加载客户端接口和官网路由
import releases  # 读取和同步版本记录


class ReleaseTests(unittest.TestCase):  # 对照官网、接口与登录时的版本要求
    def setUp(self):  # 每个用例开始前重新准备环境
        app = Flask(__name__)  # 创建独立的测试应用
        app.register_blueprint(api.bp)  # 接入客户端接口
        app.register_blueprint(landing.bp)  # 接入官网路由
        self.client = app.test_client()  # 在进程内模拟浏览器发请求
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))  # 为发布测试创建独立目录
        self.enterContext(patch.object(releases.config, 'ROOT_DIR', folder))  # 让版本模块只读取这个临时根目录
        self.active = self.enterContext(patch.object(releases.db, 'get_active_version'))  # 模拟数据库中当前生效的版本
        self.active.return_value = {  # 准备一条已发布的旧版记录
            'version': '0.3.9', 'min_version': '0.1.0',  # 保留一个更低的旧版最低要求
            'download_url': '/download/YvxinAgent-Setup.exe', 'notes': '', 'sha256': '',  # 旧记录指向本机下载地址
        }  # 这组字段代替实际的数据库查询结果
        self.dist = folder / 'installer' / 'dist'  # 确定本地构建产物所在路径
        self.dist.mkdir(parents=True)  # 创建发行目录及上级目录
        (self.dist / 'release.json').write_text('{"version":"0.3.10"}', encoding='utf-8')  # 写入一个更新的本地发行清单
        (self.dist / 'YvxinAgent-Setup.exe').write_bytes(b'test')  # 用小文件模拟已构建的安装包

    def version(self, current):  # 以指定客户端版本发起更新检查
        response = self.client.get('/api/v1/version', query_string={'current': current})  # 把当前版本放进请求参数
        return _verify_envelope(response.get_json())['data']  # 核验签名后取出实际数据

    def test_local_release_overrides_older_database_record(self):  # 检查更高的本地版本能否覆盖旧数据库记录
        data = self.version('0.3.9')  # 以旧客户端身份请求版本
        self.assertTrue(data['force'])  # 旧客户端应被要求更新
        self.assertEqual(data['min_version'], '0.3.10')  # 最低允许版本应跟随新版
        self.assertEqual(data['download_url'], 'http://localhost/download/YvxinAgent-Setup.exe')  # 本地安装器应返回完整下载地址
        self.assertFalse(self.version('0.3.10')['force'])  # 当前版本无需升级
        self.assertFalse(self.version('0.3.10.0')['force'])  # 多一个结尾的零也视为同版
        self.assertFalse(self.version('0.4.0')['force'])  # 更高版本不应被要求降级
        self.assertIn('v0.3.10', self.client.get('/download').text)  # 下载页也应显示同一个版本号

    def test_newer_published_release_wins_even_with_legacy_minimum(self):  # 检查后台发布更新版本时能否优先采用
        url = 'https://example.org/setup.exe'  # 给手动发布准备一个外部下载链接
        self.active.return_value.update(version='0.4.0', download_url=url)  # 只提高版本号，保留原有最低版本
        data = self.version('0.3.10')  # 用本地构建的版本检查更新
        self.assertTrue(data['force'])  # 应要求升级到后台发布的新版
        self.assertEqual(data['download_url'], url)  # 接口应采用新版的外部地址
        self.assertIn(url, self.client.get('/download').text)  # 官网也要给出同一个下载链接

    def test_missing_setup_blocks_version_check(self):  # 检查缺少安装包时是否暂停版本服务
        (self.dist / 'YvxinAgent-Setup.exe').unlink()  # 移除临时目录里的模拟安装包
        self.assertEqual(self.client.get('/api/v1/version').status_code, 503)  # 版本接口应返回服务暂不可用

    def test_outdated_clients_cannot_redeem_tickets(self):  # 检查旧客户端能否兑换登录票据
        for headers in ({}, {'X-Client-Version': '0.3.9'}):  # 分别模拟没传版本和版本太旧
            result = self.client.post('/api/v1/auth/ticket', json={}, headers=headers)  # 提交空请求，观察哪项检查先执行
            self.assertEqual(result.status_code, 426)  # 应在处理票据前提示需要升级
        result = self.client.post('/api/v1/auth/ticket', json={}, headers={'X-Client-Version': '0.3.10'})  # 换成当前版本再提交同样的空请求
        self.assertEqual(result.status_code, 400)  # 通过版本检查后才报请求参数错误
