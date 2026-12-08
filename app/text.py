"""Small text helpers with no other imports from the app, so anything may use them."""
import re

CONTACT = re.compile(r"(?:\+?\d[\d\s\-().]{7,}\d)"          # a phone number, however it is spaced
                     r"|[\w.+-]+@[\w-]+\.[\w.-]+"            # an email address
                     r"|(?:https?://|www\.)\S+"               # a link
                     r"|@\w{3,}", re.I)                       # a handle


def discreet(text) -> str:
    """Free text as another member may read it. Phone numbers, emails, links and handles are cut out, so nobody
    is reached around the introduction."""
    return CONTACT.sub("[hidden]", str(text or ""))
