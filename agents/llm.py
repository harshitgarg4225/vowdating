"""The one place the agents talk to the Claude API. Needs ANTHROPIC_API_KEY.
Change the model with VOW_LLM_MODEL."""
import base64
import json
import os
import re

MODEL = os.environ.get("VOW_LLM_MODEL", "claude-sonnet-5-5")


def available() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def file_block(path: str, content_type: str) -> dict:
    """A PDF or image as a content block the Messages API can read."""
    with open(path, "rb") as fh:
        data = base64.standard_b64encode(fh.read()).decode()
    kind = "document" if content_type == "application/pdf" else "image"
    return {"type": kind, "source": {"type": "base64", "media_type": content_type, "data": data}}


def ask(system: str, content, max_tokens: int = 700) -> str:
    import anthropic  # imported here so the web app starts without the key or the package in use

    msg = anthropic.Anthropic().messages.create(
        model=MODEL, max_tokens=max_tokens, system=system, messages=[{"role": "user", "content": content}])
    return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")


def parse_json(text: str) -> dict:
    """Pull the first JSON object out of a reply, tolerating code fences around it."""
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        raise ValueError("no JSON object in the model's reply")
    return json.loads(m.group(0))
