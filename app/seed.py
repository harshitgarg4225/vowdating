"""Start-up data: VOW's own plan rows, and optional demo pins so the map is not empty.

Demo rows are made up, flagged is_demo, labelled "Demo" wherever they show, and removed
in one click from the admin dashboard (or by unsetting SEED_DEMO before the first start).
"""
from datetime import date

from . import geo
from .choices import PLAN_KINDS
from .config import settings
from .models import Partner, Plan, Profile, Setting, Vendor, now
from .onboarding import SAMPLE_ABOUT


def ensure_plans(db, partner_id=None):
    """Every seller (VOW or a partner) has one row per plan type; unpriced and off until they set it."""
    q = db.query(Plan.kind)
    q = q.filter(Plan.partner_id == partner_id) if partner_id else q.filter(Plan.partner_id.is_(None))
    have = {k for (k,) in q}
    for kind, _ in PLAN_KINDS:
        if kind not in have:
            db.add(Plan(partner_id=partner_id, kind=kind, price_inr=None, active=False))
    db.commit()
    if not partner_id and not db.get(Setting, "pack_price_set"):
        # VOW sells "the next 5 for ₹500" from the first day. Done once: after that the price is whatever you set under Plans,
        # and clearing it there takes the pack off sale for good.
        pack = db.query(Plan).filter(Plan.partner_id.is_(None), Plan.kind == "per_profile").first()
        if pack and pack.price_inr is None:
            pack.price_inr, pack.active = max(1, settings.pack_price_inr // max(1, settings.pack_size)), True
        db.add(Setting(key="pack_price_set", value="1"))
        db.commit()


DEMO_SINGLES = [  # gender, birth year, city, field, education, diet, verified
    ("Woman", 1998, "Chandigarh", "Tech", "Masters", "Vegetarian", True),
    ("Man", 1996, "Patiala", "Business owner", "Bachelors", "Eggetarian", True),
    ("Woman", 1997, "Ludhiana", "Healthcare", "Professional (CA, CS, MBBS, LLB)", "Vegetarian", False),
    ("Man", 1995, "Gurugram", "Finance", "Masters", "Non-vegetarian", True),
    ("Woman", 1999, "Delhi", "Law", "Professional (CA, CS, MBBS, LLB)", "Eggetarian", True),
    ("Man", 1994, "Jaipur", "Government", "Masters", "Vegetarian", False),
    ("Woman", 1996, "Mumbai", "Creative", "Bachelors", "Non-vegetarian", True),
    ("Man", 1997, "Pune", "Engineering", "Bachelors", "Vegetarian", True),
    ("Woman", 1995, "Bengaluru", "Tech", "Masters", "Eggetarian", True),
    ("Man", 1993, "Hyderabad", "Healthcare", "Doctorate", "Non-vegetarian", False),
    ("Woman", 1998, "Lucknow", "Education", "Masters", "Vegetarian", False),
    ("Man", 1996, "Indore", "Sales and marketing", "Masters", "Vegetarian", True),
    ("Woman", 1997, "Amritsar", "Finance", "Professional (CA, CS, MBBS, LLB)", "Vegetarian", True),
    ("Man", 1995, "Mohali", "Tech", "Bachelors", "Eggetarian", False),
]
DEMO_VENDORS = [  # name, category, city, about, price from
    ("Sample Pandit Service", "pandit", "Chandigarh", "Vedic ceremonies explained in Hindi and Punjabi.", 11000),
    ("Sample Phera Ensemble", "musical_pheras", "Delhi", "Vocalist, flute and tabla through the pheras.", 45000),
    ("Sample Sufi Collective", "sufi", "Jaipur", "Six-piece qawwali group for sangeet nights.", 80000),
    ("Sample Live Singer", "live_singer", "Mumbai", "Bollywood and ghazal sets with a three-piece band.", 60000),
    ("Sample Kundli Desk", "kundli", "Patiala", "Guna milan report with a call to walk you through it.", 1100),
    ("Sample Pandit Service South", "pandit", "Bengaluru", "Ceremonies in Kannada, Telugu and Hindi.", 15000),
    ("Sample Sufi Night", "sufi", "Ludhiana", "Sufi and folk set for mehfil evenings.", 55000),
]


def seed_demo(db):
    if db.query(Profile).filter(Profile.is_demo.is_(True)).count() or db.query(Vendor).filter(Vendor.is_demo.is_(True)).count():
        return 0
    for i, (gender, year, city, field, edu, diet, verified) in enumerate(DEMO_SINGLES, 1):
        lat, lng = geo.pin_for(city, salt=f"demo{i}")
        db.add(Profile(full_name=f"Demo profile {i:02d}", gender=gender,
                       looking_for="A man" if gender == "Woman" else "A woman",
                       dob=date(year, (i % 12) + 1, 10), current_city=city, work_field=field, education_degree=edu,
                       diet=diet, marital_status="Never married", time_to_settle="4-8 months", language="Hindi, English",
                       height_cm=158 + (i * 3) % 14 if gender == "Woman" else 170 + (i * 3) % 16,
                       smoke="No", drink="Occasionally" if i % 3 else "No", relocation="Open to relocate",
                       kundli_matters="No" if i % 2 else "Yes", manglik="No", family_type="Nuclear",
                       about=SAMPLE_ABOUT,
                       lat=lat, lng=lng, show_on_map=True, status="active",
                       income_status="verified" if verified else "unverified",
                       consent_at=now(), is_demo=True, source="web"))
    for i, (name, cat, city, about, price) in enumerate(DEMO_VENDORS, 1):
        lat, lng = geo.pin_for(city, salt=f"vendor{i}")
        db.add(Vendor(name=name, category=cat, city=city, about=about, price_from_inr=price,
                      lat=lat, lng=lng, active=True, is_demo=True))
    db.commit()
    return len(DEMO_SINGLES) + len(DEMO_VENDORS)


def clear_demo(db):
    n = db.query(Profile).filter(Profile.is_demo.is_(True)).delete() + db.query(Vendor).filter(Vendor.is_demo.is_(True)).delete()
    db.commit()
    return n


def ensure_partner_plans(db):
    for (pid,) in db.query(Partner.id):
        ensure_plans(db, pid)
