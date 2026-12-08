"""Turning the submitted profile form into clean values, with messages for anything wrong."""
from datetime import date

from .choices import PROFILE_FIELDS
from .services.whatsapp import normalise

MIN_AGE = {"Woman": 18, "Man": 21}     # legal age of marriage in India


def _age(dob: date) -> int:
    t = date.today()
    return t.year - dob.year - ((t.month, t.day) < (dob.month, dob.day))


def parse_profile(form):
    """-> (values, errors). `values` is safe to set on a Profile; `errors` maps field name to a message."""
    values, errors = {}, {}
    for f in PROFILE_FIELDS:
        name, kind = f["name"], f["type"]
        raw = (form.get(name) or "").strip()
        if not raw:
            if f.get("required"):
                errors[name] = f"{f['label']} is needed."
            values[name] = None if kind in ("number", "date") else ""
            continue
        if kind == "select":
            if raw not in f["options"]:
                errors[name] = "Pick one of the options."
                raw = ""
            values[name] = raw
        elif kind == "number":
            try:
                num = float(raw)
                if not (f.get("min", num) <= num <= f.get("max", num)):
                    raise ValueError
                values[name] = num if f.get("step") else int(num)
            except ValueError:
                errors[name] = f"Enter a number between {f.get('min')} and {f.get('max')}."
                values[name] = None
        elif kind == "date":
            try:
                values[name] = date.fromisoformat(raw)
            except ValueError:
                errors[name] = "Enter a date."
                values[name] = None
        else:
            values[name] = raw[: f.get("maxlength", 160)]

    if values.get("whatsapp"):
        number = normalise(values["whatsapp"])
        if number:
            values["whatsapp"] = number
        else:
            errors["whatsapp"] = "Enter a 10-digit Indian mobile number."
    dob = values.get("dob")
    if dob:
        age, floor = _age(dob), MIN_AGE.get(values.get("gender"), 18)
        if age < floor:
            errors["dob"] = f"You need to be at least {floor} to join."
        elif age > 90:
            errors["dob"] = "Check the year of birth."
    return values, errors


def parse_pin(form):
    try:
        return float(form.get("pin_lat")), float(form.get("pin_lng"))
    except (TypeError, ValueError):
        return None, None
