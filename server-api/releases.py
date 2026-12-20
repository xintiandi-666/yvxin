"""官网和桌面端共用的发行信息。"""  # 官网和更新检查从同一处选版本

import json  # 读取各版本的打包清单
from datetime import datetime  # 处理日期和时间
import re  # 用正则表达式检查文本格式
from urllib.parse import urlsplit  # 拆分网址，检查协议和主机名

from flask import request  # 使用 Flask 处理网页和接口请求

import config  # 读取服务端配置
import db  # 通过数据库模块查询和保存记录

SETUP_PATH = "/download/YvxinAgent-Setup.exe"  # 本站安装包的固定下载路径


def version_number(value):  # 把版本号转成可以按大小比较的数字
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,9}){1,3}", value):  # 只接受两到四段数字，每段最多九位
        return None  # 格式不对就不能比较
    parts = tuple(map(int, value.split(".")))  # 按点拆开，避免把 10 排到 2 前面
    return parts + (0,) * (4 - len(parts))  # 末尾补零，让不同长度的版本号也能比较


def valid_download(url):  # 检查下载地址能不能用
    try:  # 格式异常的网址可能解析失败
        parts = urlsplit(url)  # 把协议、主机和路径分开看
        return (parts.scheme in ("http", "https") and bool(parts.hostname)  # 外部链接必须有 HTTP 或 HTTPS 协议和主机名
                or url.startswith("/download/")) and "\\" not in url  # 也接受本站下载路径，两种写法都不允许反斜杠
    except ValueError:  # 网址本身格式有误
        return False  # 不作为可用下载链接


def uses_local_setup(url):  # 看链接指向的是不是本站安装包
    parts = urlsplit(url)  # 拆出服务器和文件路径
    return parts.path == SETUP_PATH and (not parts.netloc or parts.netloc == request.host)  # 路径要一致，完整网址还要匹配当前站点


def local_release():  # 从本机当前安装包读取发行信息
    dist = config.ROOT_DIR / "installer" / "dist"  # 定位正式发布目录
    try:  # 构建没完成时这里可能缺文件
        metadata = json.loads((dist / "release.json").read_text(encoding="utf-8"))  # 从清单取版本号和校验值
        size = (dist / "YvxinAgent-Setup.exe").stat().st_size  # 从实际文件获取大小
    except (OSError, ValueError):  # 文件不存在或清单格式损坏
        return None  # 本机暂时没有可用版本
    if not size or not isinstance(metadata, dict) or not version_number(metadata.get("version")):  # 空安装包或缺少有效版本号都不能发布
        return None  # 忽略这份不完整的构建
    return {"version": metadata["version"], "download_url": SETUP_PATH,  # 使用清单版本和本站下载入口
            "sha256": metadata.get("sha256", ""),  # 校验值缺失时暂时留空
            "size_mb": round(size / 1024 / 1024, 1)}  # 换算成 MB 并保留一位小数


def sync_build_history():  # 把以前构建过的版本补进数据库
    """仅从当前安装包和独立构建清单补录。历史清单本身不能触发强制更新。"""  # 历史记录和当前发布版本要分开判断
    installer = config.ROOT_DIR / "installer"  # 找到打包工具的目录
    builds = {}  # 用版本号归拢清单
    for path in (installer / "releases").glob("*.json"):  # 逐个读取留存的版本文件
        try:  # 某份清单损坏不影响其他版本
            data = json.loads(path.read_text(encoding="utf-8"))  # 将清单内容还原成字典
            if (isinstance(data, dict) and version_number(path.stem)  # 文件名本身也得是有效的版本号
                    and path.stem == data.get("version")  # 核对文件名和内容里的版本是否一致
                    and re.fullmatch(r"[a-fA-F0-9]{64}", str(data.get("sha256", "")))):  # 只接受完整的十六进制 SHA-256 值
                builds[path.stem] = (data["sha256"], datetime.fromtimestamp(path.stat().st_mtime))  # 记下校验值，用文件修改时间作为构建时间
        except (OSError, ValueError):  # 打不开或解析失败就跳过
            continue  # 一份清单损坏，继续看下一份
    local = local_release()  # 再看当前下载目录里的安装包
    if local and re.fullmatch(r"[a-fA-F0-9]{64}", str(local["sha256"])):  # 现有安装包也要带合格的校验值
        try:  # 读取本次发布清单的时间
            stamp = (installer / "dist" / "release.json").stat().st_mtime  # 以最新清单的更新时间为准
        except OSError:  # 清单可能正好被替换或移除
            return  # 这次先不改数据库
        builds[local["version"]] = (local["sha256"], datetime.fromtimestamp(stamp))  # 同版本优先采用当前安装包的信息
    if not builds:  # 没有可补录的版本
        return  # 省去一次数据库操作

    with db.cursor(commit=True) as cur:  # 在同一个事务里核对和更新版本
        cur.execute("SELECT version, is_active, sha256, download_url FROM app_versions "  # 读出现有版本的发布状态、校验值和地址
                    "ORDER BY id DESC FOR UPDATE")  # 锁住记录，避免同时修改
        rows = {row["version"]: row for row in cur.fetchall()}  # 按版本号整理，方便查重
        active = next((v for v, row in rows.items() if row["is_active"]), None)  # 找出目前正在发布的版本
        for version, (digest, created) in builds.items():  # 逐一比对本机记录
            if version not in rows:  # 只补数据库里缺少的版本
                cur.execute("INSERT INTO app_versions "  # 新增一条版本记录
                            "(version,min_version,download_url,sha256,is_active,created_at) "  # 明确每一列要保存的内容
                            "VALUES (%s,%s,%s,%s,0,%s)",  # 历史版本先记为未发布
                            (version, version, SETUP_PATH, digest, created))  # 填入版本、下载地址、校验值和时间
        if not local or local["version"] not in builds:  # 当前包没有对应的构建记录
            return  # 补录到此为止，不切换发布版本
        version = local["version"]  # 准备检查本机正在提供的版本
        if active and (version_number(active) or ()) > version_number(version):  # 数据库里已有更新的发行版
            return  # 避免旧包把发布版本降回去
        # 同版本手动发布的说明要保留。已有外部链接仍可在本地文件离线时兜底。
        if active != version:  # 只有发布目标变化时才切换
            cur.execute("UPDATE app_versions SET is_active=0 WHERE is_active=1")  # 取消之前的发布标记
            cur.execute("UPDATE app_versions SET is_active=1 WHERE version=%s", (version,))  # 将当前安装包标为可用
        old = rows.get(version)  # 查看数据库里的旧校验值
        if old and old["download_url"] == SETUP_PATH and old["sha256"] != local["sha256"]:  # 同一版本的本地安装包可能重新打过
            cur.execute("UPDATE app_versions SET sha256=%s, min_version=%s WHERE version=%s",  # 同步校验值和最低版本要求
                        (local["sha256"], version, version))  # 只更新对应版本的这一行


def current_release():  # 选出官网和客户端应该看到的版本
    local = local_release()  # 先看本机实际能下载什么
    row = db.get_active_version()  # 再查后台选中的发布记录
    if not row or not version_number(row["version"]) or not valid_download(row["download_url"]):  # 后台记录缺失、版本号或下载链接不合格
        return local  # 改用本机安装包
    if local:  # 本机也有可用文件
        # 同版本优先官网安装包，保留后台发布说明。
        if version_number(local["version"]) >= version_number(row["version"]):  # 本地版本相同或更高就优先用本地包
            if local["version"] == row["version"]:  # 两个版本号完全一致
                local["notes"] = row["notes"]  # 沿用后台填写的更新说明
                if not local["sha256"] and uses_local_setup(row["download_url"]):  # 同一个本地包缺少校验值时
                    local["sha256"] = row["sha256"]  # 用后台记录补齐
            return local  # 返回核对后的本机版本
    # 安装包重建期间或版本号填写超前时，避免把旧包作为新版反复下载。
    if uses_local_setup(row["download_url"]):  # 后台指向的也是本站安装包
        return local  # 按磁盘上实际存在的版本提供下载
    return row  # 其他情况使用后台配置的版本和链接
