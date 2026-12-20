"""官网多页面：每个导航项独立一页。"""  # 官网导航里的每一项都有自己的网址

# 官网只读页面路由：各视图渲染对应模板，下载页读取本地发布信息。

from flask import Blueprint, current_app, render_template  # 使用 Flask 处理网页和接口请求
from releases import current_release, local_release  # 查询发布版本和安装包信息

import config  # 读取服务端配置

bp = Blueprint(  # 把官网相关页面放在同一个蓝图里
    "landing", __name__,  # 其他地方用这个名字找官网路由
    template_folder=str(config.ROOT_DIR / "web-landing" / "templates"),  # 页面模板放在官网自己的目录
    static_folder=str(config.ROOT_DIR / "web-landing" / "static"),  # 样式表和截图也从官网目录取
    static_url_path="/landing-static",  # 让官网资源和登录页资源分开
)  # 下面的页面共用这一套目录


@bp.get("/")  # 官网根地址指向首页
def home():  # 打开官网首页
    return render_template("home.html")  # 显示项目介绍


@bp.get("/features", strict_slashes=False)  # 功能页网址末尾带不带斜杠都能打开
def features():  # 查看产品功能
    return render_template("features.html")  # 加载功能介绍页


@bp.get("/pricing", strict_slashes=False)  # 两种结尾写法都进入价格页
def pricing():  # 查看套餐信息
    return render_template("pricing.html")  # 显示价格和使用方案


@bp.get("/screenshots", strict_slashes=False)  # 截图页也允许地址以斜杠结尾
def screenshots():  # 预览客户端界面
    return render_template("screenshots.html")  # 展示产品截图


@bp.get("/download", strict_slashes=False)  # 下载页兼容带斜杠的旧链接
def download_page():  # 打开安装包下载页
    dist = config.ROOT_DIR / "installer" / "dist"  # 查找打包后的正式文件
    release = (local_release() if current_app.config.get("LANDING_PREVIEW") else current_release()) or {}  # 预览时只看本地包，线上按发布记录选择
    return render_template("download.html", release=release,  # 把版本信息交给下载页
                           download_available=bool(release),  # 有可用版本才提供下载入口
                           size_mb=release.get("size_mb"),  # 有文件大小就一起显示
                           uninstaller_available=(dist / "YvxinAgent-Uninstall.exe").is_file(),  # 卸载器单独检查，缺失时不提供链接
                           checksums_available="size_mb" in release and (dist / "SHA256SUMS.txt").is_file())  # 本地包还得有校验清单才显示对应入口
