"""How far a matchmaker lets each client's profile go (Profile.publish). One place, so every list and card agrees.

  "" or "photos"   members who fit and other matchmakers see the details and the photos. This is how every profile was
                   shown before the choice existed, and how someone who joined on their own is always shown.
  "details"        the same people see the details. No photo of this person is sent to any page but their own, their
                   matchmaker's and the team's. Members come across them among their free profiles (details only for
                   everyone) and on a plan; a place a member paid for is kept for people whose photos can be seen.
  "none"           not on the app: no member comes across them, they have no pin and no public card. Other matchmakers
                   still see the details (never the photos) and reach their matchmaker.

Two things hold whatever is chosen. A name or a number is never shown. And a person the client says yes to is shown
the client's details, so that person can answer (agents/recommender.py puts them in that person's picks).
"""
from sqlalchemy import func

from .i18n import N_
from .models import Profile

CHOICES = [("photos", N_("With photos")), ("details", N_("Without photos")), ("none", N_("Not on the app"))]
LABEL = dict(CHOICES)
# what each choice means, said to the matchmaker who is choosing
EXPLAIN = {"photos": N_("Members who fit, and other brokers, see the details and the photos."),
           "details": N_("The same people see the details. The photos stay with you."),
           "none": N_("No member comes across them and they have no pin on the map. Other brokers still see the details, "
                      "without photos, and message you.")}
ON_APP = func.coalesce(Profile.publish, "") != "none"          # a filter: the people a member may come across
WITH_PHOTOS = func.coalesce(Profile.publish, "") != "details"  # a filter: of those, the ones whose photos may be sent


def choice(p) -> str:
    return p.publish if p.publish in ("details", "none") else "photos"


def on_app(p) -> bool:
    return choice(p) != "none"


def sends_photos(p) -> bool:
    """May a photo of this person be put on somebody else's page?"""
    return choice(p) == "photos"


def clean(raw) -> str:
    """What a form sent, as one of the three stored words."""
    return raw if raw in LABEL else "photos"
