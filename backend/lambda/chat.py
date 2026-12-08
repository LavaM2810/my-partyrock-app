"""POST /chat  {"messages": [{"role": "user", "content": "..."}], "context": {...}}

Multi-turn: the frontend sends the whole conversation each time. Nothing is stored.
"""
from common import ApiError, clean_inputs, converse, handle, parse_body
from prompts import CHAT_SYSTEM_PROMPT, FIELDS, OUTPUT_FIELDS

MAX_MESSAGES = 20
MAX_CONTENT = 2000


def _clean_messages(raw):
    if not isinstance(raw, list) or not raw:
        raise ApiError(400, "'messages' must be a non-empty list.")
    merged = []
    for item in raw[-MAX_MESSAGES:]:
        if not isinstance(item, dict):
            raise ApiError(400, "Each message must be an object.")
        role, content = item.get("role"), item.get("content")
        if role not in ("user", "assistant") or not isinstance(content, str):
            raise ApiError(400, "Each message needs a role (user/assistant) and text content.")
        content = content.strip()[:MAX_CONTENT]
        if not content:
            continue
        if merged and merged[-1]["role"] == role:  # Converse requires alternating roles
            merged[-1]["text"] += "\n" + content
        else:
            merged.append({"role": role, "text": content})
    while merged and merged[0]["role"] != "user":  # must start with a user turn
        merged.pop(0)
    if not merged or merged[-1]["role"] != "user":
        raise ApiError(400, "The last message must come from the user.")
    return [{"role": m["role"], "content": [{"text": m["text"]}]} for m in merged]


def _format_context(ctx):
    if not ctx:
        return "(no context provided)"
    return "\n".join(f"{k}: {v}" for k, v in ctx.items())


def _chat(event):
    body = parse_body(event)
    messages = _clean_messages(body.get("messages"))
    raw_ctx = body.get("context")
    ctx = clean_inputs(raw_ctx, FIELDS, max_len=1500)
    ctx.update(clean_inputs(raw_ctx, OUTPUT_FIELDS, max_len=4000))
    system = CHAT_SYSTEM_PROMPT.replace("{context}", _format_context(ctx))
    return {"reply": converse(system, messages, 1000)}


def handler(event, context):
    return handle(_chat, event, context)
