"""Shared memory, filed by department.

Every rule, lesson, mistake and decision is one short note in one department. An agent reads
only its own department before it acts, so a growth idea never wades through payment rules.
Mistakes are labelled as mistakes, so they are not repeated as if they had worked.
"""
from .models import Note

DEPARTMENTS = [("growth", "Growth"), ("operations", "Operations"), ("trust", "Trust and safety"), ("product", "Product"),
               ("money", "Money")]
KINDS = ["rule", "lesson", "mistake", "decision"]

SEED = [
    ("trust", "rule", "Never show a name or number to anyone until both people have said yes."),
    ("trust", "rule", "A profile is shown to others only after a person on the team has marked it Active."),
    ("trust", "rule", "AI may summarise an income proof or flag a photo. Only a person approves or rejects."),
    ("trust", "rule", "A map pin is moved and rounded to about a kilometre. Never store or show the exact spot."),
    ("operations", "rule", "If three WhatsApp messages in a row fail for a number, stop messaging it and stop showing that profile."),
    ("operations", "rule", "A profile that has not opened its picks for 45 days is paused before anyone else is shown it."),
    ("operations", "rule", "Reply STOP means never message again. Reply 'still looking' brings a paused profile back."),
    ("growth", "rule", "Twenty profiles are free to scroll. Each friend who joins and adds a photo unlocks twenty more."),
    ("growth", "rule", "Never mock arranged marriage or parents. Mock the biodata PDF and the long form."),
    ("growth", "decision", "One experiment runs at a time, with one metric, so the result can be read."),
    ("product", "decision", "Joining is one question per screen. No screen asks for more than two things."),
    ("money", "decision", "A partner's sale is shared with VOW; opening VOW profiles is charged on top from a prepaid wallet."),
]


def seed(db):
    if db.query(Note).count() == 0:
        db.add_all(Note(dept=d, kind=k, text=t) for d, k, t in SEED)
        db.commit()


def for_dept(db, dept: str) -> str:
    """The department's notes as plain lines, ready to paste into an agent's instructions."""
    notes = db.query(Note).filter(Note.dept == dept).order_by(Note.id).all()
    return "\n".join(f"- [{n.kind}] {n.text}" for n in notes) or "- (no notes yet)"
