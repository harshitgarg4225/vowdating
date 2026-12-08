"""Incoming WhatsApp events from your provider (replies, delivery reports).

Point the provider's webhook at
    https://<your domain>/webhooks/whatsapp/<interakt|aisensy|gupshup>?token=<WEBHOOK_TOKEN>
Each delivery is stored in the message log. Check one real delivery in the log before
building on a field: the three providers shape their payloads differently.
"""
import hmac

from fastapi import APIRouter, Depends, HTTPException, Request

from ..config import settings
from ..db import get_db
from ..services import whatsapp

router = APIRouter(prefix="/webhooks", include_in_schema=False)
PROVIDERS = {"interakt", "aisensy", "gupshup"}


@router.api_route("/whatsapp/{provider}", methods=["GET", "POST"])
async def whatsapp_webhook(provider: str, request: Request, token: str = "", db=Depends(get_db)):
    if provider not in PROVIDERS:
        raise HTTPException(404)
    if not settings.webhook_token or not hmac.compare_digest(token, settings.webhook_token):
        raise HTTPException(403, "Bad or missing token.")
    if request.method == "GET":          # some providers ping the URL when you save it
        return {"ok": True}
    try:
        payload = await request.json()
    except ValueError:
        payload = dict(await request.form())
    whatsapp.log_inbound(db, provider, payload)
    return {"ok": True}
