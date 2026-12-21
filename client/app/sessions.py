"""本地对话记录：用户数据目录/agent-talking/<id>.json"""  # 每段对话各存一个文件

# 本地对话使用独立 JSON 文件保存；列表只提取摘要，打开会话时再加载消息正文。

import json  # 把整段对话存成 JSON 文件
import time  # 给新建和修改对话的时间做标记
import uuid  # 生成不易重复的编号
from pathlib import Path  # 按对话编号找存档

from .paths import talk_dir  # 找到本机存放数据的位置


def _path(session_id: str) -> Path:  # 按对话编号定位记录
    return talk_dir() / f"{session_id}.json"  # 文件名和对话编号一一对应


def workdir(session: dict) -> str:
    """没有目录信息的旧会话按普通对话打开，不继承全局文件权限。"""
    path = session.get("working_dir")
    if session.get("mode") == "work" and isinstance(path, str) and Path(path).is_absolute():
        return path
    return ""


def new_session(model: str, directory: str = "") -> dict:
    now = time.strftime("%Y-%m-%d %H:%M:%S")  # 用本机时间记下开始时刻
    return {  # 新对话包含下面这些内容
        "id": uuid.uuid4().hex,  # 随机编号，用来区分同名对话
        "title": "新对话",  # 用户发消息后再取正式标题
        "created_at": now,  # 首次创建时间
        "updated_at": now,  # 刚创建时还没有后续修改
        "model": model,  # 记住当时选的模型
        "mode": "work" if directory else "chat",
        "working_dir": directory,
        "pinned": False,
        "messages": [],  # 等用户发第一句话
    }  # 这时还没有写入磁盘


# 先写同目录临时文件再替换，降低中途退出造成 JSON 损坏的风险。
def save(session: dict, *, touch=True) -> None:
    if touch:
        session["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    path = _path(session["id"])  # 找出这段对话的文件名
    tmp = path.with_suffix(".tmp")  # 先在同一目录写临时文件
    tmp.write_text(json.dumps(session, ensure_ascii=False, indent=1), encoding="utf-8")  # 保留中文，方便直接打开阅读
    tmp.replace(path)  # 写完再替换，降低写到一半损坏原记录的风险


def _read_session(path: Path) -> dict | None:
    """索引和打开时使用相同校验。损坏的记录保留在磁盘上，不用空会话覆盖。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("messages"), list):
        return None
    for msg in data["messages"]:
        if not isinstance(msg, dict):
            return None
        if msg.get("content") is not None and not isinstance(msg["content"], str):
            return None
        if msg.get("role") != "user":
            continue
        if not isinstance(msg.get("content"), str) or not isinstance(msg.get("attachments", []), list):
            return None
        for item in msg.get("attachments", []):
            if (not isinstance(item, dict) or item.get("kind") not in ("file", "image", "folder")
                    or not isinstance(item.get("name"), str)
                    or (item["kind"] == "image" and not isinstance(item.get("url"), str))):
                return None
    data["id"] = path.stem
    if not isinstance(data.get("title"), str):
        data["title"] = "未命名对话"
    if not isinstance(data.get("updated_at"), str):
        data["updated_at"] = ""
    if not isinstance(data.get("model"), str):
        data.pop("model", None)
    return data


def load(session_id: str) -> dict | None:
    return _read_session(_path(session_id))


# 跳过损坏文件，按更新时间倒序返回侧栏摘要。
def list_sessions() -> list[dict]:  # 给侧栏准备对话列表
    items = []  # 先建空列表
    for file in talk_dir().glob("*.json"):  # 只找已经存好的 JSON 文件
        data = _read_session(file)
        if data is None:
            continue
        items.append({
            "id": file.stem,
            "title": data["title"],
            "empty": not data["messages"] and not data.get("renamed"),
            "updated_at": data["updated_at"],
            "working_dir": workdir(data),
            "pinned": bool(data.get("pinned")),
        })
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
