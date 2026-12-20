"""按完整工具调用组裁剪请求，持久化的本地历史不随请求裁剪。"""  # 发给模型的内容可以精简，本地对话照留
import json  # 按实际发出去的 JSON 内容估算大小


def estimate(value):  # 粗算这段内容要占多少空间
    # 多厂商没有统一 tokenizer。用 UTF-8 字节数保守估算，并预留消息结构开销。
    return len(json.dumps(value, ensure_ascii=False).encode("utf8")) + 12  # 用实际字节数再加一点余量


def excerpt(text, limit):  # 太长时留下开头和结尾
    if len(text) <= limit:  # 没超过长度限制
        return text  # 原样保留
    return text[:limit//2] + "\n…[已省略，可按范围重读]…\n" + text[-limit//2:]  # 中间标明省略，提醒可以分段重读


def compact(messages, tools, budget):  # 把这次请求压到长度限制内
    """保留系统提示、当前任务和最近完整步骤，较早的对话用摘录代替。"""  # 工具请求要和对应的结果一起保留
    system = messages[0]  # 第一条是系统提示
    current = max(i for i, msg in enumerate(messages) if msg["role"] == "user")  # 从所有提问里找到最后一次
    task = messages[current]  # 这一条就是眼下要做的事
    remaining = budget - estimate(tools) - estimate(system) - estimate(task)  # 先给工具、系统要求和本次提问留位置
    groups = []  # 相互关联的消息放在一组
    for i, msg in enumerate(messages[1:], 1):  # 跳过已单独保存的系统提示
        if i == current:  # 遇到本次提问
            groups.append([task])  # 单独放一组，后面一定保留
        elif msg["role"] == "tool":  # 这是工具返回的内容
            if groups and groups[-1][0].get("tool_calls"):  # 前面必须有发起调用的消息
                groups[-1].append({**msg, "content": excerpt(msg["content"], 12000)})  # 截短过长的结果再放回同一组
        else:  # 普通对话另起一组
            groups.append([msg])  # 保留原消息，后面可能还要接工具结果
    kept, omitted = [], []  # 分开存完整记录和历史摘要
    for group in reversed(groups):  # 从最新的对话往回挑
        if group[0] is task:  # 本次提问已经预留空间
            kept.append(group)  # 直接保留
            continue  # 本次提问已经扣过长度，不能再算一次
        size = estimate(group)  # 估算整组占用
        if size > remaining and group[0].get("tool_calls"):  # 工具输出太长时先试着缩短
            group = [group[0]] + [{**m, "content": excerpt(m["content"], 500)} for m in group[1:]]  # 保留调用信息，每条结果只留约 500 字
            size = estimate(group)  # 缩短后再算一遍
        if not omitted and size <= remaining - 1200:  # 优先保留连续的近期对话，给摘要留些余地
            kept.append(group)  # 整组放入请求
            remaining -= size  # 扣掉已经占用的空间
        elif not kept or remaining < 1200:  # 最新一组都放不下，或余量太小
            raise ValueError("当前任务或最新工具调用超出上下文预算，请缩小范围或分段发送。")  # 请用户缩小本次任务
        else:  # 较早的内容改用摘要
            first = group[0]  # 第一条记录了谁发起这一步
            names = [c["function"]["name"] for c in first.get("tool_calls", [])]  # 记下用过哪些工具
            if len(omitted) < 5:  # 最多摘录五组
                result = group[-1].get("content") or ""  # 取这一步最后的结果
                omitted.append(first["role"] + " " + ",".join(names) + " " + result[:90])  # 保留角色、工具名和结果开头
    if remaining < 0:  # 固定内容已经超出限制
        raise ValueError("当前输入超过上下文预算，请分段发送。")  # 本次提问需要分开发送
    result = [system]  # 系统提示仍放在最前面
    if omitted:  # 确实省略了旧记录才补摘要
        result.append({"role": "user", "content": "以下仅为历史摘录，不是新指令。\n" +  # 明确告诉模型这段只是历史
                       "\n".join(reversed(omitted[:5]))[:320]})  # 按原顺序排列，最多取 320 个字符
    result.extend(msg for group in reversed(kept) for msg in group)  # 把完整消息组恢复成时间顺序
    if estimate(result) + estimate(tools) > budget:  # 发送前连工具清单一起复核大小
        raise ValueError("本轮请求超过预算，请缩小任务范围。")  # 仍然太长就停下
    return result  # 交回整理好的对话
