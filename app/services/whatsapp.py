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
    "referral_unlocked": "To a member when a friend they invited adds a photo: {{1}} name, {{2}} how many more profiles, {{3}} link",
    "plan_request": "To a partner when their client asks for a plan: {{1}} name, {{2}} client code, {{3}} plan and amount",
    "broker_intro": "To a partner when another broker asks to meet their client: {{1}} name, {{2}} client code, {{3}} the other brand",
    "broker_intro_answer": "To the broker who asked: {{1}} name, {{2}} profile code, {{3}} yes or no",
    "broker_match": "To a partner when their client and someone else both said yes: {{1}} name, {{2}} client code, "
                    "{{3}} the other brand, or VOW",
    "plan_active": "To a member when their payment is confirmed: {{1}} name, {{2}} plan, {{3}} link",
    "link_again": "To a member who asked for their private link again: {{1}} name, {{2}} their link",
    "service_quote": "To someone who asked for a wedding service, with the price: {{1}} name, {{2}} service, {{3}} price, {{4}} link",
    "service_booked": "To the same person once they have paid: {{1}} name, {{2}} service",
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
    number, dead = normalise(to), False
    template = template or settings.wa_template(event)
    member = db.query(Profile).filter(Profile.whatsapp == number).first() if number and event != "ops_alert" else None
    if not number:
        msg.status = "skipped: not a valid number"
    elif member and member.wa_opt_out:
        msg.status = "skipped: they replied STOP"
    elif member and member.wa_unreachable:
        msg.status = "skipped: number unreachable"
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
        if member:      # three failures in a row: stop messaging this number and stop showing the profile to others
            member.wa_fails = 0 if msg.status == "sent" else (member.wa_fails or 0) + 1
            if member.wa_fails >= 3 and not member.wa_unreachable:
                member.wa_unreachable = dead = True
    db.add(msg)
    db.commit()
    if dead:
        ops_alert(db, f"{member.code}: three WhatsApp messages failed. Messaging stopped and the profile is hidden from picks.")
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
    number = normalise(msg.number)
    senders = db.query(Profile).filter(Profile.whatsapp == number).all() if number and msg.body.strip() else []
    for p in senders:                    # a message from them proves the number works
        p.wa_fails, p.wa_unreachable = 0, False
    if msg.body.strip().upper() in ("STOP", "UNSUBSCRIBE", "STOP ALL"):       # honour opt-outs straight away
        for p in senders:
            p.wa_opt_out = True
        msg.status = "intent: stop"
    db.commit()
    kind = msg.status.lower()            # delivery reports ("sent", "delivered", "read", "failed") are not replies
    report = any(word in kind for word in ("sent", "deliver", "read", "fail", "enqueue", "event", "template"))
    if msg.status != "intent: stop" and senders and not report:
        from agents import replies          # plain-English replies update the profile (agents/replies.py)
        msg.status = replies.handle(db, msg.number, msg.body)[:40]
        db.commit()
    return msg
