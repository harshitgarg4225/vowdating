"""Growth engine.

Once a week it proposes exactly one experiment with one metric, never one that was already tried. The proposal waits
on the Growth page for you to start or drop it.

A script does it. It reads the funnel, finds the step that leaks most against what a healthy product of this kind
converts at, and takes the next untried idea for that step from PLAYBOOK below. No model is called.

"Ask Claude for a second idea" on the Growth page is the one place a model is used here, and only when you press it:
Claude then also reads every past experiment with how it ended, and the Growth department's notes.

    python -m agents.growth
"""
from datetime import timedelta

from app import memory, track
from app.db import SessionLocal
from app.models import Experiment, now

from . import llm

# each step of the funnel against the one it draws from, and the share that should get through in a healthy month.
# The numbers are starting points; a step is "leaking" by how far it falls short of its own line.
HEALTHY = [("start", "visit", 0.12), ("joined", "start", 0.55), ("prefs", "joined", 0.80), ("photo", "joined", 0.45),
           ("open", "joined", 1.50), ("answered", "open", 0.25), ("interested", "open", 0.20), ("mutual", "interested", 0.12),
           ("upgrade", "gate", 0.10), ("paid", "upgrade", 0.50), ("referred", "joined", 0.10)]
ENOUGH = 20          # how many people must have reached the earlier step in 30 days before a share means anything

# step -> ideas to try when it leaks, in the order to try them: (name, hypothesis, the one metric)
PLAYBOOK = {
    "start": [
        ("Say what they get in the first line", "If the first screen promises 'six answers, then five people chosen for you', more visitors start, because today it asks before it offers.", "Started joining"),
        ("Put the map above the fold on phones", "If the map of nearby pins is the first thing a phone shows, more visitors start, because seeing real people nearby is the proof.", "Started joining"),
        ("Offer the language first", "If the first tap is choosing your language, more visitors start, because the page then speaks the way they do.", "Started joining"),
    ],
    "joined": [
        ("Ask for the WhatsApp number last", "If the number is the sixth question and not the fourth, more people finish, because they have already invested five answers.", "Finished the six questions"),
        ("Show their first pick blurred after question three", "If a blurred pick appears half way, more people finish, because the reward is in sight.", "Finished the six questions"),
    ],
    "prefs": [
        ("Pre-tick the two most picked criteria", "If age and city start ticked, more people say what they want, because changing a default is easier than choosing from thirteen.", "Said what they want"),
    ],
    "photo": [
        ("Blur other people's photos until you add yours", "If photos stay blurred until a member adds one, more add a photo, because it is a fair trade they can see.", "Added a photo"),
        ("Ask for one photo, not four", "If the step says 'add one photo to start', more add a photo, because four feels like homework.", "Added a photo"),
        ("Remind once on WhatsApp the next morning", "If people with no photo get one message with a direct link, more add a photo, because the camera roll is on that phone.", "Added a photo"),
    ],
    "open": [
        ("Send the morning message at the hour they joined", "If the daily message arrives at the hour each member signed up, more open their picks, because that is when they have a free minute.", "Opened their picks"),
        ("Name one thing about the first pick in the message", "If the message says 'a 28-year-old in Chandigarh who also eats vegetarian', more open, because it is a person and not a reminder.", "Opened their picks"),
    ],
    "answered": [
        ("Put the question of the day above the picks", "If the question is the first thing on Today, more answer it, because it is one tap and it warms them up.", "Answered the daily question"),
    ],
    "interested": [
        ("Show why this pick first, facts second", "If the reasons sit above the long list of facts, more people say interested, because they decide on fit and skip the list.", "Said interested"),
        ("Ask after a pass: what was off?", "If a pass offers three taps (age, distance, something else) and the next picks adjust, more say interested, because the picks get closer.", "Said interested"),
    ],
    "mutual": [
        ("Tell people who has said yes to them", "If a member sees 'two people said yes to you' with those cards first, more yeses become mutual, because the answer is one tap away.", "Mutual interest"),
        ("Nudge the second person after two days", "If someone who has a yes waiting gets one message, more become mutual, because most never saw it.", "Mutual interest"),
    ],
    "upgrade": [
        ("Show how many people are still waiting at the wall", "If the wall says '14 more people fit you right now', more ask for a plan, because the loss is concrete.", "Asked for a plan"),
        ("Offer the small pack first", "If ten profiles for a small price is the first option, more ask for a plan, because it is an easy first payment.", "Asked for a plan"),
    ],
    "paid": [
        ("Confirm payments within the hour", "If a paid request is switched on within an hour during the day, more requests end paid, because people drop off while they wait.", "Plan paid and started"),
    ],
    "referred": [
        ("Ask for the invite right after a mutual yes", "If the invite is offered at the happiest moment, more friends join, because that is when people talk about it.", "Joined through a friend's link"),
        ("Give the friend something too", "If the friend who joins also gets extra profiles, more join through a link, because the invite is a gift and not a favour.", "Joined through a friend's link"),
    ],
}


def weakest(db) -> list:
    """The funnel's steps, most leaky first: [(step, share that got through, the healthy share, people at the step before)].
    Steps with too few people before them to judge are left out."""
    out = []
    for step, before, healthy in HEALTHY:
        came, through = track.total(db, before, 30), track.total(db, step, 30)
        if came >= ENOUGH:
            out.append((step, through / came, healthy, came))
    return sorted(out, key=lambda t: t[1] / t[2])


def by_script(db) -> dict | None:
    """The next idea from the playbook for the leakiest step, skipping anything already tried. None when the funnel
    has too few people to say anything, or every idea has been used."""
    tried = {e.name.strip().lower() for e in db.query(Experiment)}
    order = [step for step, _, _, _ in weakest(db)] or ["start", "photo", "referred"]        # no numbers yet: the usual first three
    for step in order:
        for name, hypothesis, metric in PLAYBOOK.get(step, []):
            if name.lower() not in tried:
                return {"name": name, "hypothesis": hypothesis, "metric": metric, "step": step}
    return None


def brief(db) -> str:
    rows = "\n".join(f"- {label}: {week} this week, {before} the week before, {month} in 30 days"
                     for label, _, week, before, month in track.funnel(db))
    past = "\n".join(f"- [{e.status}] {e.name}: {e.hypothesis} | metric: {e.metric} | result: {e.result or 'none yet'}"
                     for e in db.query(Experiment).order_by(Experiment.id)) or "- (none yet)"
    return f"FUNNEL\n{rows}\n\nEXPERIMENTS SO FAR\n{past}\n\nGROWTH NOTES\n{memory.for_dept(db, 'growth')}"


def run(db, force: bool = False, use_llm: bool = False) -> str:
    """Propose one experiment. The weekly run uses the script; `use_llm` is the owner pressing "Ask Claude"."""
    if db.query(Experiment).filter(Experiment.status.in_(("proposed", "running"))).count() and not force:
        return "skipped: an experiment is already proposed or running"
    last = db.query(Experiment).filter(Experiment.source == "agent").order_by(Experiment.id.desc()).first()
    if last and last.created_at > now() - timedelta(days=6) and not force:
        return "skipped: proposed one within the last week"
    if use_llm and llm.available():
        r = llm.parse_json(llm.ask(
            "You are the growth lead for VOW, a matchmaking product in India that grows through its own product: referrals, "
            "the free scroll, the daily question, shareable cards, city pages and reseller partners. Propose exactly ONE "
            "experiment for next week. It must attack the weakest step in the funnel, be buildable in a day, have ONE "
            "metric from the funnel, and must not repeat anything marked lost or dropped. Obey every rule in the notes. "
            'Reply with one JSON object only: {"name": "...", "hypothesis": "If we ..., then ... because ...", "metric": "..."}',
            brief(db)[:12000], max_tokens=400, job="growth", fast=False, timeout=60))
    else:
        r = by_script(db)
        if not r:
            return "skipped: every idea in the playbook has been tried. Log your own, or ask Claude for one."
    db.add(Experiment(name=str(r.get("name", "Untitled"))[:120], hypothesis=str(r.get("hypothesis", ""))[:1500],
                      metric=str(r.get("metric", ""))[:80], status="proposed", source="agent"))
    db.commit()
    return f"proposed: {r.get('name')}"


if __name__ == "__main__":
    with SessionLocal() as session:
        print(run(session, force=True))
