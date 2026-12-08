"""End-to-end checks through the real routes, in the order a new deployment is used."""
import io
import json

from fastapi.testclient import TestClient

from app.main import app
from app.models import IncomeDocument, Partner, Payment, Profile, WhatsAppMessage
from app.services import ledger, whatsapp

JOIN = {"full_name": "Asha Verma", "gender": "Woman", "looking_for": "A man", "whatsapp": "98765 43210",
        "dob": "1997-05-10", "current_city": "Patiala, Punjab", "work_field": "Tech", "designation": "Product manager",
        "annual_income_lpa": "24", "diet": "Vegetarian", "consent": "1", "show_on_map": "1"}
PDF = b"%PDF-1.4\n% a tiny stand-in for a salary slip\n"


def test_split_is_forty_sixty_and_adds_up():
    assert ledger.split(5000, 40) == (2000, 3000)
    for amount in (1, 99, 101, 12345, 999999):
        vow, partner = ledger.split(amount, 40)
        assert vow + partner == amount and abs(vow - amount * 0.4) <= 0.5
    assert ledger.split(5000, 40, has_partner=False) == (5000, 0)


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
    for path in ("/", "/join", "/services", "/partners", "/privacy", "/login", "/healthz"):
        assert client.get(path).status_code == 200, path
    assert client.get("/nope").status_code == 404
    assert client.get("/admin", follow_redirects=False).status_code == 303


def test_join_creates_a_private_profile_with_a_rounded_pin(client, db):
    files = {"doc_salary_slip": ("slip.pdf", io.BytesIO(PDF), "application/pdf")}
    r = client.post("/join", data={**JOIN, "pin_lat": "30.33987", "pin_lng": "76.38645"}, files=files)
    assert r.status_code == 200 and "profile code" in r.text
    p = db.query(Profile).filter(Profile.full_name == "Asha Verma").one()
    assert p.whatsapp == "919876543210" and p.status == "new" and p.income_status == "pending"
    assert (p.lat, p.lng) != (30.33987, 76.38645) and abs(p.lat - 30.34) < 0.03 and round(p.lat, 2) == p.lat
    assert db.query(IncomeDocument).filter(IncomeDocument.profile_id == p.id).count() == 1
    # nothing is sent while no provider is configured, but the attempt is logged
    assert db.query(WhatsAppMessage).filter(WhatsAppMessage.status.like("skipped%")).count() >= 1


def test_join_rejects_bad_input(client):
    r = client.post("/join", data={**JOIN, "full_name": "Too Young", "dob": "2012-01-01"})
    assert r.status_code == 422 and "at least 18" in r.text
    r = client.post("/join", data={**JOIN, "full_name": "Bad File"}, files={"doc_itr": ("x.exe", io.BytesIO(b"MZ..."), "application/pdf")})
    assert r.status_code == 422 and "not a PDF" in r.text
    r = client.post("/join", data={k: v for k, v in JOIN.items() if k != "consent"})
    assert r.status_code == 422


def test_admin_setup_review_and_public_pin(client, db):
    assert client.post("/setup", data={"email": "me@example.com", "password": "short"}).status_code == 422
    r = client.post("/setup", data={"email": "me@example.com", "password": "a-long-password"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/admin"
    assert client.get("/setup").status_code == 404                       # works once only
    for path in ("", "/profiles", "/income", "/intros", "/enquiries", "/vendors", "/partners", "/plans", "/payments",
                 "/matches", "/whatsapp"):
        assert client.get("/admin" + path).status_code == 200, path

    p = db.query(Profile).filter(Profile.full_name == "Asha Verma").one()
    assert not [x for x in client.get("/api/pins").json()["pins"] if x.get("code") == p.code]   # hidden until reviewed
    assert client.get(f"/admin/profiles/{p.id}").status_code == 200
    client.post(f"/admin/profiles/{p.id}", data={"status": "active", "show_on_map": "1", "income_status": "pending"})
    doc = db.query(IncomeDocument).filter(IncomeDocument.profile_id == p.id).one()
    assert client.get(f"/admin/docs/{doc.id}").content == PDF
    client.post(f"/admin/income/{doc.id}", data={"action": "approve"})
    pin = [x for x in client.get("/api/pins").json()["pins"] if x.get("code") == p.code][0]
    assert pin["verified"] is True and pin["field"] == "Tech" and pin["area"] == "Patiala"
    leaked = json.dumps(client.get("/api/pins").json())
    assert "Asha" not in leaked and "9876543210" not in leaked and "Product manager" not in leaked

    r = client.post(f"/intro/{p.code}", data={"name": "Rohan", "whatsapp": "9812345678"})
    assert r.status_code == 200 and "Request sent" in r.text
    assert client.post("/services", data={"service": "pandit_booking", "name": "Meera", "whatsapp": "9812345670"}).status_code == 200
    client.post("/admin/vendors", data={"name": "Test Pandit", "category": "pandit", "city": "Chandigarh"})
    assert any(x["t"] == "service" and x["name"] == "Test Pandit" for x in client.get("/api/pins").json()["pins"])
    client.post("/logout")


def test_partner_white_label_plans_and_split(client, db):
    r = client.post("/partners", data={"brand_name": "Sharma Matches", "contact_name": "R Sharma", "whatsapp": "9811111111",
                                       "email": "sharma@example.com", "city": "Ludhiana", "password": "partner-password"},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/partner"
    for path in ("", "/brand", "/plans", "/clients", "/clients/new", "/payments"):
        assert client.get("/partner" + path).status_code == 200, path
    assert client.get("/admin", follow_redirects=False).status_code == 303          # a partner is not an admin
    client.post("/partner/brand", data={"brand_name": "Sharma Matches", "tagline": "Families first.", "logo_text": "sm",
                                        "color_primary": "#124E66", "color_accent": "#F2B705"})
    client.post("/partner/plans", data={"price_monthly": "3000", "active_monthly": "1", "price_per_match": "15000"})
    r = client.post("/partner/payments", data={"plan_kind": "monthly", "amount_inr": "3000"}, follow_redirects=True)
    assert "once your page is approved" in r.text
    r = client.post("/partner/clients/new", data={**JOIN, "full_name": "Karan Sharma", "gender": "Man", "looking_for": "A woman",
                                                  "dob": "1995-03-02", "whatsapp": "9822222222", "current_city": "Ludhiana"},
                    follow_redirects=False)
    assert r.status_code == 303
    karan = db.query(Profile).filter(Profile.full_name == "Karan Sharma").one()
    partner = db.query(Partner).filter(Partner.slug == "sharma-matches").one()
    assert karan.partner_id == partner.id and karan.source == "partner"
    client.post("/logout")

    anon = TestClient(app)
    assert anon.get("/p/sharma-matches").status_code == 404                          # not live until approved
    client.post("/login", data={"email": "me@example.com", "password": "a-long-password"})
    client.post(f"/admin/partners/{partner.id}", data={"status": "active"})
    page = anon.get("/p/sharma-matches").text
    assert "Sharma Matches" in page and "#124E66" in page and "₹3,000" in page and "₹15,000" not in page
    assert anon.get("/p/sharma-matches/join").status_code == 200
    assert "Sharma Matches" in anon.get("/", headers={"host": "sharma-matches.vowdating.ai"}).text   # subdomain route

    client.post("/admin/payments", data={"partner_id": str(partner.id), "profile_code": karan.code, "plan_kind": "monthly",
                                         "amount_inr": "3000", "method": "UPI"})
    client.post("/admin/payments", data={"partner_id": "", "plan_kind": "per_profile", "amount_inr": "500"})
    sale = db.query(Payment).filter(Payment.partner_id == partner.id).one()
    assert (sale.platform_share_inr, sale.partner_share_inr, sale.settled) == (1200, 1800, False)
    direct = db.query(Payment).filter(Payment.partner_id.is_(None)).one()
    assert (direct.platform_share_inr, direct.partner_share_inr, direct.settled) == (500, 0, True)

    r = client.post("/admin/matches/run", data={"top": "3"}, follow_redirects=True)
    assert r.status_code == 200
    client.post("/logout")


def test_webhook_needs_the_token(client, db):
    assert client.post("/webhooks/whatsapp/interakt", json={"x": 1}).status_code == 403
    assert client.post("/webhooks/whatsapp/unknown?token=hook-token", json={}).status_code == 404
    body = {"type": "message_received", "data": {"customer": {"phone_number": "9876543210"}, "message": {"message": "Hi"}}}
    assert client.post("/webhooks/whatsapp/interakt?token=hook-token", json=body).json() == {"ok": True}
    m = db.query(WhatsAppMessage).filter(WhatsAppMessage.direction == "in").one()
    assert m.number == "9876543210" and m.body == "Hi"
