"""Daily picks engine. A script from end to end: no model is called when picks are made.

Each day a member opens their page they get PICKS_PER_DAY (5) profiles they have not seen before, ranked by:
  - their own top criteria: +30 for each one met, -30 for each one missed
  - their wish in their own words, read once into plain rules by agents/wish.py
  - general fit from the matchmaker rules (age gap, city, diet, habits, timeline, language)
  - a boost for someone who already said they are interested in this member, which is how
    one person's "interested" turns into a two-sided match
  - same answers to the question of the day, and how recently the person was around
  - small boosts for photos and a verified income
Nobody outside the member's map regions is shown, nobody whose WhatsApp number has gone dead, and nobody whose
matchmaker keeps them off the app (app/visible.py). Someone whose matchmaker holds their photos back is shown among a
member's free profiles, which show details only anyway, and to a member on a plan, who sees everyone; they are not put
in a place the member paid for or a friend's joining opened, because those come with photos. The one way round both
rules is the person's own yes: someone who said yes to this member is in the running whatever was chosen for them, so
the member can answer.

Picks are made when the member opens their page, not for everyone every morning. So nobody's free profiles are
spent on a morning they never saw, and the morning run stays light however many members there are: it only tells
people that there is someone new to see. How often it tells them depends on how recently they came (TELL_EVERY),
because every WhatsApp message costs money and a daily message to someone who stopped opening them is noise.

To keep one member's ranking quick at any size, at most POOL people are ranked: the ones around most recently who
are inside the member's circles, plus anyone who has already said yes to them.

The scroll (scroll_more) and the map (open_one) use the same ranking. All three draw on one allowance
(app/membership.py): FREE_SCROLL profiles in all, SCROLL_PER_REFERRAL more for each friend who joins through
the member's link and adds a photo, and no limit while a paid plan runs.

    python -m agents.recommender              # tell everyone who has someone new to see
    python -m agents.recommender --quiet      # count them, send nothing
"""
import argparse
from datetime import datetime, timedelta, timezone

from sqlalchemy import func
from sqlalchemy.orm import selectinload

from app import daily, membership, prefs, visible, why
from app.config import settings
from app.db import SessionLocal
from app.models import Pick, Profile, Report, now
from app.services import rates, whatsapp

from . import matchmaker, wish

IST = timezone(timedelta(hours=5, minutes=30))
POOL = 400               # the most people ranked for one member at a time
ASKS = {"Man": "A man", "Woman": "A woman"}          # what someone looking for this member said they are looking for
# how often the morning message goes out: (they opened their page within this many days, tell them every this many days)
TELL_EVERY = [(3, 1), (14, 3), (45, 7)]


def today():
    return datetime.now(IST).date()


def fits(viewer, cand) -> bool:
    w = matchmaker.WANTS
    return viewer.id != cand.id and w.get(viewer.looking_for) == cand.gender and w.get(cand.looking_for) == viewer.gender


def rate(viewer, cand, liked_me, rules=()):
    """-> (points, reasons) for showing `cand` to `viewer`. The reasons are facts, packed by app/why.py, which also
    says them in the reader's language when the card is drawn. `rules` is the viewer's wish (agents/wish.py)."""
    base, general = matchmaker.score(viewer, cand)
    pts, met, missed = base // 2, [], []
    for c in prefs.load(viewer):
        if prefs.is_set(c):
            ok = prefs.check(c, viewer, cand)
            if ok is True:
                pts += 30
                met.append(c)
            elif ok is False:
                pts -= 30
                missed.append(c)
    liked = cand.id in liked_me
    if liked:
        pts += 40
    wish_pts, wish_met, wish_missed = wish.points(rules, cand) if rules else (0, [], [])
    pts += wish_pts
    pts += min(12, 4 * len(daily.shared(viewer, cand)))      # same answers to the question of the day; the card shows which
    seen = cand.last_seen_at or cand.created_at          # people who are around rank above people who went quiet
    if seen:
        quiet = (now() - seen).days
        pts += 8 if quiet <= 3 else -12 if quiet > 14 else 0
    photos = len(cand.photos) if visible.sends_photos(cand) else 0       # photos their matchmaker keeps back count as none
    pts += 3 * min(photos, 4) + (5 if cand.income_status == "verified" else 0)
    return pts, why.pack(liked=liked, met=met, missed=missed, wish=wish_met, wish_no=wish_missed, also=general)


def _apart(db, viewer) -> set:
    """People this member must not be shown: already shown, or kept apart by a report, whichever of them made it."""
    seen = {cid for (cid,) in db.query(Pick.candidate_id).filter(Pick.viewer_id == viewer.id)}
    seen |= {pid for (pid,) in db.query(Report.profile_id).filter(Report.reporter_id == viewer.id)}
    seen |= {rid for (rid,) in db.query(Report.reporter_id).filter(Report.profile_id == viewer.id)}
    return seen | {viewer.id}


def _open_to(db, viewer, anywhere=False):
    """A query for everyone this member could be shown: right gender both ways, switched on, on the app, reachable on
    WhatsApp, not shown before, and (unless `anywhere`) inside a box drawn round their circles. The box is a quick
    first cut; the circles themselves are checked afterwards."""
    q = db.query(Profile).filter(Profile.status == "active", Profile.gender == matchmaker.WANTS.get(viewer.looking_for),
                                 Profile.looking_for == ASKS.get(viewer.gender), Profile.wa_unreachable.isnot(True), visible.ON_APP)
    if not membership.plan_on(viewer) and db.query(Pick).filter(Pick.viewer_id == viewer.id, membership.OWN).count() >= rates.get(db, "free_scroll"):
        q = q.filter(visible.WITH_PHOTOS)           # past their free profiles and not on a plan: the next ones come with photos
    apart = _apart(db, viewer)
    if apart:
        q = q.filter(Profile.id.notin_(apart))
    circles = [] if anywhere else prefs.regions(viewer)
    if circles:
        boxes = []
        for r in circles:
            dlat, dlng = r["km"] / 110.0, r["km"] / 85.0          # a degree is about 111 km north-south, and at least 85 km east-west here
            boxes.append(Profile.lat.between(r["lat"] - dlat, r["lat"] + dlat) & Profile.lng.between(r["lng"] - dlng, r["lng"] + dlng))
        cut = boxes[0]
        for b in boxes[1:]:
            cut = cut | b
        q = q.filter(cut)
    return q


def candidates(db, viewer, anywhere=False, most=None, full=False) -> list:
    """Everyone this member could be shown next. `anywhere` ignores their circles, for their own map, where they can
    see who is outside and open one by choice. `most` keeps only that many, the ones around most recently. `full`
    also loads each person's photos and answers in two queries, for ranking."""
    q = _open_to(db, viewer, anywhere)
    if full:
        q = q.options(selectinload(Profile.answers), selectinload(Profile.photos))
    if most:
        q = q.order_by(func.coalesce(Profile.last_seen_at, Profile.created_at).desc(), Profile.id.desc()).limit(most)
    return [c for c in q if fits(viewer, c) and (anywhere or prefs.in_regions(viewer, c) is not False)]


def waiting(db, viewer) -> int:
    """How many people fit this member and have not been shown to them yet. A count, so a page never loads them all."""
    if viewer.status == "paused" or not viewer.looking_for:
        return 0
    q = _open_to(db, viewer)
    if not prefs.regions(viewer):
        return q.count()
    spots = q.with_entities(Profile.lat, Profile.lng).all()
    probe = type("Spot", (), {})
    count = 0
    for lat, lng in spots:
        probe.lat, probe.lng = lat, lng
        count += prefs.in_regions(viewer, probe) is True
    return count


def ranked(db, viewer, use_llm=True) -> list:
    """[((points, reasons), candidate)], best first."""
    liked_me = {vid for (vid,) in db.query(Pick.viewer_id).filter(Pick.candidate_id == viewer.id, Pick.action == "interested")}
    pool = candidates(db, viewer, most=POOL, full=True)
    have = {c.id for c in pool}
    missing = liked_me - have - _apart(db, viewer)
    if missing:                      # someone who said yes to this member is always in the running, however quiet they have been
        extra = db.query(Profile).filter(Profile.id.in_(missing), Profile.status == "active", Profile.wa_unreachable.isnot(True)) \
            .options(selectinload(Profile.answers), selectinload(Profile.photos))
        pool += [c for c in extra if fits(viewer, c) and prefs.in_regions(viewer, c) is not False]
    rules = wish.rules_for(db, viewer, use_llm)
    return sorted(((rate(viewer, c, liked_me, rules), c) for c in pool), key=lambda t: -t[0][0])


def scroll_more(db, viewer, n=5) -> list:
    """Reveal up to n more profiles in the scroll, as far as the member's allowance goes."""
    take = min(n, membership.allowance(db, viewer)["left"])
    if take <= 0:
        return []
    rows = [Pick(viewer_id=viewer.id, candidate_id=c.id, day=today(), score=pts, reasons=reasons, source="scroll")
            for (pts, reasons), c in ranked(db, viewer)[:take]]
    db.add_all(rows)
    db.commit()
    return rows


def open_one(db, viewer, cand):
    """The member tapped this person's pin on their map. -> the pick, or None when the allowance is used up
    or this is not someone they could be shown."""
    seen = db.query(Pick).filter(Pick.viewer_id == viewer.id, Pick.candidate_id == cand.id).first()
    if seen:
        return seen
    allowed = _open_to(db, viewer, anywhere=True).filter(Profile.id == cand.id).first()
    if not allowed or not fits(viewer, cand) or membership.allowance(db, viewer)["left"] < 1:
        return None
    liked_me = {vid for (vid,) in db.query(Pick.viewer_id).filter(Pick.candidate_id == viewer.id, Pick.action == "interested")}
    pts, reasons = rate(viewer, cand, liked_me, wish.rules_for(db, viewer))
    row = Pick(viewer_id=viewer.id, candidate_id=cand.id, day=today(), score=pts, reasons=reasons, source="map")
    db.add(row)
    db.commit()
    return row


def make_picks(db, viewer, n=None, use_llm=True):
    """Today's picks for one member, as far as their allowance goes. Safe to call twice: the second call
    returns the same rows."""
    day, n = today(), n or settings.picks_per_day
    done = db.query(Pick).filter(Pick.viewer_id == viewer.id, Pick.day == day, func.coalesce(Pick.source, "pick") == "pick").all()
    if done:
        return done, False
    n = min(n, membership.allowance(db, viewer)["left"])
    if n <= 0:
        return [], False
    picks = [Pick(viewer_id=viewer.id, candidate_id=c.id, day=day, score=pts, reasons=reasons, source="pick")
             for (pts, reasons), c in ranked(db, viewer, use_llm)[:n]]
    db.add_all(picks)
    db.commit()
    return picks, bool(picks)


def due_to_hear(viewer, at=None) -> bool:
    """Is today a day to tell this member there is someone new? Daily for people who came in the last few days, less
    often the longer they have stayed away, and never more than once a day."""
    at = at or now()
    away = (at - (viewer.last_seen_at or viewer.created_at or at)).days
    gap = next((every for within, every in TELL_EVERY if away <= within), None)
    if gap is None:
        return False
    return not viewer.picks_told_at or (at - viewer.picks_told_at) >= timedelta(days=gap) - timedelta(hours=2)


def run(db, notify=True) -> str:
    """The morning run: tell each member who has someone new to see, as often as suits how recently they came.
    The picks themselves are made when they open their page."""
    viewers = db.query(Profile).filter(Profile.status.in_(("new", "active")), Profile.is_demo.is_(False),
                                       Profile.looking_for != "").all()
    told = ready = 0
    at = now()
    for v in viewers:
        if membership.allowance(db, v)["left"] <= 0 or not waiting(db, v):
            continue
        ready += 1
        if notify and due_to_hear(v, at):
            whatsapp.send_event(db, "daily_picks", v.whatsapp, [v.first_name, f"{settings.public_url}/me/{v.token}"], name=v.full_name)
            v.picks_told_at = at
            told += 1
    db.commit()
    return f"{ready} of {len(viewers)} members have picks waiting; {told} told today"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--quiet", action="store_true", help="do not send WhatsApp messages")
    args = ap.parse_args()
    with SessionLocal() as db:
        print(run(db, notify=not args.quiet))


if __name__ == "__main__":
    main()
