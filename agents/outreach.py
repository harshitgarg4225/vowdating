"""WhatsApp outreach script.

Sends one approved template to a segment of members through your provider. It prints what it
would do unless you pass --send, and it only ever messages people who ticked the consent box.

    python -m agents.outreach --segment no_proof                  # dry run
    python -m agents.outreach --segment no_proof --send           # really send
    python -m agents.outreach --segment active --template diwali_offer --send

Segments:
  no_proof   joined but uploaded no income proof
  new        waiting for review
  active     live on the network
"""
import argparse
import time

from app.db import SessionLocal
from app.models import Profile
from app.services import whatsapp

SEGMENTS = {
    "no_proof": lambda q: q.filter(Profile.income_status == "unverified"),
    "new": lambda q: q.filter(Profile.status == "new"),
    "active": lambda q: q.filter(Profile.status == "active"),
}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--segment", choices=SEGMENTS, required=True)
    ap.add_argument("--template", default="", help="provider template or campaign name; default is WA_TEMPLATE_OUTREACH")
    ap.add_argument("--send", action="store_true", help="actually send (default is a dry run)")
    ap.add_argument("--limit", type=int, default=200)
    args = ap.parse_args()
    with SessionLocal() as db:
        q = db.query(Profile).filter(Profile.is_demo.is_(False), Profile.consent_at.isnot(None), Profile.whatsapp != "")
        people = SEGMENTS[args.segment](q).limit(args.limit).all()
        print(f"{len(people)} people in segment '{args.segment}'.")
        if not args.send:
            for p in people[:5]:
                print(f"  would message {p.code} (+{p.whatsapp[:4]}******{p.whatsapp[-2:]})")
            print("Dry run. Add --send to send.")
            return
        if not whatsapp.configured():
            raise SystemExit("WhatsApp provider is not configured. See README, section WhatsApp.")
        sent = 0
        for p in people:
            m = whatsapp.send_event(db, "outreach", p.whatsapp, [p.full_name.split()[0]], name=p.full_name, template=args.template)
            sent += m.status == "sent"
            time.sleep(0.3)          # stay well under provider rate limits
        print(f"Sent {sent} of {len(people)}. Details are in the dashboard under WhatsApp.")


if __name__ == "__main__":
    main()
