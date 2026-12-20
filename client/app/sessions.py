"""本地对话记录：用户数据目录/agent-talking/<id>.json"""  # 每段对话各存一个文件

# 本地对话使用独立 JSON 文件保存；列表只提取摘要，打开会话时再加载消息正文。

import json  # 把整段对话存成 JSON 文件
import time  # 给新建和修改对话的时间做标记
import uuid  # 生成不易重复的编号
from pathlib import Path  # 按对话编号找存档

from .paths import talk_dir  # 找到本机存放数据的位置


def _path(session_id: str) -> Path:  # 按对话编号定位记录
    return talk_dir() / f"{session_id}.json"  # 文件名和对话编号一一对应


def new_session(model: str) -> dict:  # 准备一段空白对话
    now = time.strftime("%Y-%m-%d %H:%M:%S")  # 用本机时间记下开始时刻
    return {  # 新对话包含下面这些内容
        "id": uuid.uuid4().hex,  # 随机编号，用来区分同名对话
        "title": "新对话",  # 用户发消息后再取正式标题
        "created_at": now,  # 首次创建时间
        "updated_at": now,  # 刚创建时还没有后续修改
        "model": model,  # 记住当时选的模型
        "messages": [],  # 等用户发第一句话
    }  # 这时还没有写入磁盘


# 先写同目录临时文件再替换，降低中途退出造成 JSON 损坏的风险。
def save(session: dict) -> None:  # 把整段对话存到本地
    session["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")  # 刷新侧栏排序用的时间
    path = _path(session["id"])  # 找出这段对话的文件名
    tmp = path.with_suffix(".tmp")  # 先在同一目录写临时文件
    tmp.write_text(json.dumps(session, ensure_ascii=False, indent=1), encoding="utf-8")  # 保留中文，方便直接打开阅读
    tmp.replace(path)  # 写完再替换，降低写到一半损坏原记录的风险


# 文件丢失或损坏返回 None，由界面决定如何提示或跳过。
def load(session_id: str) -> dict | None:  # 根据编号重新打开对话
    path = _path(session_id)  # 找到对应文件
    if not path.exists():  # 记录已被删除或还没存过
        return None  # 让界面按没找到处理
    try:  # 磁盘上的记录也可能损坏
        return json.loads(path.read_text(encoding="utf-8"))  # 把历史还原成字典
    except (OSError, json.JSONDecodeError):  # 文件读不到或格式有问题
        return None  # 这次无法载入对话


# 跳过损坏文件，按更新时间倒序返回侧栏摘要。
def list_sessions() -> list[dict]:  # 给侧栏准备对话列表
    items = []  # 先建空列表
    for file in talk_dir().glob("*.json"):  # 只找已经存好的 JSON 文件
        try:  # 一条坏记录不影响其他对话
            data = json.loads(file.read_text(encoding="utf-8"))  # 读取这条对话
            items.append({  # 侧栏只需要几个基本字段
                "id": data.get("id", file.stem),  # 没有编号就用文件名
                "title": data.get("title", "未命名对话"),  # 标题缺失时也能展示
                "updated_at": data.get("updated_at", ""),  # 留给下面按时间排序
            })  # 消息正文等点开后再取
        except (OSError, json.JSONDecodeError):  # 跳过打不开的文件
            continue  # 接着加载下一份记录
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
