"""Matchmaker.

Scores every compatible pair of active profiles with plain, readable rules, keeps each person's best few, and
writes down why the pair is worth an introduction. It is a script from end to end: no model is called. Suggestions
land in the dashboard under Matches for a person to review; nothing is sent to members from here.

It does not use religion or caste. If you want members to filter on those, add explicit
preference fields rather than baking an assumption into the score.

    python -m agents.matchmaker --top 3
"""
import argparse

from app.db import SessionLocal
from app.models import Match, Pick, Profile, Report
from app.text import discreet

WANTS = {"A man": "Man", "A woman": "Woman"}
VEG = {"Vegetarian", "Vegan", "Jain"}
MIN_SCORE = 55


def compatible(a: Profile, b: Profile) -> bool:
    return (a.id != b.id and a.is_demo == b.is_demo                      # never pair demo rows with real people
            and WANTS.get(a.looking_for) == b.gender and WANTS.get(b.looking_for) == a.gender)


def score(a: Profile, b: Profile):
    """-> (0..100, reasons). Every point has a reason a matchmaker can read out. A reason is a fact, [code, detail],
    so it can be said in any language: `plain` says it for the dashboard, app/why.py says it to a member."""
    pts, why = 40, []
    if a.age and b.age:
        gap = abs(a.age - b.age)
        pts += 15 if gap <= 3 else 10 if gap <= 6 else 4 if gap <= 10 else 0
        why.append(["gap", gap])
    city_a, city_b = (a.current_city or "").split(",")[0].strip().lower(), (b.current_city or "").split(",")[0].strip().lower()
    if city_a and city_a == city_b:
        pts += 15
        why.append(["same_city", a.current_city.split(",")[0]])
    elif "Open" in (a.relocation or "") or "Open" in (b.relocation or ""):
        pts += 8
        why.append(["move_one", ""])
    else:
        why.append(["move_none", ""])
    if a.diet and b.diet:
        if a.diet == b.diet:
            pts += 8
            why.append(["same_diet", a.diet])
        elif (a.diet in VEG) != (b.diet in VEG) and "Non-vegetarian" in (a.diet, b.diet):
            pts -= 5
            why.append(["diet_differs", ""])
    pts += 4 * (bool(a.smoke) and a.smoke == b.smoke) + 4 * (bool(a.drink) and a.drink == b.drink)
    if a.time_to_settle and a.time_to_settle == b.time_to_settle:
        pts += 5
        why.append(["timeline", a.time_to_settle])
    langs = lambda p: {x.strip().lower() for x in (p.language or "").split(",") if x.strip()}  # noqa: E731
    if langs(a) & langs(b):
        pts += 5
        why.append(["language", ""])
    if "Yes" in (a.kundli_matters, b.kundli_matters):
        if {a.manglik, b.manglik} == {"Yes", "No"}:
            pts -= 10
            why.append(["kundli_check", ""])
        else:
            why.append(["kundli_offer", ""])
    if a.income_status == b.income_status == "verified":
        pts += 4
        why.append(["verified_both", ""])
    return max(0, min(100, pts)), why


def plain(why: list) -> list:
    """The reasons as short English lines, for the dashboard and for a note on a suggested pair."""
    say = {"gap": lambda n: "Same age" if not n else f"{n} year{'s' if n != 1 else ''} apart",
           "same_city": lambda city: f"Both in {city}", "move_one": lambda _: "Different cities, one is open to moving",
           "move_none": lambda _: "Different cities, neither has said they would move",
           "same_diet": lambda diet: f"Both {str(diet).lower()}",
           "diet_differs": lambda _: "Diets differ (vegetarian and non-vegetarian)",
           "timeline": lambda when: f"Same timeline ({when})", "language": lambda _: "Share a language",
           "kundli_check": lambda _: "Kundli matters to one of them and manglik status differs: check first",
           "kundli_offer": lambda _: "Kundli matters to one of them: offer kundli matching",
           "verified_both": lambda _: "Both incomes verified"}
    return [say[code](detail) for code, detail in why if code in say]


def brief(p: Profile) -> str:
    """One person for Claude to read: details only. No name, number or contact, even if they typed one into a field."""
    return discreet(f"{p.gender}, {p.age}, {p.current_city}; works in {p.work_field or 'unstated field'} as {p.designation or 'unstated role'}; "
                    f"{p.education_degree or 'education unstated'}; {p.diet or 'diet unstated'}; wants to settle in "
                    f"{p.time_to_settle or 'unstated time'}; about: {(p.about or '')[:300]}")


def note_for(a: Profile, b: Profile, why: list) -> str:
    """Why this pair, in two or three plain lines. The facts are the note: a model added nothing a person needed."""
    lines = plain(why)
    work = [p.work_field for p in (a, b) if p.work_field and p.work_field != "Other"]
    if len(work) == 2:
        lines.append(f"Both work in {work[0].lower()}" if work[0] == work[1] else f"One works in {work[0].lower()}, the other in {work[1].lower()}")
    return ". ".join(lines) + "."


def apart(db) -> set:
    """Pairs that must not be suggested: one of them passed on the other, or reported them."""
    pairs = {(min(v, c), max(v, c)) for v, c in db.query(Pick.viewer_id, Pick.candidate_id).filter(Pick.action == "pass")}
    return pairs | {(min(r, p), max(r, p)) for r, p in db.query(Report.reporter_id, Report.profile_id)}


def run(db, top: int = 3) -> int:
    """Create new Match rows; returns how many were added."""
    people = db.query(Profile).filter(Profile.status == "active").all()
    existing = {(m.a_id, m.b_id) for m in db.query(Match)} | apart(db)
    found = []
    for a in people:
        ranked = sorted(((score(a, b), b) for b in people if compatible(a, b)), key=lambda t: -t[0][0])
        for (pts, why), b in ranked[:top]:
            key = (min(a.id, b.id), max(a.id, b.id))
            if pts < MIN_SCORE or key in existing:
                continue
            existing.add(key)
            found.append((pts, why, *((a, b) if a.id < b.id else (b, a))))
    found.sort(key=lambda t: -t[0])
    for pts, why, first, second in found:
        db.add(Match(a_id=first.id, b_id=second.id, score=pts, note=note_for(first, second, why)))
    db.commit()
    return len(found)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--top", type=int, default=3, help="suggestions to keep per person")
    args = ap.parse_args()
    with SessionLocal() as db:
        print(f"{run(db, top=args.top)} new suggestions. Review them at /admin/matches.")


if __name__ == "__main__":
    main()
