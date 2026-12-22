"""本地对话记录：用户数据目录/agent-talking/<id>.json"""  # 每段对话各存一个文件

# 本地对话使用独立 JSON 文件保存；列表只提取摘要，打开会话时再加载消息正文。

import json  # 把整段对话存成 JSON 文件
import time  # 给新建和修改对话的时间做标记
import uuid  # 生成不易重复的编号
from pathlib import Path  # 按对话编号找存档

from .paths import talk_dir  # 找到本机存放数据的位置


def _path(session_id: str) -> Path:  # 按对话编号定位记录
    return talk_dir() / f"{session_id}.json"  # 文件名和对话编号一一对应


def workdir(session: dict) -> str:  # 取出这条会话真正使用的工作目录
    """没有目录信息的旧会话按普通对话打开，不继承全局文件权限。"""  # 兼容没有目录字段的早期会话
    path = session.get("working_dir")  # 读取保存时记下的路径
    if session.get("mode") == "work" and isinstance(path, str) and Path(path).is_absolute():  # 只有工作模式和有效路径同时存在才使用
        return path  # 把该会话绑定的目录交给调用方
    return ""  # 空路径表示普通对话


def new_session(model: str, directory: str = "") -> dict:  # 新建会话时一起记下模式和目录
    now = time.strftime("%Y-%m-%d %H:%M:%S")  # 用本机时间记下开始时刻
    return {  # 新对话包含下面这些内容
        "id": uuid.uuid4().hex,  # 随机编号，用来区分同名对话
        "title": "新对话",  # 用户发消息后再取正式标题
        "created_at": now,  # 首次创建时间
        "updated_at": now,  # 刚创建时还没有后续修改
        "model": model,  # 记住当时选的模型
        "mode": "work" if directory else "chat",  # 选了目录才进入工作模式
        "working_dir": directory,  # 目录由会话自己保存
        "pinned": False,  # 新会话先按更新时间排序
        "messages": [],  # 等用户发第一句话
    }  # 这时还没有写入磁盘


# 先写同目录临时文件再替换，降低中途退出造成 JSON 损坏的风险。
def save(session: dict, *, touch=True) -> None:  # 保存时可以指定是否刷新最近活动时间
    if touch:  # 只有确实产生新活动时才更新时间
        session["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")  # 记下本次保存的时间
    path = _path(session["id"])  # 找出这段对话的文件名
    tmp = path.with_suffix(".tmp")  # 先在同一目录写临时文件
    tmp.write_text(json.dumps(session, ensure_ascii=False, indent=1), encoding="utf-8")  # 保留中文，方便直接打开阅读
    tmp.replace(path)  # 写完再替换，降低写到一半损坏原记录的风险


def _read_session(path: Path) -> dict | None:  # 读文件和检查内容统一放在这里
    """索引和打开时使用相同校验。损坏的记录保留在磁盘上，不用空会话覆盖。"""  # 坏文件留在原处，避免误删用户记录
    try:  # 尝试读取一条会话
        data = json.loads(path.read_text(encoding="utf-8-sig"))  # 从磁盘还原保存的消息
    except (OSError, ValueError, RecursionError):  # 文件读不到或格式损坏都跳过
        return None  # 用空结果告诉调用方这条记录不可用
    if not isinstance(data, dict) or not isinstance(data.get("messages"), list):  # 会话需要有能逐条读取的消息列表
        return None  # 缺少必要结构就跳过这条会话
    for msg in data["messages"]:  # 逐条确认消息能正常显示
        if not isinstance(msg, dict):  # 校验单条消息的结构和角色
            return None  # 不把损坏的消息带进聊天区
        if msg.get("content") is not None and not isinstance(msg["content"], str):  # 非空正文必须是文字
            return None  # 遇到错误的正文类型就放弃本条记录
        if msg.get("role") != "user":  # 只有用户消息需要检查附件
            continue  # 其他角色无需做附件检查
        if not isinstance(msg.get("content"), str) or not isinstance(msg.get("attachments", []), list):  # 有附件时必须能按列表读取
            return None  # 错误格式不能直接交给预览组件
        for item in msg.get("attachments", []):  # 逐个检查附件里保留的字段
            if (not isinstance(item, dict) or item.get("kind") not in ("file", "image", "folder")  # 核对附件类型和基本结构
                    or not isinstance(item.get("name"), str)  # 检查预览所需的文字字段
                    or (item["kind"] == "image" and not isinstance(item.get("url"), str))):  # 图片还要有能读取的预览信息
                return None  # 发现错误只跳过当前会话
    data["id"] = path.stem  # 用文件名作为会话编号
    if not isinstance(data.get("title"), str):  # 检查标题能否直接显示
        data["title"] = "未命名对话"  # 坏标题用默认名称替代
    if not isinstance(data.get("updated_at"), str):  # 检查时间能否参与排序
        data["updated_at"] = ""  # 缺少时间就用空串，避免列表排序报错
    if not isinstance(data.get("model"), str):  # 判断保存的模型名是否有效
        data.pop("model", None)  # 清掉错误值，让界面用默认模型
    return data  # 把整理好的会话交给列表或聊天区


def load(session_id: str) -> dict | None:  # 按编号打开一条会话
    return _read_session(_path(session_id))  # 用同一套规则检查单独打开的记录


# 跳过损坏文件，按更新时间倒序返回侧栏摘要。
def list_sessions() -> list[dict]:  # 给侧栏准备对话列表
    items = []  # 先建空列表
    for file in talk_dir().glob("*.json"):  # 只找已经存好的 JSON 文件
        data = _read_session(file)  # 建立索引前先检查当前文件
        if data is None:  # 这条记录损坏时不影响其余会话
            continue  # 接着处理下一个会话文件
        items.append({  # 列表只保留展示和排序要用的信息
            "id": file.stem,  # 用文件名找到对应的会话
            "title": data["title"],  # 显示校验过的标题
            "empty": not data["messages"] and not data.get("renamed"),  # 列表要能分辨还没发过消息的会话
            "updated_at": data["updated_at"],  # 最近有活动的会话排在前面
            "working_dir": workdir(data),  # 按各自的项目目录分组
            "pinned": bool(data.get("pinned")),  # 把旧记录缺少的置顶标记当作未置顶
        })  # 这条记录的索引信息已齐全
    items.sort(key=lambda s: s["updated_at"], reverse=True)  # 最近聊过的排在最上面
    return items  # 交给侧栏显示


def delete(session_id: str) -> None:  # 删除指定对话
    try:  # 文件可能已被手动删除
        _path(session_id).unlink()  # 只删除这个编号对应的文件
    except OSError:  # 文件操作失败时忽略
        pass  # 删除失败也不打断界面操作


def title_from(text: str) -> str:  # 从第一句话取个短标题
    text = " ".join(text.strip().split())  # 把换行和连续空白合并成一个空格
    return (text[:24] + "…") if len(text) > 24 else (text or "新对话")  # 超过 24 个字符就省略，空白消息用默认标题
