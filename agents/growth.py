"""Growth agent.

Before it suggests anything it reads the funnel (this week against last), every experiment ever
run with how it ended, and the Growth department's notes. Then it proposes exactly one new
experiment with one metric, never one that already lost. The proposal waits on the Growth page
for you to start or drop it. Needs ANTHROPIC_API_KEY.

    python -m agents.growth
"""
from datetime import timedelta

from app import memory, track
from app.db import SessionLocal
from app.models import Experiment, now

from . import llm


def brief(db) -> str:
    rows = "\n".join(f"- {label}: {week} this week, {before} the week before, {month} in 30 days"
                     for label, _, week, before, month in track.funnel(db))
    past = "\n".join(f"- [{e.status}] {e.name}: {e.hypothesis} | metric: {e.metric} | result: {e.result or 'none yet'}"
                     for e in db.query(Experiment).order_by(Experiment.id)) or "- (none yet)"
    return f"FUNNEL\n{rows}\n\nEXPERIMENTS SO FAR\n{past}\n\nGROWTH NOTES\n{memory.for_dept(db, 'growth')}"


def run(db, force: bool = False) -> str:
    if not llm.available():
        return "skipped: ANTHROPIC_API_KEY not set"
    if db.query(Experiment).filter(Experiment.status.in_(("proposed", "running"))).count() and not force:
        return "skipped: an experiment is already proposed or running"
    last = db.query(Experiment).filter(Experiment.source == "agent").order_by(Experiment.id.desc()).first()
    if last and last.created_at > now() - timedelta(days=6) and not force:
        return "skipped: proposed one within the last week"
    r = llm.parse_json(llm.ask(
        "You are the growth lead for VOW, a matchmaking product in India that grows through its own product: referrals, "
        "the free scroll, the daily question, shareable cards, city pages and reseller partners. Propose exactly ONE "
        "experiment for next week. It must attack the weakest step in the funnel, be buildable in a day, have ONE "
        "metric from the funnel, and must not repeat anything marked lost or dropped. Obey every rule in the notes. "
        'Reply with one JSON object only: {"name": "...", "hypothesis": "If we ..., then ... because ...", "metric": "..."}',
        brief(db)[:12000], max_tokens=400, job="growth", fast=False, timeout=60))
    db.add(Experiment(name=str(r.get("name", "Untitled"))[:120], hypothesis=str(r.get("hypothesis", ""))[:1500],
                      metric=str(r.get("metric", ""))[:80], status="proposed", source="agent"))
    db.commit()
    return f"proposed: {r.get('name')}"


if __name__ == "__main__":
    with SessionLocal() as session:
        print(run(session, force=True))
