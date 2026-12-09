"""Turning the submitted profile form into clean values, with messages for anything wrong."""
from datetime import date

from . import i18n
from .choices import PROFILE_FIELDS
from .services.whatsapp import normalise

MIN_AGE = {"Woman": 18, "Man": 21}     # legal age of marriage in India


def _age(dob: date) -> int:
    t = date.today()
    return t.year - dob.year - ((t.month, t.day) < (dob.month, dob.day))


def parse_fields(form, fields):
    """Clean the given fields out of a submitted form. -> (values, errors)."""
    values, errors = {}, {}
    for f in fields:
        name, kind = f["name"], f["type"]
        if kind == "checkbox":
            values[name] = bool(form.get(name))
            continue
        raw = (form.get(name) or "").strip()
        if kind == "date" and not raw:          # typed as three short boxes: day, month, year
            d, m, y = ((form.get(f"{name}_{part}") or "").strip() for part in "dmy")
            if d or m or y:
                try:
                    if len(y) != 4:
                        raise ValueError
                    raw = date(int(y), int(m), int(d)).isoformat()
                except ValueError:
                    errors[name] = "Enter a real date: day, month and the full year."
                    values[name] = None
                    continue
        if not raw:
            if f.get("required"):
                errors[name] = i18n._("%(label)s is needed.", label=i18n.gettext(f["label"]))
            values[name] = None if kind in ("number", "date") or f.get("cast") else ""
            continue
        if kind == "select":
            allowed = [o if isinstance(o, str) else o[0] for o in f["options"]]
            if raw not in allowed:
                errors[name] = "Pick one of the options."
                values[name] = None if f.get("cast") else ""
            else:
                values[name] = f["cast"](raw) if f.get("cast") else raw
        elif kind == "number":
            try:
                num = float(raw)
                if not (f.get("min", num) <= num <= f.get("max", num)):
                    raise ValueError
                values[name] = num if f.get("step") else int(num)
            except ValueError:
                errors[name] = i18n._("Enter a number between %(lo)s and %(hi)s.", lo=f.get("min"), hi=f.get("max"))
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
    return values, errors


def age_error(dob, gender):
    """A message when someone is too young to join (or mistyped the year), else None."""
    age, floor = _age(dob), MIN_AGE.get(gender, 18)
    if age < floor:
        return i18n._("You need to be at least %(floor)s to join.", floor=floor)
    return i18n._("Check the year of birth.") if age > 90 else None


def parse_profile(form, fields=PROFILE_FIELDS):
    """The whole profile at once (the partner's add-client form). -> (values, errors)."""
    values, errors = parse_fields(form, fields)
    if values.get("dob") and age_error(values["dob"], values.get("gender")):
        errors["dob"] = age_error(values["dob"], values.get("gender"))
    return values, errors


def parse_pin(form):
    try:
        return float(form.get("pin_lat")), float(form.get("pin_lng"))
    except (TypeError, ValueError):
        return None, None
