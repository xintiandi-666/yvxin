"""Standalone local preview of the landing pages, without connecting to MySQL."""  # 预览官网和下载链接，无需启动数据库

# 官网本地预览入口，不连接数据库；用于核对静态模板与下载链接。
import sys  # 访问 Python 的运行参数和模块路径
from pathlib import Path  # 用路径对象定位文件
from flask import Flask, send_from_directory  # 搭建预览服务并提供静态文件
ROOT = Path(__file__).resolve().parents[1]  # 取测试目录的上一级作为项目根目录
sys.path.insert(0, str(ROOT / 'server-api'))  # 让预览脚本能加载服务端的路由
from routes.landing import bp  # 复用官网的页面路由
app = Flask(__name__)  # 创建独立的测试应用
app.config["TEMPLATES_AUTO_RELOAD"] = True  # 模板一改，刷新页面就能看到效果
app.config["LANDING_PREVIEW"] = True  # 告诉官网路由当前使用预览模式
app.register_blueprint(bp)  # 接入现有的官网页面
@app.get('/favicon.ico')  # 处理浏览器自动请求的网站图标
def icon():  # 读取项目自带图标
    return send_from_directory(str(ROOT), 'app_icon.ico')  # 从项目根目录返回图标文件
@app.get('/download/<path:name>')  # 让预览页的下载按钮有可用地址
def download(name):  # 按链接中的文件名查找构建产物
    return send_from_directory(str(ROOT / 'installer' / 'dist'), name, as_attachment=True)  # 从打包输出目录返回下载附件
if __name__ == '__main__':  # 仅在直接运行脚本时执行
    app.run(host='127.0.0.1', port=47822, debug=False)  # 只对本机开放预览端口
