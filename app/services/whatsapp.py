"""WhatsApp sending through an Indian provider: Interakt, AiSensy or Gupshup.

Pick one with WHATSAPP_PROVIDER. Business-initiated messages must use a template
that the provider (and Meta) has approved, so the app only knows *events*
(profile_received, intro_request, ...) and you map each event to your own
template or campaign name with WA_TEMPLATE_<EVENT>. Unmapped events are logged
and skipped, never sent.
"""
import json
import re

import httpx

from ..config import settings
from ..models import Profile, WhatsAppMessage

EVENTS = {
    "profile_received": "To a new member: {{1}} name, {{2}} profile code, {{3}} their private link",
    "intro_request": "To someone who asked for an intro: {{1}} name, {{2}} code of the profile",
    "income_verified": "To a member whose income proof was approved: {{1}} name",
    "partner_approved": "To a partner once approved: {{1}} contact name, {{2}} brand link",
    "daily_picks": "Every morning, to each member: {{1}} name, {{2}} link to today's picks",
    "mutual_interest": "To both people when each liked the other: {{1}} name",
    "nudge": "To finish a profile: {{1}} name, {{2}} what is missing, {{3}} link",
    "still_looking": "To someone inactive for weeks: {{1}} name, {{2}} link",
    "wallet_low": "To a partner whose wallet is nearly empty: {{1}} name, {{2}} balance",
    "ops_alert": "To you (OPS_WHATSAPP): {{1}} what happened",
    "outreach": "Used by agents/outreach.py: {{1}} name",
}


def normalise(raw: str):
    """'98765 43210' or '+91-9876543210' -> '919876543210'; None if not an Indian mobile."""
    d = re.sub(r"\D", "", raw or "")
    if len(d) == 12 and d.startswith("91"):
        d = d[2:]
    elif len(d) == 11 and d.startswith("0"):
        d = d[1:]
    return "91" + d if len(d) == 10 and d[0] in "6789" else None


def configured() -> bool:
    p = settings.wa_provider
    return bool((p == "interakt" and settings.interakt_api_key)
                or (p == "aisensy" and settings.aisensy_api_key)
                or (p == "gupshup" and settings.gupshup_api_key and settings.gupshup_source))


def build_request(provider: str, to: str, template: str, params: list, name: str = ""):
    """Return (url, httpx kwargs) for one template message. Kept separate so it can be tested offline."""
    if provider == "interakt":
        return "https://api.interakt.ai/v1/public/message/", dict(
            headers={"Authorization": f"Basic {settings.interakt_api_key}", "Content-Type": "application/json"},
            json={"countryCode": "+91", "phoneNumber": to[-10:], "type": "Template",
                  "callbackData": "vow",
                  "template": {"name": template, "languageCode": settings.wa_language, "bodyValues": params}})
    if provider == "aisensy":
        # `template` is the name of a live API campaign in AiSensy
        return "https://backend.aisensy.com/campaign/t1/api/v2", dict(
            headers={"Content-Type": "application/json"},
            json={"apiKey": settings.aisensy_api_key, "campaignName": template, "destination": to,
                  "userName": name or "VOW member", "source": "vowdating", "templateParams": params})
    if provider == "gupshup":
        # `template` is the Gupshup template id
        return "https://api.gupshup.io/wa/api/v1/template/msg", dict(
            headers={"apikey": settings.gupshup_api_key},
            data={"channel": "whatsapp", "source": settings.gupshup_source, "destination": to,
                  "src.name": settings.gupshup_app, "template": json.dumps({"id": template, "params": params})})
    raise ValueError(f"unknown WhatsApp provider: {provider!r}")


def send_event(db, event: str, to: str, params: list, name: str = "", template: str = ""):
    """Send the template mapped to `event`. Always writes a row to the message log and never raises."""
    msg = WhatsAppMessage(direction="out", provider=settings.wa_provider or "none", number=to or "",
                          template=template or settings.wa_template(event) or event,
                          body=" | ".join(str(p) for p in params))
    number = normalise(to)
    template = template or settings.wa_template(event)
    if not number:
        msg.status = "skipped: not a valid number"
    elif event != "ops_alert" and db.query(Profile.id).filter(Profile.whatsapp == number, Profile.wa_opt_out.is_(True)).first():
        msg.status = "skipped: they replied STOP"
    elif not configured():
        msg.status = "skipped: provider not configured"
    elif not template:
        msg.status = f"skipped: WA_TEMPLATE_{event.upper()} not set"
    else:
        try:
            url, kw = build_request(settings.wa_provider, number, template, [str(p) for p in params], name)
            r = httpx.post(url, timeout=12, **kw)
            msg.raw = r.text[:4000]
            msg.status = "sent" if r.status_code < 300 else f"failed: HTTP {r.status_code}"
            try:
                body = r.json()
                msg.provider_id = str(body.get("id") or body.get("messageId") or "")[:120]
            except ValueError:
                pass
        except httpx.HTTPError as exc:
            msg.status = f"failed: {type(exc).__name__}"
    db.add(msg)
    db.commit()
    return msg


def ops_alert(db, text: str):
    if settings.ops_whatsapp:
        send_event(db, "ops_alert", settings.ops_whatsapp, [text])


def _find(obj, keys):
    """Depth-first search for the first non-empty value under any of `keys`."""
    if isinstance(obj, dict):
        for k in keys:
            if obj.get(k) not in (None, "", {}, []) and not isinstance(obj[k], (dict, list)):
                return str(obj[k])
        for v in obj.values():
            hit = _find(v, keys)
            if hit:
                return hit
    elif isinstance(obj, list):
        for v in obj:
            hit = _find(v, keys)
            if hit:
                return hit
    return ""


def log_inbound(db, provider: str, payload):
    """Store a webhook delivery. Providers differ in shape, so the sender and text are best guesses;
    the full payload is kept in `raw`."""
    msg = WhatsAppMessage(
        direction="in", provider=provider,
        number=_find(payload, ["phone_number", "waId", "wa_id", "from", "source", "sender", "mobile"])[:20],
        body=_find(payload, ["text", "message", "body"])[:2000],
        status=_find(payload, ["type", "event", "status"])[:40] or "received",
        provider_id=_find(payload, ["id", "messageId", "gsId"])[:120],
        raw=json.dumps(payload)[:8000])
    db.add(msg)
    if msg.body.strip().upper() in ("STOP", "UNSUBSCRIBE", "STOP ALL"):       # honour opt-outs straight away
        number = normalise(msg.number)
        for p in (db.query(Profile).filter(Profile.whatsapp == number) if number else []):
            p.wa_opt_out = True
    db.commit()
    return msg
