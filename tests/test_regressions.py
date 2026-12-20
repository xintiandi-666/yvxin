"""跨模块回归：验证流式协议、文件权限边界、刷新令牌以及安装回滚；使用隔离目录和模拟依赖。"""  # 把几个跨模块的边界情况放在一起回归

import json  # 读写 JSON 数据
import os  # 访问系统环境和路径
import sys  # 访问 Python 的运行参数和模块路径
import tempfile  # 把测试文件放在临时目录
import unittest  # 使用标准库的测试用例和断言
from pathlib import Path  # 用路径对象定位文件
from unittest.mock import patch  # 临时替换被测代码的依赖

ROOT = Path(__file__).resolve().parents[1]  # 取测试目录的上一级作为项目根目录
sys.path[:0] = [str(ROOT / 'client'), str(ROOT / 'installer')]  # 同时加载客户端和安装器代码
from app.agent import Agent  # 用真正的对话循环调度工具
from app.providers import parse_sse, ProviderError  # 解析流式回复并识别上游错误
from app.tools import ToolRunner, ToolError  # 执行本地工具并检查异常
from app.api import ServerAPI, ApiError  # 用客户端请求接口并捕捉业务错误
import common  # 使用安装和卸载共用的操作

class RegressionTests(unittest.TestCase):  # 集中检查过去容易出错的操作
    def test_stream_errors(self):  # 验证异常的流式响应不会被当成成功
        for data in ([b'data: {"error":{"message":"quota"}}'],  # 模拟上游报告额度不足
                     [b'data: {"choices":[{"delta":{"content":"partial"}}]}'],  # 只发出部分文本就断流
                     [b'data: invalid'],  # 提供无法解析的数据
                     [b'data: {"choices":[{"finish_reason":"length"}]}']):  # 模拟输出达到长度限制
            with self.assertRaises(ProviderError):  # 这些情况都应抛出服务商异常
                list(parse_sse(data))  # 完整读取事件流以触发解析

    def test_stream_tool_fragments(self):  # 检查跨多个片段的工具参数能否拼回去
        chunks = [ {'choices':[{'delta':{'tool_calls':[{'index':0,'id':'abc','function':{'name':'read_file','arguments':'{"path":'}}]}}]},  # 首个片段只给出文件路径的键名
                   {'choices':[{'delta':{'tool_calls':[{'index':0,'function':{'arguments':'"a"}'}}]},'finish_reason':'tool_calls'}]} ]  # 下一个片段补上值和结束标记
        events = list(parse_sse([('data: '+json.dumps(c)).encode() for c in chunks]))  # 按实际的流式消息格式交给解析器
        self.assertEqual(events[0]['calls'][0]['function']['arguments'], '{"path":"a"}')  # 结果应是一份完整、可解析的参数

    def test_agent_invalid_args_and_missing_id(self):  # 检查错误工具参数和缺少调用编号的情况
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:  # 在项目下建一个用完就清理的临时目录
            agent = Agent(tmp,'deepseek-v4-pro','api_key')  # 在临时目录创建助手
            calls = [{'function':{'name':'write_file','arguments':'[]'}},  # 第一条调用把参数错写成数组
                     {'function':{'name':'write_file','arguments':'null'}}]  # 第二条调用把参数写成空值
            with patch.object(agent,'_stream',side_effect=[iter([{'type':'tool_calls','calls':calls}]),iter([{'type':'text','text':'done'}])]):  # 模拟模型先发出两条调用，再回复结束
                messages=[]  # 收集本轮对话历史
                events=list(agent.run(messages,'test'))  # 运行助手并取出所有事件
            self.assertEqual(len({c['id'] for c in calls}),2)  # 两个缺失的编号都应补齐且彼此不同
            self.assertEqual([m['tool_call_id'] for m in messages if m['role']=='tool'],[c['id'] for c in calls])  # 工具结果要与各自的请求编号对应
            self.assertEqual(len([e for e in events if e['type']=='tool_result' and not e['ok']]),2)  # 两次参数错误都应报告执行失败

    def test_stop_completes_tool_protocol_without_writing(self):  # 检查中止后能否补齐工具回复且不写文件
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:  # 在项目下建一个用完就清理的临时目录
            state={'stop':False}  # 刚开始仍允许运行
            agent=Agent(tmp,'deepseek-v4-pro','api_key',should_stop=lambda:state['stop'])  # 让助手随时读取这个停止开关
            calls=[{'id':'a','function':{'name':'write_file','arguments':'{"path":"x","content":"bad"}'}}]  # 准备一条即将执行的文件写入请求
            with patch.object(agent,'_stream',return_value=iter([{'type':'tool_calls','calls':calls}])):  # 让模型只发出这条工具调用
                messages=[]  # 记录实际对话历史
                gen=agent.run(messages,'test')  # 先拿到逐步推进对话的生成器
                self.assertEqual(next(gen)['type'],'tool_call')  # 等助手准备调用工具时暂停
                state['stop']=True  # 在真正写入之前发出停止指令
                list(gen)  # 让助手完成取消后的收尾
            self.assertFalse((Path(tmp)/'x').exists())  # 不应生成原本要写入的文件
            self.assertEqual(messages[-1]['role'],'tool')  # 取消后仍需补上工具结果消息

    def test_large_file_range_and_empty_replace(self):  # 检查大文件按行读取和非法替换请求
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:  # 在项目下建一个用完就清理的临时目录
            path=Path(tmp)/'large.txt'  # 为大文件准备临时路径
            path.write_text('hello\n'*40000,encoding='utf-8')  # 写入四万行相同的文本
            runner=ToolRunner(Path(tmp))  # 限制工具只能访问临时目录
            self.assertIn('40000| hello',runner.run('read_file',{'path':'large.txt','start_line':40000,'end_line':40000}))  # 精确读取最后一行并核对行号
            with self.assertRaises(ToolError):  # 不允许把空串作为查找目标
                runner.run('replace_in_file',{'path':'large.txt','old_text':'','new_text':'oops'})  # 尝试用空文本匹配并替换
            with self.assertRaises(ToolError):  # 读取工作区外的文件也应报错
                runner.run('read_file',{'path':'../outside'})  # 尝试退到上级目录读取

    def test_auth_refresh_only_once(self):  # 检查令牌失效后只重试刷新一次
        api=ServerAPI('http://localhost')  # 创建指向本机的测试客户端
        with patch.object(api,'_raw',return_value=(401,{'code':'token_invalid'})), patch.object(api,'refresh',return_value=True) as refresh:  # 模拟每次请求都未授权，但刷新动作成功
            with self.assertRaises(ApiError):  # 重试仍失败时应把错误交给调用方
                api.request('GET','/test')  # 发起一次需要登录的请求
            self.assertEqual(refresh.call_count,1)  # 不能进入反复刷新令牌的循环

    def test_install_preserves_user_files(self):  # 检查升级时是否保留用户文件
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:  # 在项目下建一个用完就清理的临时目录
            root=Path(tmp); payload=root/'payload'; target=root/'app'  # 区分安装包目录和已有程序目录
            payload.mkdir(); target.mkdir()  # 建好这两个目录
            for name in common.PROGRAM_FILES:  # 遍历安装器管理的程序文件
                (payload/name).write_text('new'); (target/name).write_text('old')  # 把新版和旧版标记成不同内容
            (target/'notes.txt').write_text('keep')  # 在原安装目录另存一份用户笔记
            common.install_payload(payload,target)  # 执行正常的程序文件替换
            self.assertEqual((target/'notes.txt').read_text(),'keep')  # 用户自己的笔记内容不能变
            self.assertTrue(all((target/n).read_text()=='new' for n in common.PROGRAM_FILES))  # 清单里的程序文件则应全部更新

    def test_install_rollback(self):  # 检查安装中途失败能否恢复原版
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:  # 在项目下建一个用完就清理的临时目录
            root=Path(tmp); payload=root/'payload'; target=root/'app'  # 为新文件和旧文件分别准备目录
            payload.mkdir(); target.mkdir()  # 创建安装源和目标位置
            for name in common.PROGRAM_FILES:  # 逐一准备程序文件
                (payload/name).write_text('new'); (target/name).write_text('old')  # 用不同内容标记新旧版本
            original=Path.replace  # 保留系统原来的文件替换方法
            def fail(path,dest):  # 模拟只有一个文件无法替换
                if path.name=='Uninstall.exe' and path.parent.name.startswith('.yvxin-stage-'):  # 轮到从暂存目录移出卸载器时
                    raise PermissionError('locked')  # 模拟卸载器被占用
                return original(path,dest)  # 其余文件照常处理
            with patch.object(Path,'replace',fail):  # 临时启用这个故障
                with self.assertRaises(PermissionError):  # 安装器应向调用方报告权限异常
                    common.install_payload(payload,target)  # 尝试安装新版程序
            self.assertTrue(all((target/n).read_text()=='old' for n in common.PROGRAM_FILES))  # 回滚后每个程序文件都应恢复旧内容

    def test_cleanup_script_preserves_data_and_retries(self):  # 检查卸载清理脚本会重试并保留用户数据
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:  # 在项目下建一个用完就清理的临时目录
            root=Path(tmp)/'app'; root.mkdir()  # 创建模拟安装目录
            for n in common.PROGRAM_FILES: (root/n).touch()  # 放入需要清理的程序文件
            with patch('tempfile.gettempdir',return_value=tmp), patch.object(common.subprocess,'Popen') as proc:  # 把脚本写到临时目录，同时阻止真正启动清理
                common.schedule_self_delete(root,False)  # 生成保留用户数据的自删除任务
                script=next(Path(tmp).glob('*.ps1')).read_text(encoding='utf-8-sig')  # 读取生成的 PowerShell 脚本
                self.assertIn('Wait-Process',script)  # 清理前应等待相关进程退出
                self.assertIn('$attempt -lt 60',script)  # 确认脚本包含重试次数限制
                self.assertNotIn('agent-talking',script)  # 脚本里不能包含用户会话数据目录
                self.assertEqual(proc.call_args.kwargs['cwd'],tmp)  # 清理进程应从安装目录以外启动
                self.assertNotIn('cmd',proc.call_args.args[0])  # 启动命令不应借助 cmd

    def test_preflight_routes_and_expired_license(self):  # 检查预检会怎样选择卡密或个人密钥
        import inspect  # 使用函数解包工具
        sys.path.insert(0,str(ROOT/'server-api'))  # 加载服务端目录里的模块
        from flask import Flask, g  # 搭建应用并读写当前请求的数据
        from routes import api as routes  # 引入实际的模型接口
        app=Flask(__name__)  # 为路由准备请求环境
        view=inspect.unwrap(routes.model_preflight)  # 跳过装饰器，单独检查线路选择
        cases=[('gpt-5.1','active','configured',True,'api_key'),  # 服务端未配置对应模型时使用个人密钥
               ('deepseek-v4-pro','active','',True,'api_key'),  # 服务端缺少 DeepSeek 密钥时也用个人密钥
               ('deepseek-v4-pro','active','configured',False,'card')]  # 服务端和授权齐备时选择卡密
        for model,status,key,has_key,expected in cases:  # 按不同模型与密钥组合逐项验证
            with app.test_request_context(json={'model':model,'has_api_key':has_key}), patch.object(routes.db,'license_payload',return_value={'status':status}), patch.multiple(routes.config,UPSTREAM_API_KEY=key,OPENAI_API_KEY=''), patch.object(routes,'api_ok',side_effect=lambda data:data):  # 模拟当前请求、账号授权和服务端密钥
                g.account={'id':1}  # 指定发起请求的账号
                self.assertEqual(view()['route'],expected)  # 核对预检选出的线路
        with app.test_request_context(json={'model':'gpt-5.1','has_api_key':True}), patch.object(routes.db,'license_payload',return_value={'status':'expired'}):  # 再模拟卡密过期但用户自备密钥
            g.account={'id':1}  # 沿用同一个测试账号
            with patch.object(routes,'api_ok',side_effect=lambda data:data):  # 直接取出预检返回的数据
                self.assertEqual(view()['route'],'api_key')  # 授权过期时应选择个人密钥

    def test_default_program_files_and_reject_root(self):  # 检查默认安装位置和禁止选择的目录
        self.assertEqual(common.default_install_dir().name,'YvxinAgent')  # 默认应使用应用专属子目录
        self.assertIn('Program Files',str(common.default_install_dir()))  # 该目录应位于系统程序目录下
        with self.assertRaises(ValueError): common.validate_install_dir(Path('C:/'))  # 不允许直接安装到磁盘根目录
        with self.assertRaises(ValueError): common.validate_install_dir(common.default_install_dir().parent)  # 也不允许占用整个系统程序目录

if __name__=='__main__': unittest.main()  # 直接运行时执行本文件的回归测试
