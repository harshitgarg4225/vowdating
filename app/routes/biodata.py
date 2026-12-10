"""A partner uploads biodatas; each becomes a profile (agents/biodata.py).

  /partner/biodatas            drop files in, up to biodata_per_day a day, and see what became of each
  /partner/biodatas/<id>       the short form for one that could not be read in full, beside the file itself
  /partner/biodatas/<id>/file  the file, for the partner who uploaded it and for the team

Reading happens after the page has answered, so twenty files do not make anyone wait; the list refreshes itself.
Profiles made here go to the review queue like any other. Nothing here activates one.
"""
import json
import os
from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse

from .. import i18n, track, visible
from ..dash import tall, theirs
from ..db import get_db
from ..forms import age_error, parse_fields
from ..i18n import _, _n
from ..models import Biodata, now
from ..onboarding import FIELD
from ..security import current_user, partner_required
from ..services import rates, storage
from ..ui import flash, render

router = APIRouter(prefix="/partner/biodatas", include_in_schema=False)
# what the short form asks for: the four we must have, and the number if they have it
ASK = [FIELD["full_name"], FIELD["gender"], FIELD["dob"], FIELD["current_city"], {**FIELD["whatsapp"], "required": False,
                                                                                  "help": "If you have it. Their picks arrive here."}]
ASK = [theirs(f) for f in ASK]                    # a matchmaker fills these in for a client: "Woman or man", not "I am a"
SHOW = ["height_cm", "religion", "caste", "marital_status", "diet", "education_degree", "work_field", "designation", "company",
        "annual_income_lpa", "father_occupation", "mother_occupation", "brothers", "sisters", "language", "manglik", "hometown",
        "birth_place", "birth_time"]


STATUS_WORDS = {"queued": ("Reading", "warn"), "needs": ("Needs you", "warn"), "created": ("Profile made", "good"),
                "duplicate": ("Already here", "muted"), "failed": ("Could not read", "bad")}


def back(request, path="", msg=None, kind="ok"):
    if msg:
        flash(request, msg, kind)
    return RedirectResponse("/partner/biodatas" + path, status_code=303)


def quota(db, partner_id) -> tuple:
    """-> (files still allowed today, the daily limit)."""
    cap = rates.get(db, "biodata_per_day")
    used = db.query(Biodata).filter(Biodata.partner_id == partner_id, Biodata.day == track.today()).count()
    return max(0, cap - used), cap


def values_of(b) -> dict:
    try:
        return json.loads(b.fields or "{}")
    except ValueError:
        return {}


def summary(b) -> str:
    """One line on what was read: "Simran Kaur Gill, Woman, born 1998, Chandigarh"."""
    v = values_of(b)
    return i18n.joined(x for x in (v.get("full_name"), i18n.gettext(v.get("gender") or ""),
                                   _("born %(year)s", year=v["dob"][:4]) if v.get("dob") else "", v.get("current_city")) if x)


def also_read(v) -> list:
    """What else the reader found, to show beside the short form: [(label, value)], worded about "them"."""
    return [(theirs(FIELD[k]["label"]), tall(v[k]) if k == "height_cm" else v[k]) for k in SHOW if v.get(k) not in (None, "")]


def note(b) -> str:
    """What the reader wrote beside this file, in the language of whoever is looking."""
    from agents import biodata as reader
    return i18n.stored(b.note, reader.NOTES)


def own(db, bid, user):
    b = db.get(Biodata, bid)
    if not b or b.partner_id != user.partner_id:
        raise HTTPException(404)
    return b


@router.get("")
def biodatas(request: Request, background: BackgroundTasks, db=Depends(get_db), user=Depends(partner_required)):
    from agents import biodata as reader
    from agents import llm
    rows = db.query(Biodata).filter(Biodata.partner_id == user.partner_id).order_by(Biodata.id.desc()).limit(150).all()
    for b in rows:                      # a restart in the middle of a batch leaves files queued: pick them up again
        if b.status == "queued" and b.created_at < now() - timedelta(minutes=2):
            background.add_task(reader.process, b.id)
    left, cap = quota(db, user.partner_id)
    return render(request, "partner_biodatas.html", user=user, title="Upload biodatas", rows=rows, left=left, cap=cap,
                  summary=summary, note=note, busy=any(b.status == "queued" for b in rows), ai=llm.available(), words=STATUS_WORDS,
                  shown=visible.CHOICES, shown_explain=visible.EXPLAIN,
                  counts={s: sum(1 for b in rows if b.status == s) for s in ("created", "needs", "duplicate", "failed")})


@router.post("")
async def upload(request: Request, background: BackgroundTasks, db=Depends(get_db), user=Depends(partner_required)):
    from agents import biodata as reader
    form = await request.form()
    files = [f for f in form.getlist("files") if getattr(f, "filename", "")]
    if not files:
        return back(request, "", "Choose at least one file.", "bad")
    if not form.get("consent"):
        return back(request, "", "Tick the box to confirm these clients have agreed.", "bad")
    left, cap = quota(db, user.partner_id)
    taken, refused = [], []
    for f in files:
        if len(taken) >= left:
            refused.append(_("%(file)s: over today's limit of %(cap)s", file=i18n.ltr(f.filename), cap=cap))
            continue
        try:
            path, ctype, size, name = await storage.save_biodata(f, user.partner)
        except ValueError as exc:
            refused.append(str(exc))
            continue
        b = Biodata(partner_id=user.partner_id, uploaded_by=user.id, filename=name, stored_path=path, content_type=ctype,
                    size=size, day=track.today(), publish=visible.clean(form.get("publish")))      # who sees the clients in this upload
        db.add(b)
        db.flush()
        taken.append(b.id)
    db.commit()
    for bid in taken:
        background.add_task(reader.process, bid)
    if taken:
        flash(request, _n("%(n)s file received. Reading it now.", "%(n)s files received. Reading them now.", len(taken)))
    for line in refused[:6]:
        flash(request, line, "bad")
    return back(request)


@router.get("/{bid}")
def finish_page(bid: int, request: Request, db=Depends(get_db), user=Depends(partner_required)):
    b = own(db, bid, user)
    if b.status == "created":
        return RedirectResponse(f"/partner/clients/{b.profile_id}", status_code=303)
    v = values_of(b)
    return render(request, "partner_biodata.html", user=user, title=b.filename, b=b, fields=ASK, values=v, errors={}, note=note,
                  also=also_read(v), words=STATUS_WORDS)


@router.post("/{bid}")
async def finish(bid: int, request: Request, db=Depends(get_db), user=Depends(partner_required)):
    from agents import biodata as reader
    b = own(db, bid, user)
    if b.status == "created":
        return RedirectResponse(f"/partner/clients/{b.profile_id}", status_code=303)
    typed, errors = parse_fields(await request.form(), ASK)
    if typed.get("dob") and age_error(typed["dob"], typed.get("gender")):
        errors["dob"] = age_error(typed["dob"], typed.get("gender"))
    v = values_of(b)
    if errors:
        shown = {**v, **{k: x for k, x in typed.items() if x not in (None, "")}}
        return render(request, "partner_biodata.html", status_code=422, user=user, title=b.filename, b=b, fields=ASK, values=shown, note=note,
                      errors=errors, also=also_read(v), words=STATUS_WORDS)
    v.update(full_name=typed["full_name"], gender=typed["gender"], dob=typed["dob"].isoformat(), current_city=typed["current_city"],
             looking_for="A man" if typed["gender"] == "Woman" else "A woman")
    if typed.get("whatsapp"):
        v["whatsapp"] = typed["whatsapp"]
    b.fields = json.dumps(v)
    profile = reader.create(db, b, v)
    if not profile:
        return back(request, "", note(b) or _("This person is already here."), "bad")
    b.note = ""                                   # "type in what it says" has been done; do not keep saying it beside the file
    db.commit()
    flash(request, _("Profile %(code)s created for %(name)s. It is with VOW for review; add photos meanwhile.", code=profile.code,
                     name=profile.full_name))
    return RedirectResponse(f"/partner/clients/{profile.id}", status_code=303)


@router.post("/{bid}/remove")
def remove(bid: int, request: Request, db=Depends(get_db), user=Depends(partner_required)):
    b = own(db, bid, user)
    if b.status == "created":
        return back(request, "", "That file became a profile. Remove it from here once the profile is settled.", "bad")
    try:
        os.remove(b.stored_path)
    except OSError:
        pass
    db.delete(b)
    db.commit()
    return back(request, "", "Removed.")


@router.get("/{bid}/file")
def the_file(bid: int, db=Depends(get_db), user=Depends(current_user)):
    """The uploaded file itself: only for the partner who uploaded it, and the team."""
    b = db.get(Biodata, bid)
    if not b or not user or not (user.role == "admin" or user.partner_id == b.partner_id) or not os.path.exists(b.stored_path):
        raise HTTPException(404)
    return FileResponse(b.stored_path, media_type=b.content_type, filename=b.filename, content_disposition_type="inline",
                        headers={"X-Robots-Tag": "noindex", "Cache-Control": "private, max-age=600"})

