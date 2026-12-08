"""The one place the agents talk to the Claude API, and the meter on what that costs. Needs ANTHROPIC_API_KEY.

Two models. Reading and sorting (wishes, photos, income proofs, biodatas, WhatsApp replies, the matchmaker's notes)
goes to the small fast one. Judgement (the weekly growth plan) goes to the larger one. Change them with
VOW_LLM_FAST_MODEL and VOW_LLM_MODEL.

Every call is written to ai_calls with the tokens it used and what that cost. Before a call, today's total is
checked against the limit the owner sets under Prices and limits ("AI spend a day"), and each agent also has its own
number of calls a day. When either is reached, BudgetSpent is raised and the agent falls back to its plain rules or
waits for tomorrow. So a month can never cost more than the daily limit times its days, whatever members, partners
or a runaway script do. A call also gives up after a few seconds, so a page never hangs on the API.
"""
import base64
import io
import json
import re
from datetime import datetime, timedelta, timezone

from app.config import settings

MODEL = settings.llm_model
FAST = settings.llm_fast_model
IST = timezone(timedelta(hours=5, minutes=30))

# US dollars per million tokens (input, output), from platform.claude.com/docs/en/about-claude/pricing, December 2026.
# A model that is not listed is costed at the dearest price there is, so the limit errs on the safe side.
PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.0, 10.0), "claude-opus-5-5": (4.0, 20.0)}
UNLISTED = (10.0, 50.0)

# what each agent is for, and the most calls it may make in a day (the rupee limit applies on top)
JOBS = {
    "wish": ("Rates how well each candidate fits a member's wish in their own words", 3000),
    "photo": ("Checks that a new photo is a clear picture of one adult", 80),
    "income": ("Pre-reads an income proof for the person who approves it", 40),
    "biodata": ("Reads a scanned or oddly laid out biodata a partner uploaded", 600),
    "reply": ("Sorts a WhatsApp reply the plain rules did not understand", 400),
    "match": ("Writes the matchmaker's two-sentence note on a suggested pair", 60),
    "growth": ("Proposes one growth experiment a week", 3),
    "other": ("Anything else", 50),
}


class BudgetSpent(RuntimeError):
    """Today's AI limit is used up. The caller falls back to its rules, or leaves the work for tomorrow."""


def available() -> bool:
    return bool(settings.anthropic_api_key)


def today():
    return datetime.now(IST).date()


def cost_inr(model: str, tokens_in: int, tokens_out: int) -> float:
    price_in, price_out = PRICES.get(model, UNLISTED)
    return round((tokens_in * price_in + tokens_out * price_out) / 1_000_000 * settings.usd_inr, 4)


def spent(db, day=None) -> float:
    """Rupees the agents have used on one India day (today by default)."""
    from sqlalchemy import func

    from app.models import AiCall
    return float(db.query(func.coalesce(func.sum(AiCall.cost_inr), 0)).filter(AiCall.day == (day or today())).scalar() or 0)


def room(db, job: str) -> str:
    """Why this agent may not call right now, or "" when it may."""
    from app.models import AiCall
    from app.services import rates
    limit = rates.get(db, "ai_daily_inr")
    if limit <= 0:
        return "the AI is switched off (the daily limit is 0)"
    if spent(db) >= limit:
        return f"today's AI limit of Rs {limit} is used up"
    calls = db.query(AiCall).filter(AiCall.day == today(), AiCall.job == job).count()
    if calls >= JOBS.get(job, JOBS["other"])[1]:
        return f"this agent has made its {calls} calls for today"
    return ""


def _record(job, model, tokens_in=0, tokens_out=0, ok=True, note=""):
    from app.db import SessionLocal
    from app.models import AiCall
    try:
        with SessionLocal() as db:
            db.add(AiCall(day=today(), job=job, model=model, tokens_in=tokens_in, tokens_out=tokens_out,
                          cost_inr=cost_inr(model, tokens_in, tokens_out), ok=ok, note=note[:120]))
            db.commit()
    except Exception:
        pass                     # the meter must never break the work it is measuring


def file_block(path: str, content_type: str, max_pages: int = 4) -> dict:
    """A PDF or image as a content block the Messages API can read. Only the first pages of a long PDF are sent:
    what we look for is on the first page or two, and every extra page is paid for."""
    with open(path, "rb") as fh:
        raw = fh.read()
    if content_type == "application/pdf":
        try:
            from pypdf import PdfReader, PdfWriter
            pages = PdfReader(io.BytesIO(raw)).pages
            if len(pages) > max_pages:
                short, out = PdfWriter(), io.BytesIO()
                for page in pages[:max_pages]:
                    short.add_page(page)
                short.write(out)
                raw = out.getvalue()
        except Exception:
            pass                 # an odd PDF goes as it is; the size check below still applies
    if len(raw) > 6 * 1024 * 1024:
        raise ValueError("the file is too large to read automatically")
    kind = "document" if content_type == "application/pdf" else "image"
    return {"type": kind, "source": {"type": "base64", "media_type": content_type, "data": base64.standard_b64encode(raw).decode()}}


def ask(system: str, content, max_tokens: int = 700, *, job: str = "other", fast: bool = True, timeout: float = 25.0) -> str:
    """One question to Claude. Counted, limited, and never waited on for long."""
    import anthropic  # imported here so the web app starts without the key or the package in use

    from app.db import SessionLocal
    with SessionLocal() as db:
        blocked = room(db, job)
    if blocked:
        raise BudgetSpent(blocked)
    model = FAST if fast else MODEL
    try:
        msg = anthropic.Anthropic(api_key=settings.anthropic_api_key, timeout=timeout, max_retries=1).messages.create(
            model=model, max_tokens=max_tokens, system=system, messages=[{"role": "user", "content": content}])
    except Exception as exc:
        _record(job, model, ok=False, note=type(exc).__name__)
        raise
    usage = getattr(msg, "usage", None)
    _record(job, model, getattr(usage, "input_tokens", 0) or 0, getattr(usage, "output_tokens", 0) or 0)
    return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")


def parse_json(text: str) -> dict:
    """Pull the first JSON object out of a reply, tolerating code fences around it."""
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        raise ValueError("no JSON object in the model's reply")
    out = json.loads(m.group(0))
    if not isinstance(out, dict):
        raise ValueError("the model's reply is not a JSON object")
    return out
