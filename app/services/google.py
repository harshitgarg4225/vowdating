"""Sign in with Google: OpenID Connect, authorization-code flow, with no library.

Off until GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET are set. The one redirect address to register with Google is
{PUBLIC_URL}/auth/google/callback, so the buttons show on the main site only, not on a partner's own domain.

Google tells us who someone is; it never decides which account they get. A profile or a dashboard login is
opened by Google only after its owner connected it while already signed in, or joined (a member) or applied (a
matchmaker) through Google in the first place. An email address typed into a profile or a partner application is never enough to get in:
anyone can type anyone's address.
"""
import base64
import json
import secrets
import time
from urllib.parse import urlencode, urlparse

import httpx

from ..config import settings

AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")
INTENTS = ("signin", "join", "apply", "connect-member", "connect-user")
WAIT = 600          # seconds someone may spend on Google's screen


def enabled() -> bool:
    return bool(settings.google_client_id and settings.google_client_secret)


def here(request) -> bool:
    """Can Google bring this visitor back to the page they are on? Only on the site's own address."""
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(":")[0].lower()
    return enabled() and host == (urlparse(settings.public_url).hostname or "")


def callback_url() -> str:
    return settings.public_url + "/auth/google/callback"


def begin(session, intent: str, base: str = "") -> str:
    """Remember what this visitor set out to do, and -> the address at Google to send them to."""
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    session["g"] = {"state": state, "nonce": nonce, "intent": intent if intent in INTENTS else "signin", "base": base,
                    "at": int(time.time())}
    return AUTH + "?" + urlencode({"client_id": settings.google_client_id, "redirect_uri": callback_url(), "response_type": "code",
                                   "scope": "openid email profile", "state": state, "nonce": nonce, "prompt": "select_account"})


def returned(session, state: str):
    """Is this the same visitor we sent to Google, back in time? -> what they set out to do, or None. Works once."""
    g = session.pop("g", None) or {}
    fresh = time.time() - (g.get("at") or 0) < WAIT
    return g if g and state and fresh and secrets.compare_digest(str(state), str(g.get("state") or "")) else None


def claims_of(id_token: str) -> dict:
    payload = id_token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


def finish(code: str, nonce: str):
    """Swap the code for Google's statement of who this is. -> {sub, email, name}, or None.

    The statement arrives straight from Google over TLS in answer to our client secret, which OpenID Connect
    accepts in place of checking its signature (Core 3.1.3.7). Every claim in it is still checked, and the
    address must be one Google has verified."""
    try:
        r = httpx.post(TOKEN, timeout=10, data={"code": code, "client_id": settings.google_client_id,
                                                "client_secret": settings.google_client_secret,
                                                "redirect_uri": callback_url(), "grant_type": "authorization_code"})
        if r.status_code != 200:
            return None
        c = claims_of(r.json().get("id_token") or "")
        ok = (c.get("iss") in ISSUERS and c.get("aud") == settings.google_client_id and float(c.get("exp") or 0) > time.time()
              and secrets.compare_digest(str(c.get("nonce") or ""), nonce) and c.get("email_verified") in (True, "true")
              and c.get("sub") and c.get("email"))
        return {"sub": str(c["sub"])[:40], "email": str(c["email"]).lower()[:120], "name": str(c.get("name") or "").strip()[:120]} if ok else None
    except (httpx.HTTPError, ValueError, IndexError, TypeError, AttributeError):
        return None
