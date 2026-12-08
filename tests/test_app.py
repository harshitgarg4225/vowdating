"""End-to-end checks through the real routes, in the order a new deployment is used."""
import io
import json

from fastapi.testclient import TestClient
from PIL import Image

from app import prefs
from app.main import app
from app.models import IncomeDocument, IntroRequest, Partner, Payment, Photo, Pick, Profile, Unlock, WhatsAppMessage
from app.services import wallet, whatsapp

PDF = b"%PDF-1.4\n% a tiny stand-in for a salary slip\n"
ASHA = {"gender": "Woman", "looking_for": "A man", "full_name": "Asha Verma", "whatsapp": "98765 43210",
        "dob": "1997-05-10", "current_city": "Patiala"}
ROHAN = {"gender": "Man", "looking_for": "A woman", "full_name": "Rohan Mehta", "whatsapp": "9811122233",
         "dob": "1995-02-01", "current_city": "Patiala"}


def photo(width=1600, height=2000, colour=(180, 60, 90)):
    buf = io.BytesIO()
    Image.new("RGB", (width, height), colour).save(buf, "JPEG")
    return ("me.jpg", io.BytesIO(buf.getvalue()), "image/jpeg")


def join(c, person, ref=""):
    """Walk the six essential questions the way a phone would. -> the response after the last one."""
    c.get("/start?new=1" + (f"&ref={ref}" if ref else ""))
    r = None
    for key in ("gender", "looking_for", "full_name", "whatsapp", "dob", "current_city"):
        data = {key: person[key]}
        if key == "whatsapp":
            data["consent"] = "1"
        r = c.post(f"/start/{key}", data=data, follow_redirects=False)
        assert r.status_code == 303 or key == "current_city", (key, r.text[:300])
    return r


def test_phone_numbers_and_provider_requests():
    assert whatsapp.normalise("+91 98765-43210") == "919876543210"
    assert whatsapp.normalise("09876543210") == "919876543210"
    assert whatsapp.normalise("12345") is None and whatsapp.normalise("1234567890") is None
    url, kw = whatsapp.build_request("interakt", "919876543210", "welcome", ["Asha", "AB12"])
    assert url.endswith("/v1/public/message/") and kw["json"]["phoneNumber"] == "9876543210"
    assert kw["json"]["template"] == {"name": "welcome", "languageCode": "en", "bodyValues": ["Asha", "AB12"]}
    url, kw = whatsapp.build_request("aisensy", "919876543210", "welcome_campaign", ["Asha"], "Asha")
    assert kw["json"]["campaignName"] == "welcome_campaign" and kw["json"]["destination"] == "919876543210"
    url, kw = whatsapp.build_request("gupshup", "919876543210", "tmpl-id", ["Asha"])
    assert url.endswith("/wa/api/v1/template/msg") and json.loads(kw["data"]["template"]) == {"id": "tmpl-id", "params": ["Asha"]}


def test_public_pages_load(client):
    for path in ("/", "/services", "/partners", "/privacy", "/login", "/healthz", "/sitemap.xml", "/robots.txt"):
        assert client.get(path).status_code == 200, path
    assert client.get("/nope").status_code == 404
    assert client.get("/admin", follow_redirects=False).status_code == 303
    assert client.get("/join", follow_redirects=False).headers["location"] == "/start"      # the long form is gone
    assert client.get("/start/religion", follow_redirects=False).headers["location"] == "/start"   # no profile yet


def test_one_question_at_a_time(client, db):
    client.get("/start?new=1")
    page = client.get("/start/gender").text
    assert "I am a" in page and page.count('<button class="opt') == 2 and "Religion" not in page     # one question, nothing else
    assert client.get("/start/dob", follow_redirects=False).headers["location"] == "/start/gender"   # cannot jump ahead
    assert client.post("/start/gender", data={"gender": "Other"}).status_code == 422
    client.post("/start/gender", data={"gender": "Woman"})
    client.post("/start/looking_for", data={"looking_for": "A man"})
    client.post("/start/full_name", data={"full_name": "Too Young"})
    assert client.post("/start/whatsapp", data={"whatsapp": "9876500000"}).status_code == 422          # consent not ticked
    assert client.post("/start/whatsapp", data={"whatsapp": "123", "consent": "1"}).status_code == 422
    client.post("/start/whatsapp", data={"whatsapp": "9876500000", "consent": "1"})
    r = client.post("/start/dob", data={"dob": "2012-01-01"})
    assert r.status_code == 422 and "at least 18" in r.text
    assert db.query(Profile).count() == 0                                                  # nothing saved until the essentials are in

    r = join(client, ASHA)
    assert r.headers["location"] == "/start/prefs"
    asha = db.query(Profile).filter(Profile.full_name == "Asha Verma").one()
    assert asha.whatsapp == "919876543210" and asha.status == "new" and asha.show_on_map is False and len(asha.token) > 20
    assert db.query(WhatsAppMessage).filter(WhatsAppMessage.status.like("skipped%")).count() >= 1

    # what she wants: up to three criteria, or her own words
    assert client.post("/start/prefs", data={}).status_code == 422
    assert client.post("/start/prefs", data={"criteria": ["age", "city", "diet", "income"]}).status_code == 422
    r = client.post("/start/prefs", data={"criteria": ["age", "city"], "unique": "Someone who wants to build a business"},
                    follow_redirects=False)
    assert r.headers["location"] == "/start/pref/0"
    assert client.post("/start/pref/0", data={"min": "30", "max": "26"}).status_code == 422
    client.post("/start/pref/0", data={"min": "26", "max": "32"})
    r = client.post("/start/pref/1", data={"mode": "Same city as me"}, follow_redirects=False)
    assert r.headers["location"] == "/start/pref/2"
    assert client.get("/start/pref/2", follow_redirects=False).headers["location"] == "/start/photos"
    db.refresh(asha)
    assert [prefs.describe(c) for c in prefs.load(asha)] == ["Age 26 to 32", "Same city as me"]

    # photos: high resolution only, at most four, location data stripped by re-saving
    r = client.post("/start/photos", files=[("photos", photo(640, 480))])
    assert r.status_code == 422 and "too small" in r.text
    r = client.post("/start/photos", files=[("photos", ("x.jpg", io.BytesIO(b"not an image"), "image/jpeg"))])
    assert r.status_code == 422 and "not a photo" in r.text
    r = client.post("/start/photos", files=[("photos", photo()) for _ in range(5)])
    assert r.status_code == 422 and db.query(Photo).filter(Photo.profile_id == asha.id).count() == 4
    first = db.query(Photo).filter(Photo.profile_id == asha.id).first()
    client.post("/start/photos", data={"remove": str(first.id)})
    assert db.query(Photo).filter(Photo.profile_id == asha.id).count() == 3

    r = client.post("/start/map", data={"show": "Yes, show my pin"}, follow_redirects=False)
    assert r.headers["location"].startswith(f"/me/{asha.token}")
    db.refresh(asha)
    assert asha.show_on_map is True

    # the rest of the biodata: one tap each, skippable, in order
    assert client.get("/start/next", follow_redirects=False).headers["location"] == "/start/religion"
    assert client.get("/start/religion/skip", follow_redirects=False).headers["location"] == "/start/caste"
    client.post("/start/caste", data={"caste": ""})
    r = client.post("/start/height_cm", data={"height_cm": "165"}, follow_redirects=False)
    assert r.status_code == 303
    client.post("/start/diet", data={"diet": "Vegetarian"})
    db.refresh(asha)
    assert asha.height_cm == 165 and asha.diet == "Vegetarian"
    r = client.post("/start/proof", files={"doc_salary_slip": ("slip.pdf", io.BytesIO(PDF), "application/pdf")}, follow_redirects=False)
    assert r.status_code == 303
    db.refresh(asha)
    assert asha.income_status == "pending"

    # the same number cannot make a second profile, and nobody is logged in by typing a number
    again = TestClient(app)
    with again:
        r = join(again, ASHA)
        assert r.status_code == 200 and "already have a profile" in r.text and asha.token not in r.text
        assert again.get("/start/religion", follow_redirects=False).headers["location"].endswith("/start")
    assert db.query(Profile).filter(Profile.whatsapp == "919876543210").count() == 1


def test_admin_setup_review_and_public_pin(client, db):
    assert client.post("/setup", data={"email": "me@example.com", "password": "short"}).status_code == 422
    r = client.post("/setup", data={"email": "me@example.com", "password": "a-long-password"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/admin"
    assert client.get("/setup").status_code == 404                       # works once only
    for path in ("", "/profiles", "/income", "/intros", "/enquiries", "/vendors", "/partners", "/plans", "/payments",
                 "/wallets", "/engines", "/matches", "/whatsapp"):
        assert client.get("/admin" + path).status_code == 200, path

    p = db.query(Profile).filter(Profile.full_name == "Asha Verma").one()
    assert not [x for x in client.get("/api/pins").json()["pins"] if x.get("code") == p.code]   # hidden until reviewed
    page = client.get(f"/admin/profiles/{p.id}").text
    assert "Age 26 to 32" in page and "build a business" in page and p.token in page
    client.post(f"/admin/profiles/{p.id}", data={"status": "active", "show_on_map": "1", "income_status": "pending"})
    doc = db.query(IncomeDocument).filter(IncomeDocument.profile_id == p.id).one()
    assert client.get(f"/admin/docs/{doc.id}").content == PDF
    client.post(f"/admin/income/{doc.id}", data={"action": "approve"})
    pin = [x for x in client.get("/api/pins").json()["pins"] if x.get("code") == p.code][0]
    assert pin["verified"] is True and pin["area"] == "Patiala" and set(pin) == {"t", "code", "lat", "lng", "who", "age", "field", "area", "verified", "demo"}
    leaked = json.dumps(client.get("/api/pins").json())
    assert "Asha" not in leaked and "9876543210" not in leaked

    assert "1 person in Patiala" in client.get("/singles/patiala").text and client.get("/singles/nowhere").status_code == 404
    r = client.post(f"/intro/{p.code}", data={"name": "Kabir", "whatsapp": "9812345678"})
    assert r.status_code == 200 and "Request sent" in r.text
    assert client.post("/services", data={"service": "pandit_booking", "name": "Meera", "whatsapp": "9812345670"}).status_code == 200
    client.post("/admin/vendors", data={"name": "Test Pandit", "category": "pandit", "city": "Chandigarh"})
    assert any(x["t"] == "service" and x["name"] == "Test Pandit" for x in client.get("/api/pins").json()["pins"])
    r = client.post("/admin/engines/nudges", follow_redirects=True)
    assert "nudges" in r.text
    client.post("/logout")


def test_daily_picks_without_names_and_mutual_interest(client, db):
    asha = db.query(Profile).filter(Profile.full_name == "Asha Verma").one()
    rohan_client = TestClient(app)
    with rohan_client:
        join(rohan_client, ROHAN, ref=asha.code)
        rohan = db.query(Profile).filter(Profile.full_name == "Rohan Mehta").one()
        assert rohan.referred_by == asha.code                                         # the invite link is tracked
        rohan_client.post("/start/prefs", data={"criteria": ["diet"]})
        rohan_client.post("/start/pref/0", data={"diet": "Vegetarian"})
        page = rohan_client.get(f"/me/{rohan.token}").text
        pick = db.query(Pick).filter(Pick.viewer_id == rohan.id).one()                # Asha is active, so he gets her
        assert pick.candidate_id == asha.id and "Vegetarian" in pick.reasons
        assert "Woman, 29" in page or "Woman, 28" in page or "Woman, 30" in page
        assert "Asha" not in page and "Verma" not in page and "9876543210" not in page    # never the name or number
        assert "blurred until you add yours" in page and "/media/" in page             # no photos of his own yet
        media = [part.split('"')[0] for part in page.split('src="')[1:] if part.startswith("/media/")][0]
        assert rohan_client.get(media).headers["content-type"] == "image/jpeg"
        assert rohan_client.get("/media/forged-link").status_code == 404
        r = rohan_client.post(f"/me/{rohan.token}/pick/{pick.id}", data={"action": "interested"}, follow_redirects=True)
        assert "If they say yes too" in r.text
        assert rohan_client.get("/me/not-a-real-token").status_code == 404

    # Asha sees nobody yet: Rohan is not reviewed. Once he is active he shows up first, because he liked her.
    assert db.query(Pick).filter(Pick.viewer_id == asha.id).count() == 0
    rohan.status = "active"
    db.commit()
    page = client.get(f"/me/{asha.token}").text
    mine = db.query(Pick).filter(Pick.viewer_id == asha.id).one()
    assert mine.candidate_id == rohan.id and "They are interested in you" in mine.reasons and "Rohan" not in page
    assert "Matches what you asked for: Age 26 to 32; Same city as me" in mine.reasons
    r = client.post(f"/me/{asha.token}/pick/{mine.id}", data={"action": "interested"}, follow_redirects=True)
    assert "They said yes too" in r.text
    intro = db.query(IntroRequest).filter(IntroRequest.status == "approved").one()
    assert {intro.profile_id, db.query(Profile).filter(Profile.code == intro.requester_code).one().id} == {asha.id, rohan.id}
    assert "Asha" in client.get(f"/me/{asha.token}").text                              # her own first name, on her own page


def test_reseller_wallet_and_opening_profiles(client, db):
    r = client.post("/partners", data={"brand_name": "Sharma Matches", "contact_name": "R Sharma", "whatsapp": "9811111111",
                                       "email": "sharma@example.com", "city": "Ludhiana", "password": "partner-password"},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/partner"
    for path in ("", "/brand", "/plans", "/clients", "/clients/new", "/network", "/wallet", "/sales"):
        assert client.get("/partner" + path).status_code == 200, path
    assert client.get("/admin", follow_redirects=False).status_code == 303          # a partner is not an admin
    client.post("/partner/brand", data={"brand_name": "Sharma Matches", "tagline": "Families first.", "logo_text": "sm",
                                        "color_primary": "#124E66", "color_accent": "#F2B705"})
    client.post("/partner/plans", data={"price_monthly": "3000", "active_monthly": "1", "price_per_match": "15000"})
    partner = db.query(Partner).filter(Partner.slug == "sharma-matches").one()
    asha = db.query(Profile).filter(Profile.full_name == "Asha Verma").one()

    # a client of the partner, added through the partner's own form
    data = {**ROHAN, "full_name": "Karan Sharma", "whatsapp": "9822222222", "consent": "1"}
    assert client.post("/partner/clients/new", data=data, follow_redirects=False).status_code == 303
    karan = db.query(Profile).filter(Profile.full_name == "Karan Sharma").one()
    assert karan.partner_id == partner.id and karan.source == "partner"

    # the network shows VOW's people without names; opening one needs approval and money
    page = client.get(f"/partner/network?client={karan.id}").text
    assert "Woman" in page and "Asha" not in page and "Open for ₹50" in page
    assert client.get(f"/partner/network/{asha.id}").status_code == 404
    r = client.post(f"/partner/network/{asha.id}/open", follow_redirects=True)
    assert "once your page is approved" in r.text
    client.post("/logout")

    anon = TestClient(app)
    assert anon.get("/p/sharma-matches").status_code == 404                          # not live until approved
    client.post("/login", data={"email": "me@example.com", "password": "a-long-password"})
    client.post(f"/admin/partners/{partner.id}", data={"status": "active"})
    page = anon.get("/p/sharma-matches").text
    assert "Sharma Matches" in page and "#124E66" in page and "₹3,000" in page and "₹15,000" not in page
    assert "Sharma Matches" in anon.get("/", headers={"host": "sharma-matches.vowdating.ai"}).text   # subdomain route
    with anon:                                                                       # someone joining through the partner's link
        anon.get("/p/sharma-matches/start?new=1")
        for key, value in {**ROHAN, "full_name": "Dev Kapoor", "whatsapp": "9833333333"}.items():
            anon.post(f"/p/sharma-matches/start/{key}", data={key: value, "consent": "1"})
    assert db.query(Profile).filter(Profile.full_name == "Dev Kapoor").one().partner_id == partner.id
    client.post("/admin/payments", data={"plan_kind": "per_profile", "amount_inr": "500"})
    client.post("/logout")

    client.post("/login", data={"email": "sharma@example.com", "password": "partner-password"})
    r = client.post(f"/partner/network/{asha.id}/open", follow_redirects=True)
    assert "Your wallet is short" in r.text and db.query(Unlock).count() == 0        # prepaid: nothing in the wallet yet
    client.post("/logout")
    client.post("/login", data={"email": "me@example.com", "password": "a-long-password"})
    client.post("/admin/wallets", data={"partner_id": str(partner.id), "amount_inr": "120", "note": "UPI 1234"})
    client.post("/logout")
    client.post("/login", data={"email": "sharma@example.com", "password": "partner-password"})
    r = client.post(f"/partner/network/{asha.id}/open", follow_redirects=True)
    assert r.status_code == 200 and "Profile " + asha.code in r.text and "Asha" not in r.text and "/media/" in r.text
    assert wallet.balance(db, partner.id) == 70
    client.post(f"/partner/network/{asha.id}/open")                                  # opening it again is free
    assert wallet.balance(db, partner.id) == 70 and db.query(Unlock).count() == 1
    r = client.post(f"/partner/network/{asha.id}/intro", data={"client_id": str(karan.id)}, follow_redirects=True)
    assert "Request sent" in r.text
    assert db.query(IntroRequest).filter(IntroRequest.partner_id == partner.id, IntroRequest.requester_code == karan.code).count() == 1

    # the partner's own sales are theirs alone
    client.post("/partner/sales", data={"profile_code": karan.code, "plan_kind": "monthly", "amount_inr": "3000", "method": "UPI"})
    sale = db.query(Payment).filter(Payment.partner_id == partner.id).one()
    assert (sale.amount_inr, sale.platform_share_inr, sale.partner_share_inr) == (3000, 0, 3000)
    direct = db.query(Payment).filter(Payment.partner_id.is_(None)).one()
    assert (direct.platform_share_inr, direct.partner_share_inr) == (500, 0)
    client.post("/logout")


def test_engines_run_once_a_day(db):
    from app import jobs
    first = jobs.run_job("daily_picks")
    assert first is not None and first.ok and "picks for" in first.result
    assert jobs.run_job("daily_picks") is None                     # today's scheduled run already happened
    manual = jobs.run_job("freshness", manual=True)
    assert manual.ok and "paused" in manual.result
    assert "skipped" in jobs.run_job("photo_check").result         # no AI key in tests


def test_webhook_needs_the_token_and_stop_is_honoured(client, db):
    assert client.post("/webhooks/whatsapp/interakt", json={"x": 1}).status_code == 403
    assert client.post("/webhooks/whatsapp/unknown?token=hook-token", json={}).status_code == 404
    body = {"type": "message_received", "data": {"customer": {"phone_number": "9876543210"}, "message": {"message": "STOP"}}}
    assert client.post("/webhooks/whatsapp/interakt?token=hook-token", json=body).json() == {"ok": True}
    m = db.query(WhatsAppMessage).filter(WhatsAppMessage.direction == "in").one()
    assert m.number == "9876543210" and m.body == "STOP"
    asha = db.query(Profile).filter(Profile.full_name == "Asha Verma").one()
    assert asha.wa_opt_out is True
    assert whatsapp.send_event(db, "daily_picks", asha.whatsapp, ["Asha", "link"]).status == "skipped: they replied STOP"
