"""POST /generate  {"widget": "schedule", "inputs": {"Task Title": "..."}}"""
from common import ApiError, clean_inputs, converse, handle, parse_body
from prompts import FIELDS, OUTPUT_FIELDS, SYSTEM_PROMPT, WIDGETS, render



def _generate(event):
    body = parse_body(event)
    widget_id = body.get("widget")
    widget = WIDGETS.get(widget_id) if isinstance(widget_id, str) else None
    if widget is None:
        raise ApiError(400, "Unknown widget.")

    inputs = clean_inputs(body.get("inputs"), FIELDS)
    inputs.update(clean_inputs(body.get("inputs"), OUTPUT_FIELDS, max_len=8000))

    missing = [f for f in widget["required"] if f not in inputs]
    if missing:
        raise ApiError(400, "Please fill in: " + ", ".join(missing) + ".")

    prompt = render(widget["prompt"], inputs)
    messages = [{"role": "user", "content": [{"text": prompt}]}]
    text = converse(SYSTEM_PROMPT, messages, widget["max_tokens"])
    return {"widget": widget_id, "title": widget["title"], "text": text}


def handler(event, context):
    return handle(_generate, event, context)
