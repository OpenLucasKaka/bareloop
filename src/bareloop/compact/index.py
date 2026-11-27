import hashlib
import json
import re
from uuid import uuid4

from bareloop.logger import logger
from bareloop.settings import PRIMARY_MODEL, WORKDIR, client

KEEP_RECENT = 50
CONTEXT_LIMIT = 32000
TRANSCRIPT_DIR = WORKDIR / ".bareloop" / ".transcripts"
PERSIST_THRESHOLD = 1000
TOOL_RESULTS_DIR = WORKDIR / ".bareloop" / ".task_outputs" / "tool-results"


def persist_large_output(content, id):
    """
    大文件落盘
    :param content:
    :param id:
    :return:
    """
    if len(str(content)) < PERSIST_THRESHOLD:
        return content
    content = str(content)
    TOOL_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    raw_id = str(id)
    safe_id = raw_id if re.fullmatch(r"[A-Za-z0-9._-]{1,128}", raw_id) else ""
    if not safe_id or safe_id in {".", ".."}:
        digest = hashlib.sha256(raw_id.encode("utf-8")).hexdigest()[:16]
        safe_id = f"tool_{digest}"
    content_digest = hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]
    path = TOOL_RESULTS_DIR / f"{safe_id}_{content_digest}.txt"
    if not path.exists():
        path.write_text(content, encoding="utf-8")
    prefix = f"<persisted-output>\nFull output: {path}\nPreview:\n"
    suffix = "\n</persisted-output>"
    preview_length = min(256, max(0, len(content) - len(prefix) - len(suffix) - 1))
    return f"{prefix}{content[:preview_length]}{suffix}"


def tool_budget_result(messages, max_bytes=20000):
    """
    当工具调用输出结果过大落盘本地
    :param messages:
    :param max_bytes:
    :return:
    """
    recent_tool_indexes = []
    for index in range(len(messages) - 1, -1, -1):
        m = messages[index]
        if m["role"] == "assistant" or m["role"] == "user":
            break
        if m["role"] == "tool":
            recent_tool_indexes.append(index)
    all_bytes = sum(len(str(messages[index]["content"])) for index in recent_tool_indexes)
    if all_bytes <= max_bytes:
        return messages
    ranked = sorted(
        recent_tool_indexes,
        key=lambda index: len(str(messages[index]["content"])),
        reverse=True,
    )
    for index in ranked:
        if all_bytes <= max_bytes:
            break
        message = messages[index]
        if len(str(message["content"])) < PERSIST_THRESHOLD:
            continue
        message["content"] = persist_large_output(message["content"], message["tool_call_id"])
        all_bytes = sum(len(str(messages[i]["content"])) for i in recent_tool_indexes)
    return messages


def micro_compact(messages):
    """
    上下文过长, 将删除最早的工具调用结果, 如需要重新调用即可
    :param messages:
    :return:
    """
    tool_messages = []
    for m in messages:
        if m["role"] == "tool":
            tool_messages.append(m)
    if len(tool_messages) < KEEP_RECENT:
        return messages
    for m in tool_messages[:-KEEP_RECENT]:
        if len(m["content"]) > 120:
            m["content"] = "[Earlier tool result compacted. Re-run if needed.]"
    return messages


def write_transcript(messages):
    TRANSCRIPT_DIR.mkdir(parents=True, exist_ok=True)
    path = TRANSCRIPT_DIR / f".transcript_{uuid4().hex}.jsonl"
    with path.open("x", encoding="utf-8") as f:
        for m in messages:
            f.write(json.dumps(m, ensure_ascii=False, default=str) + "\n")
    return path


def summarize_history(messages):
    conversation = json.dumps(messages, default=str)[:80000]
    prompt = (
        "Summarize this coding-agent conversation so work can continue.\n"
        "Preserve: 1. current goal, 2. key findings/decisions, 3. files read/changed, "
        "4. remaining work, 5. user constraints.\nBe compact but concrete.\n\n" + conversation
    )
    response = client.chat.completions.create(
        model=PRIMARY_MODEL, messages=[{"role": "user", "content": prompt}], max_tokens=2000
    )
    return response.choices[0].message.content


def compact_history(messages):
    transcript_path = write_transcript(messages)
    logger.info(f"{transcript_path}")
    summarize = summarize_history(messages)
    instructions = [
        message for message in messages if message.get("role") in {"system", "developer"}
    ]
    return [*instructions, {"role": "user", "content": f"[Compacted]\n\n{summarize}"}]


def reactive_compact(messages: list) -> list:
    """
    当 Provider 抛出上下文超限（Context Limit / Token Overflow）错误时的被动紧急压缩策略。
    1. 强制将所有较长（>200字符）的 tool 结果进行落盘或截断；
    2. 如果仍然过长，执行 compact_history 进行全量语义摘要。
    """
    compacted = []
    for m in messages:
        msg = dict(m)
        if msg.get("role") == "tool":
            content = str(msg.get("content", ""))
            if len(content) > 200:
                tool_id = msg.get("tool_call_id", "reactive")
                msg["content"] = persist_large_output(content, tool_id)
                if len(str(msg["content"])) > 300:
                    msg["content"] = (
                        "[Tool result truncated due to context limit overflow. Re-run if needed.]"
                    )
        compacted.append(msg)

    if len(compacted) > 10:
        return compact_history(compacted)
    return compacted
