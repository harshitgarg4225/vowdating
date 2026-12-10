"""Database tables.

Profiles belong to the network; a partner (middleman) only owns the relationship
with the client, so `partner_id` on a profile says who brought them in.
"""
import secrets
from datetime import date, datetime, timezone

from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from .db import Base


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def new_code():
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(8))


def new_token():
    return secrets.token_urlsafe(24)


def S(n=160):
    return Column(String(n), default="")


class Partner(Base):
    """A middleman who runs VOW under their own brand."""
    __tablename__ = "partners"
    id = Column(Integer, primary_key=True)
    slug = Column(String(40), unique=True, nullable=False, index=True)
    brand_name = Column(String(80), nullable=False)
    tagline = S(160)
    logo_text = S(4)
    color_primary = Column(String(7), default="#70A1A6")
    color_accent = Column(String(7), default="#9BBBA7")
    contact_name = S(80)
    whatsapp = S(20)
    email = S(120)
    city = S(80)
    custom_domain = Column(String(120), unique=True, nullable=True)
    status = Column(String(12), default="pending")        # pending | active | suspended
    credit_limit_inr = Column(Integer, default=0)         # how far the wallet may go below zero
    upi_id = S(80)                                        # where their clients pay them; shown on the client's plan page
    created_at = Column(DateTime, default=now)
    plans = relationship("Plan", back_populates="partner", cascade="all, delete-orphan")


class Plan(Base):
    """A price. partner_id NULL means VOW's own plan."""
    __tablename__ = "plans"
    id = Column(Integer, primary_key=True)
    partner_id = Column(Integer, ForeignKey("partners.id"), nullable=True, index=True)
    kind = Column(String(20), nullable=False)             # per_profile | monthly | half_yearly | yearly | per_match
    price_inr = Column(Integer, nullable=True)            # NULL = not priced yet
    active = Column(Boolean, default=False)
    blurb = S(160)
    partner = relationship("Partner", back_populates="plans")


class User(Base):
    """Dashboard login. role is admin (you) or partner (a middleman)."""
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    email = Column(String(120), unique=True, nullable=False, index=True)
    password_hash = Column(String(200), nullable=False)
    role = Column(String(10), nullable=False)             # admin | partner
    partner_id = Column(Integer, ForeignKey("partners.id"), nullable=True)
    google_sub = S(40)                                    # set when they connect Google while logged in (services/google.py)
    created_at = Column(DateTime, default=now)
    partner = relationship("Partner")


class Profile(Base):
    __tablename__ = "profiles"
    id = Column(Integer, primary_key=True)
    code = Column(String(8), unique=True, default=new_code, index=True)   # public, anonymous id
    partner_id = Column(Integer, ForeignKey("partners.id"), nullable=True, index=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    source = Column(String(10), default="web")            # web | partner

    # about
    full_name = S(120); gender = S(12); looking_for = S(12); whatsapp = S(20); email = S(120)
    dob = Column(Date, nullable=True)
    # primary details
    current_city = S(80); religion = S(40); caste = S(60)
    height_cm = Column(Integer, nullable=True)
    time_to_settle = S(30); diet = S(30); smoke = S(20); drink = S(20)
    staying_after_marriage = S(30); relocation = S(40); marital_status = S(30)
    annual_income_lpa = Column(Float, nullable=True)
    hometown = S(80); birth_place = S(80); birth_time = S(20); open_to_meet = S(30)
    # professional details
    work_field = S(40); college = S(120); designation = S(120); education_degree = S(60); company = S(120)
    own_home = S(5); own_car = S(5)
    # family details
    father_occupation = S(80); mother_occupation = S(80)
    brothers = Column(Integer, nullable=True); sisters = Column(Integer, nullable=True)
    language = S(60); family_home_city = S(80); living_with_parents = S(5); family_type = S(20)
    kundli_matters = S(5); manglik = S(15)
    about = Column(Text, default="")

    # what they want: up to three criteria (JSON list) and, or instead, one thing in their own words
    pref_criteria = Column(Text, default="")
    pref_unique = Column(Text, default="")
    pref_unique_rules = Column(Text, default="")         # the wish read into plain rules, once (agents/wish.py)

    # private link (/me/<token>) that works as the member's login
    token = Column(String(40), default=new_token, index=True)
    referred_by = S(8)                                    # code of the member who invited them
    last_seen_at = Column(DateTime, nullable=True)
    last_nudge_at = Column(DateTime, nullable=True)
    picks_told_at = Column(DateTime, nullable=True)      # when the morning "someone new to see" message last went out
    lang = S(5)                                          # the language they read and are written to in (app/i18n.py)
    wa_opt_out = Column(Boolean, default=False)           # replied STOP
    wa_fails = Column(Integer, default=0)                 # sends in a row that failed
    wa_unreachable = Column(Boolean, default=False)       # three failures: stop messaging and stop showing them
    paused_from = S(10)                                   # status before a pause, so "still looking" restores it
    pref_regions = Column(Text, default="")               # up to three circles on the map: [{"lat","lng","km"}]
    # how many profiles they may be shown (app/membership.py): free ones, plus these
    plan_kind = S(20)                                     # monthly | half_yearly | yearly while a paid plan runs
    plan_until = Column(Date, nullable=True)              # last day of that plan
    extra_profiles = Column(Integer, default=0)           # bought as a pack, or given by the team
    friends_seen = Column(Integer, default=0)             # friends who finished joining that we have already told them about
    google_sub = S(40)                                    # set when they join through Google or connect it from their own page
    link_asked_at = Column(DateTime, nullable=True)       # they asked for their link again and it could not be sent by itself
    delete_asked_at = Column(DateTime, nullable=True)     # they asked to be deleted: hidden at once, erased by a person
    # how far their matchmaker lets the profile go (app/visible.py): "" or photos | details | none. Empty in every row made
    # before the choice existed, and for people who joined on their own: shown to everyone who fits, with photos
    publish = S(10)

    # map pin: stored already rounded, never the exact spot
    lat = Column(Float, nullable=True); lng = Column(Float, nullable=True)
    show_on_map = Column(Boolean, default=True)

    status = Column(String(10), default="new")            # new | active | paused | deleted (emptied by services/erase.py)
    income_status = Column(String(12), default="unverified")   # unverified | pending | verified | rejected
    consent_at = Column(DateTime, nullable=True)
    is_demo = Column(Boolean, default=False)
    created_at = Column(DateTime, default=now)

    partner = relationship("Partner")
    documents = relationship("IncomeDocument", back_populates="profile", cascade="all, delete-orphan")
    answers = relationship("Answer", cascade="all, delete-orphan", order_by="Answer.id")
    photos = relationship("Photo", back_populates="profile", cascade="all, delete-orphan", order_by="Photo.position")

    @property
    def first_name(self):
        """What to call them in a message. Never fails, whatever the name field holds."""
        return ((self.full_name or "").split() or ["there"])[0]

    @property
    def age(self):
        if not self.dob:
            return None
        t = date.today()
        return t.year - self.dob.year - ((t.month, t.day) < (self.dob.month, self.dob.day))


class IncomeDocument(Base):
    """Offer letter, salary slip or ITR uploaded as proof of income."""
    __tablename__ = "income_documents"
    id = Column(Integer, primary_key=True)
    profile_id = Column(Integer, ForeignKey("profiles.id"), nullable=False, index=True)
    kind = Column(String(20), nullable=False)             # offer_letter | salary_slip | itr | other
    filename = S(200)
    stored_path = Column(String(400), nullable=False)
    content_type = S(80)
    size = Column(Integer, default=0)
    status = Column(String(10), default="pending")        # pending | approved | rejected
    ai_summary = Column(Text, default="")                 # JSON written by agents/income_verifier.py
    reviewer_note = S(300)
    created_at = Column(DateTime, default=now)
    reviewed_at = Column(DateTime, nullable=True)
    profile = relationship("Profile", back_populates="documents")


class Biodata(Base):
    """A biodata file a partner uploaded (PDF, Word or a photo of a printout). agents/biodata.py reads it;
    when the essentials are all there it becomes a profile, otherwise the partner fills in what is missing."""
    __tablename__ = "biodatas"
    id = Column(Integer, primary_key=True)
    partner_id = Column(Integer, ForeignKey("partners.id"), nullable=False, index=True)
    uploaded_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    filename = S(200)
    stored_path = Column(String(400), nullable=False)
    content_type = S(80)
    size = Column(Integer, default=0)
    day = Column(Date, nullable=False, index=True)        # India date of the upload, for the daily limit
    status = Column(String(10), default="queued")         # queued | needs | created | duplicate | failed
    read_by = S(10)                                       # rules | claude | "" (could not be read by machine)
    fields = Column(Text, default="")                     # JSON: what was read off the file, already cleaned
    missing = S(120)                                      # essentials still needed, comma separated
    note = S(300)                                         # a line for the partner
    publish = S(10)                                       # what the partner chose for this upload; the profile starts with it
    profile_id = Column(Integer, ForeignKey("profiles.id"), nullable=True)
    created_at = Column(DateTime, default=now)
    profile = relationship("Profile")
    partner = relationship("Partner")


class Vendor(Base):
    """A wedding service shown as a pin: pandit, singer, sufi group and so on."""
    __tablename__ = "vendors"
    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    category = Column(String(20), nullable=False)
    city = S(80)
    lat = Column(Float, nullable=True); lng = Column(Float, nullable=True)
    about = S(300)
    price_from_inr = Column(Integer, nullable=True)
    phone = S(20)                                         # private; never sent to the browser
    active = Column(Boolean, default=True)
    is_demo = Column(Boolean, default=False)
    created_at = Column(DateTime, default=now)


class VasEnquiry(Base):
    __tablename__ = "vas_enquiries"
    id = Column(Integer, primary_key=True)
    service = Column(String(30), nullable=False)
    vendor_id = Column(Integer, ForeignKey("vendors.id"), nullable=True)
    partner_id = Column(Integer, ForeignKey("partners.id"), nullable=True)
    name = S(120); whatsapp = S(20); city = S(80); event_date = S(20)
    details = Column(Text, default="")
    status = Column(String(12), default="new")            # new | contacted | quoted | booked | done | closed (app/vas.py)
    created_at = Column(DateTime, default=now)
    # who asked, when it was a member; who it is about; what they tapped; and the price the team sent back
    profile_id = Column(Integer, ForeignKey("profiles.id"), nullable=True, index=True)
    about_id = Column(Integer, ForeignKey("profiles.id"), nullable=True)
    options = Column(Text, default="")                    # JSON {question: answer}
    event_when = S(30)                                    # "In 1 to 3 months" and the like, when there is no exact date
    quote_inr = Column(Integer, nullable=True)
    quote_note = S(300)
    reference = S(80)                                     # the payer's UPI reference, typed by them
    payment_id = Column(Integer, ForeignKey("payments.id"), nullable=True)
    told = S(12)                                          # the last status the member was told about on their page
    decided_at = Column(DateTime, nullable=True)
    vendor = relationship("Vendor")
    profile = relationship("Profile", foreign_keys=[profile_id])
    about = relationship("Profile", foreign_keys=[about_id])


BOTH_SAID_YES = "Both said interested."        # the note on an introduction that two yeses made (routes/member.py)


class IntroRequest(Base):
    """Someone tapped a pin and asked to be introduced, a broker asked for a client, or two members both said yes."""
    __tablename__ = "intro_requests"
    id = Column(Integer, primary_key=True)
    profile_id = Column(Integer, ForeignKey("profiles.id"), nullable=False, index=True)
    partner_id = Column(Integer, ForeignKey("partners.id"), nullable=True)
    requester_name = S(120); requester_whatsapp = S(20); requester_code = S(8)
    message = Column(Text, default="")
    status = Column(String(12), default="new")            # new | approved | declined | connected
    # partner_id above is the partner who looks after the person asked for (NULL = VOW). When one broker asks
    # on behalf of a client, this is the broker who asked; when two members both said yes, it is the matchmaker of
    # the one whose yes came second, so both matchmakers find the match under Introductions.
    from_partner_id = Column(Integer, ForeignKey("partners.id"), nullable=True, index=True)
    created_at = Column(DateTime, default=now)
    profile = relationship("Profile")


class Match(Base):
    """A pairing suggested by agents/matchmaker.py, for a human to review."""
    __tablename__ = "matches"
    id = Column(Integer, primary_key=True)
    a_id = Column(Integer, ForeignKey("profiles.id"), nullable=False, index=True)
    b_id = Column(Integer, ForeignKey("profiles.id"), nullable=False, index=True)
    score = Column(Integer, default=0)
    note = Column(Text, default="")
    status = Column(String(12), default="proposed")       # proposed | sent | accepted | declined
    created_at = Column(DateTime, default=now)
    a = relationship("Profile", foreign_keys=[a_id])
    b = relationship("Profile", foreign_keys=[b_id])


class Payment(Base):
    """A payment someone collected, with the split fixed at the time it was recorded."""
    __tablename__ = "payments"
    id = Column(Integer, primary_key=True)
    partner_id = Column(Integer, ForeignKey("partners.id"), nullable=True, index=True)
    profile_id = Column(Integer, ForeignKey("profiles.id"), nullable=True)
    plan_kind = Column(String(20), nullable=False)
    amount_inr = Column(Integer, nullable=False)
    share_pct = Column(Integer, nullable=False)           # VOW's share in percent
    platform_share_inr = Column(Integer, nullable=False)
    partner_share_inr = Column(Integer, nullable=False)
    method = S(20); reference = S(80); note = S(200)
    recorded_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    settled = Column(Boolean, default=False)              # VOW's share received from the partner
    # a sale shared with another broker (their client was the other side): their part comes out of the
    # partner's share, is paid to VOW along with VOW's share, and VOW credits it to their wallet
    co_partner_id = Column(Integer, ForeignKey("partners.id"), nullable=True)
    co_share_inr = Column(Integer, default=0)
    created_at = Column(DateTime, default=now)
    partner = relationship("Partner", foreign_keys=[partner_id])
    co_partner = relationship("Partner", foreign_keys=[co_partner_id])
    profile = relationship("Profile")


class WhatsAppMessage(Base):
    __tablename__ = "whatsapp_messages"
    id = Column(Integer, primary_key=True)
    direction = Column(String(3), default="out")          # out | in
    provider = S(20); number = S(20); template = S(80)
    body = Column(Text, default="")
    status = S(40); provider_id = S(120)
    raw = Column(Text, default="")
    created_at = Column(DateTime, default=now)


class Photo(Base):
    """One of up to four profile photos. Two files on disk: <path>_full.jpg and <path>_card.jpg."""
    __tablename__ = "photos"
    id = Column(Integer, primary_key=True)
    profile_id = Column(Integer, ForeignKey("profiles.id"), nullable=False, index=True)
    position = Column(Integer, default=0)
    path = Column(String(400), nullable=False)
    width = Column(Integer, default=0); height = Column(Integer, default=0)
    sharpness = Column(Float, default=0)
    flag = S(160)                                         # why a person should look at it; empty = fine
    ai_checked = Column(Boolean, default=False)
    created_at = Column(DateTime, default=now)
    profile = relationship("Profile", back_populates="photos")


class Pick(Base):
    """A profile recommended to a member on a given day, and what they did with it."""
    __tablename__ = "picks"
    __table_args__ = (UniqueConstraint("viewer_id", "candidate_id"),)
    id = Column(Integer, primary_key=True)
    viewer_id = Column(Integer, ForeignKey("profiles.id"), nullable=False, index=True)
    candidate_id = Column(Integer, ForeignKey("profiles.id"), nullable=False, index=True)
    day = Column(Date, nullable=False, index=True)
    score = Column(Integer, default=0)
    reasons = Column(Text, default="")
    action = Column(String(12), default="")               # "" | interested | pass
    source = Column(String(8), default="pick")            # pick (the daily five) | scroll | map (opened from a pin)
    acted_at = Column(DateTime, nullable=True)
    matched_told = Column(Boolean, default=False)         # they said yes too, and this member has been told so on a page
    viewer = relationship("Profile", foreign_keys=[viewer_id])
    candidate = relationship("Profile", foreign_keys=[candidate_id])


class PlanRequest(Base):
    """A member asked for a paid plan. Whoever sells to them (VOW, or their partner) marks it paid,
    which records the sale and starts the plan."""
    __tablename__ = "plan_requests"
    id = Column(Integer, primary_key=True)
    profile_id = Column(Integer, ForeignKey("profiles.id"), nullable=False, index=True)
    partner_id = Column(Integer, ForeignKey("partners.id"), nullable=True, index=True)    # the seller; NULL = VOW
    plan_kind = Column(String(20), nullable=False)
    quantity = Column(Integer, default=1)                 # profiles in the pack, for per_profile
    amount_inr = Column(Integer, nullable=False)          # the price shown to them when they asked
    reference = S(80)                                     # the UPI reference they typed, if any
    status = Column(String(10), default="new")            # new | paid | cancelled
    payment_id = Column(Integer, ForeignKey("payments.id"), nullable=True)
    told = Column(Boolean, default=False)                 # the member has seen "your plan is on"
    created_at = Column(DateTime, default=now)
    decided_at = Column(DateTime, nullable=True)
    profile = relationship("Profile")
    partner = relationship("Partner")


class Unlock(Base):
    """A partner paid to open one profile from the network. When the profile is another broker's client,
    part of the price went to that broker's wallet."""
    __tablename__ = "unlocks"
    __table_args__ = (UniqueConstraint("partner_id", "profile_id"),)
    id = Column(Integer, primary_key=True)
    partner_id = Column(Integer, ForeignKey("partners.id"), nullable=False, index=True)
    profile_id = Column(Integer, ForeignKey("profiles.id"), nullable=False)
    price_inr = Column(Integer, nullable=False)
    owner_partner_id = Column(Integer, ForeignKey("partners.id"), nullable=True)      # the client's own broker, if any
    owner_share_inr = Column(Integer, default=0)
    created_at = Column(DateTime, default=now)
    profile = relationship("Profile")


class WalletTopup(Base):
    """A partner says they have paid VOW to fill their wallet. A person at VOW checks the money arrived and
    confirms it, which adds the wallet entry; nothing reaches the wallet on the partner's word alone."""
    __tablename__ = "wallet_topups"
    id = Column(Integer, primary_key=True)
    partner_id = Column(Integer, ForeignKey("partners.id"), nullable=False, index=True)
    amount_inr = Column(Integer, nullable=False)
    reference = S(80)
    status = Column(String(10), default="new")            # new | confirmed | dropped
    created_at = Column(DateTime, default=now)
    decided_at = Column(DateTime, nullable=True)
    partner = relationship("Partner")


class WalletEntry(Base):
    """Money in and out of a partner's wallet with VOW. Positive = they paid in; negative = a charge."""
    __tablename__ = "wallet_entries"
    id = Column(Integer, primary_key=True)
    partner_id = Column(Integer, ForeignKey("partners.id"), nullable=False, index=True)
    kind = Column(String(10), nullable=False)             # topup | unlock | adjust | earn (from another broker) | payout
    amount_inr = Column(Integer, nullable=False)
    profile_id = Column(Integer, ForeignKey("profiles.id"), nullable=True)
    note = S(200)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=now)
    partner = relationship("Partner")
    profile = relationship("Profile")


class JobRun(Base):
    """One run of a background engine (see app/jobs.py)."""
    __tablename__ = "job_runs"
    __table_args__ = (UniqueConstraint("job", "day"),)
    id = Column(Integer, primary_key=True)
    job = Column(String(40), nullable=False, index=True)
    day = Column(String(30), nullable=False)              # IST date, or date + time for a manual run
    started_at = Column(DateTime, default=now)
    finished_at = Column(DateTime, nullable=True)
    ok = Column(Boolean, default=True)
    result = Column(Text, default="")


class Setting(Base):
    """A number you can change from the dashboard (prices, shares, free limits)."""
    __tablename__ = "settings"
    key = Column(String(40), primary_key=True)
    value = Column(String(200), nullable=False)


class Answer(Base):
    """A member's answer to one question of the day."""
    __tablename__ = "answers"
    __table_args__ = (UniqueConstraint("profile_id", "qkey"),)
    id = Column(Integer, primary_key=True)
    profile_id = Column(Integer, ForeignKey("profiles.id"), nullable=False, index=True)
    qkey = Column(String(30), nullable=False, index=True)
    choice = Column(String(80), nullable=False)
    day = Column(Date, nullable=False)


class Event(Base):
    """How many times something happened on a day. The funnel on the Growth page is built from these."""
    __tablename__ = "events"
    __table_args__ = (UniqueConstraint("day", "name"),)
    id = Column(Integer, primary_key=True)
    day = Column(Date, nullable=False, index=True)
    name = Column(String(40), nullable=False)
    count = Column(Integer, default=0)


class Experiment(Base):
    """One growth idea and how it went. The growth agent reads all of these before proposing the next."""
    __tablename__ = "experiments"
    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    hypothesis = Column(Text, default="")
    metric = S(80)
    status = Column(String(10), default="proposed")       # proposed | running | won | lost | dropped
    result = Column(Text, default="")
    source = Column(String(6), default="you")             # you | agent
    created_at = Column(DateTime, default=now)


class Note(Base):
    """Shared memory, filed by department. Agents read their own department's notes before acting."""
    __tablename__ = "notes"
    id = Column(Integer, primary_key=True)
    dept = Column(String(20), nullable=False, index=True)
    kind = Column(String(10), default="rule")             # rule | lesson | mistake | decision
    text = Column(Text, nullable=False)
    created_at = Column(DateTime, default=now)


class Report(Base):
    """A member told us something is wrong with a profile they were shown. The two are never shown to each other again."""
    __tablename__ = "reports"
    id = Column(Integer, primary_key=True)
    reporter_id = Column(Integer, ForeignKey("profiles.id"), nullable=False, index=True)
    profile_id = Column(Integer, ForeignKey("profiles.id"), nullable=False, index=True)
    reason = S(40)
    note = Column(Text, default="")
    status = Column(String(12), default="new")            # new | actioned | dismissed
    created_at = Column(DateTime, default=now)
    decided_at = Column(DateTime, nullable=True)
    reporter = relationship("Profile", foreign_keys=[reporter_id])
    profile = relationship("Profile", foreign_keys=[profile_id])


class ErrorLog(Base):
    """A page that failed unexpectedly, kept so it can be seen on the Engines page without reading server logs."""
    __tablename__ = "error_logs"
    id = Column(Integer, primary_key=True)
    method = S(8); path = S(200); kind = S(80); detail = S(300)
    created_at = Column(DateTime, default=now)


class AiCall(Base):
    """One call an agent made to the Claude API: who made it, what it used and what that cost (agents/llm.py)."""
    __tablename__ = "ai_calls"
    id = Column(Integer, primary_key=True)
    day = Column(Date, nullable=False, index=True)        # India date, for the daily limit
    job = Column(String(20), nullable=False, index=True)  # which agent: wish | photo | income | biodata | reply | match | growth
    model = S(40)
    tokens_in = Column(Integer, default=0); tokens_out = Column(Integer, default=0)
    cost_inr = Column(Float, default=0)
    ok = Column(Boolean, default=True)
    note = S(120)
    created_at = Column(DateTime, default=now)
