"""多模型接入（OpenAI 兼容协议）。

API Key 线路：客户端直连厂商，Key 由用户自行填写并 DPAPI 加密保存在本机。
卡密线路：走服务端代理，由服务端持有上游 Key。
"""  # 两条线路共用同一套回答解析逻辑

# 将不同模型厂商的输出转换为统一的文本与工具调用事件，供 Agent 消费。

import json  # 读取模型清单和逐段发来的回答
import sys  # 读取打包程序解压后的资源目录
from pathlib import Path  # 定位模型清单文件

import requests  # 发送 HTTP 请求

# 源码与安装包读取同一份公开目录。登录后可接受已验签的模型更新。
catalog_dir = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2] / "server-api"  # 发布版从程序包里找清单，开发时和服务端共用
_catalog = json.loads((catalog_dir / "models.json").read_text(encoding="utf8"))  # 读入随程序提供的模型表
MODEL_CATALOG = list(_catalog["models"])  # 单独复制一份，稍后可以更新
PROVIDER_BASE_URLS = _catalog["provider_urls"]  # 记下每家厂商的接口地址

PROVIDER_LABELS = {  # 把内部代号换成界面上的名字
    "deepseek": "DeepSeek",  # 深度求索
    "openai": "ChatGPT / OpenAI",  # 把 ChatGPT 和厂商名放在一起
    "gemini": "Google Gemini",  # 谷歌的 Gemini
    "glm": "智谱 GLM",  # 智谱的 GLM
}  # 只有表里的厂商才能通过后面的筛选

DEFAULT_MODEL = next(m["id"] for m in MODEL_CATALOG if m.get("default"))  # 找到清单里标成默认的模型


def canonical_model(model):  # 把旧名字换成现在的模型编号
    """兼容旧客户端设置、会话记录及旧服务端下发的模型 ID。"""  # 旧对话也能找到原来的模型
    for entry in _catalog["models"]:  # 从内置模型表逐项查找
        if model in entry.get("aliases", []):  # 看看是不是这项以前的叫法
            return entry["id"]  # 用现在的名字
    return model  # 没找到别名就照原样使用


def apply_catalog(payload):  # 用服务端的清单更新可选模型
    # 仅接受打包时已信任的厂商端点，避免把本机密钥发送到任意新域名。
    urls = payload.get("provider_urls") or {}  # 取服务端给的厂商地址
    models = payload.get("models") or []  # 取这次下发的模型列表
    if not isinstance(urls, dict) or not isinstance(models, list):  # 两个字段的类型都得对
        return  # 格式不对就沿用现有清单
    compatible = [dict(m, id=canonical_model(m["id"])) for m in models if isinstance(m, dict)  # 只处理字典，同时统一模型编号
                  and all(isinstance(m.get(k), str) and m[k] for k in ("id", "label", "provider"))  # 编号、显示名和厂商都得有内容
                  and m["provider"] in PROVIDER_LABELS  # 本机得认识这个厂商
                  and urls.get(m["provider"]) == PROVIDER_BASE_URLS.get(m["provider"])]  # 接口地址也要和内置地址完全相同
    MODEL_CATALOG[:] = compatible or _catalog["models"]  # 原地更新，筛完是空的就用内置清单


class ProviderError(Exception):  # 让调用方能单独处理模型服务报错
    pass  # 保留厂商返回的错误说明即可


def model_info(model_id: str) -> dict:  # 根据模型编号查详情
    model_id = canonical_model(model_id)  # 兼容旧设置里的别名
    for item in MODEL_CATALOG:  # 在当前可选模型中查找
        if item["id"] == model_id:  # 编号对上了
            return item  # 交回这一项的完整信息
    return MODEL_CATALOG[0]  # 没有匹配项就取列表第一项


def provider_of(model_id: str) -> str:  # 找模型对应的服务商
    return model_info(model_id)["provider"]  # 密钥和请求地址都要按厂商选择


def stream_provider(provider: str, api_key: str, model: str, messages: list,  # 带着个人密钥直接请求厂商
                    tools: list | None = None):  # 普通聊天可以不带工具
    """直连厂商，逐块产出事件：

    {"type": "text", "text": "..."}
    {"type": "tool_calls", "calls": [...]}
    {"type": "done"}
    """  # 收到一段就交给上层处理
    base = PROVIDER_BASE_URLS.get(provider)  # 找对应厂商的固定网址
    if not base:  # 查不到接口地址
        raise ProviderError(f"不支持的模型提供方：{provider}")  # 指出是哪家厂商还不支持
    if not api_key:  # 用户没填个人密钥
        raise ProviderError(f"未填写 {PROVIDER_LABELS.get(provider, provider)} 的 API Key")  # 提示该补哪家的密钥

    model = canonical_model(model)  # 请求里用模型的正式编号
    payload = {  # 准备接口要收的 JSON
        "model": model,  # 指定回答问题的模型
        "messages": messages,  # 带上历史对话
        "stream": True,  # 要求逐段发送回答
    }  # 下面按厂商补充可选设置
    if provider != "openai":  # OpenAI 这里沿用默认采样设置
        payload["temperature"] = 0.4  # 其他厂商把随机性调低一些
    if tools:  # 有工具可用时才把清单发给模型
        # 工具回合不回传思考链。
        if provider in {"deepseek", "glm"}:  # 这两家调用工具时要额外设置
            payload["thinking"] = {"type": "disabled"}  # 关掉思考模式
        payload["tools"] = tools  # 带上工具名称和参数说明
        payload["tool_choice"] = "auto"  # 模型自己决定何时需要工具

    try:  # 单独捕获请求失败
        resp = requests.post(  # 向模型厂商提交对话
            f"{base}/chat/completions",  # 使用兼容的聊天接口
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},  # 用个人密钥认证，按 JSON 提交
            json=payload, stream=True, allow_redirects=False, timeout=(10, 300),  # 禁止自动跳转，给模型留足生成时间
        )  # 响应正文稍后分段读取
    except requests.RequestException as exc:  # 连接超时或网络异常
        raise ProviderError(f"连接模型服务失败：{exc}") from exc  # 把连接失败的原因交给界面

    if resp.status_code != 200:  # 对方没有返回正常响应
        detail = resp.text[:400]  # 先保留一小段错误原文
        try:  # 尝试找更准确的提示
            err = resp.json().get("error", {})  # 读取厂商返回的错误详情
            detail = err.get("message") or detail  # 有明确原因就优先用它
        except ValueError:  # 返回的内容看不懂
            pass  # 没有标准错误消息就沿用原文片段
        resp.close()  # 用完及时释放网络连接
        raise ProviderError(f"模型接口返回错误（HTTP {resp.status_code}）：{detail}")  # 带上状态码和具体提示

    try:  # 读取过程中断也要释放连接
        yield from parse_sse(resp.iter_lines())  # 按行把回答转成事件
    finally:  # 即便只读了半段也要关掉连接
        resp.close()  # 用完及时释放网络连接


def parse_sse(lines):  # 从分段返回的数据里拼出回答和工具请求
    """解析 OpenAI 兼容的 SSE 流，卡密线路复用同一解析器。"""  # 自带密钥和卡密都走这里
    tool_calls: dict[int, dict] = {}  # 按顺序号分别拼每个工具的参数
    completed = False  # 先假定没有收到结束信号
    for raw in lines:  # 逐行读取模型输出
        if not raw:  # 空行只是分隔符
            continue  # 跳过分隔各段的空行
        if isinstance(raw, bytes):  # 网络库可能直接返回字节
            if not raw.startswith(b"data:"):  # 只取真正带数据的行
                continue  # 忽略心跳和其他辅助信息
            data = raw[5:].strip()  # 去掉前面的标记和空白
            if data == b"[DONE]":  # 遇到标准结束标记
                completed = True  # 记下正常结束
                break  # 收到结束标志，不必再等后续内容
            try:  # 试着解析这一段
                chunk = json.loads(data)  # 把字节读成 JSON 对象
            except json.JSONDecodeError as exc:  # 收到无效的 JSON
                raise ProviderError("模型返回了无效的流式数据") from exc  # 提醒调用方这次回答有问题
        else:  # 也支持已经解码的文字
            text_line = raw.strip()  # 去掉行首尾的空白
            if not text_line.startswith("data:"):  # 跳过心跳等辅助信息
                continue  # 继续等下一行数据
            data = text_line[5:].strip()  # 只留下标记后面的正文
            if data == "[DONE]":  # 服务端已经发完
                completed = True  # 确认没有意外断开
                break  # 结束这一次回答的读取
            try:  # 逐段检查文本格式
                chunk = json.loads(data)  # 解析成可读字段
            except json.JSONDecodeError as exc:  # 内容不符合 JSON 格式
                raise ProviderError("模型返回了无效的流式数据") from exc  # 中止本次解析并提示原因
        if chunk.get("error"):  # 连接成功后也可能中途报错
            error = chunk["error"]  # 取出厂商说明
            raise ProviderError(str(error.get("message", error) if isinstance(error, dict) else error))  # 尽量只展示用户能看懂的错误消息
        choices = chunk.get("choices") or []  # 取这一段里的候选回复
        if not choices:  # 有些行只有用量统计
            continue  # 只有统计信息的段落无需显示
        reason = choices[0].get("finish_reason")  # 看第一条回答为什么结束
        if reason in ("length", "content_filter"):  # 长度超限或内容被过滤
            raise ProviderError(f"模型输出未完成：{reason}，请缩小任务后重试")  # 提醒用户这次的输出不完整
        if reason:  # 厂商明确给出了结束原因
            completed = True  # 即使没收到结束标记也算收完
        delta = choices[0].get("delta") or {}  # 只取本次新增加的内容
        text = delta.get("content")  # 从中分出要显示的正文
        if text:  # 这段有文字
            yield {"type": "text", "text": text}  # 立刻交给界面显示
        for tc in delta.get("tool_calls") or []:  # 工具名和参数也可能分好几次送来
            idx = tc.get("index", 0)  # 按序号区分同时发起的调用
            slot = tool_calls.setdefault(  # 第一次遇到这个序号才新建记录
                idx, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}}  # 先给编号、工具名和参数留位置
            )  # 后续片段继续写到同一条记录
            if tc.get("id"):  # 这一段带着调用编号
                slot["id"] = tc["id"]  # 留着匹配工具结果
            # Gemini 后续工具回合需要原样回传思考签名。
            if tc.get("extra_content"):  # 某些厂商需要额外的上下文
                slot["extra_content"] = tc["extra_content"]  # 原样留下供下一轮使用
            fn = tc.get("function") or {}  # 取这一次的函数信息
            if fn.get("name"):  # 这一段含有工具名称
                slot["function"]["name"] += fn["name"]  # 把拆开的名字拼起来
            if fn.get("arguments"):  # 有新传来的参数
                slot["function"]["arguments"] += fn["arguments"]  # 参数要拼完才能按 JSON 解析

    if not completed:  # 数据读完却没有结束信号
        raise ProviderError("模型数据流意外中断，请重试")  # 不要把断线前的半截回答当成完整结果
    if tool_calls:  # 等全部参数收齐再交给工具
        yield {"type": "tool_calls", "calls": [tool_calls[k] for k in sorted(tool_calls)]}  # 按原先的顺序发出调用请求
    yield {"type": "done"}  # 通知上层解析结束
