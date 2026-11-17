"""Branded system emails, and sending email off the request thread so API responses don't wait for SMTP."""
import logging
import threading
from functools import cache
from pathlib import Path

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import connections
from django.template.loader import render_to_string

logger = logging.getLogger(__name__)

LOCMEM_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

LOGO_PATH = Path(__file__).resolve().parent.parent / "assets" / "email-logo.png"
LOGO_CID = "stokogen-logo"

# Colours for the label above the heading and highlighted values: (text, background).
TONES = {
    "brand": ("#4A36C0", "#EEE9FD"),
    "success": ("#047857", "#D1FAE5"),
    "warning": ("#B45309", "#FEF3C7"),
    "danger": ("#B91C1C", "#FEE2E2"),
}


@cache
def _logo_bytes():
    return LOGO_PATH.read_bytes()


class BrandedEmail(EmailMultiAlternatives):
    """Plain text plus an HTML version that shows the Stokogen logo, embedded so no image hosting is needed."""

    def _add_bodies(self, msg):
        super()._add_bodies(msg)
        for part in msg.iter_parts():
            if part.get_content_type() == "text/html":
                # Turns the HTML part into multipart/related, so clients show the logo inline, not as an attachment.
                part.add_related(_logo_bytes(), maintype="image", subtype="png", cid=f"<{LOGO_CID}>",
                                 disposition="inline", filename="stokogen-logo.png")
        return msg


def login_button(label="Open Stokogen"):
    return {"label": label, "url": settings.FRONTEND_LOGIN_URL} if settings.FRONTEND_LOGIN_URL else None


def branded_email(subject, text, recipients, *, heading, tone="brand", eyebrow=None, paragraphs=(), code=None,
                  details=(), button=None, note=None, preheader=None):
    """Build a branded email. `text` is the plain-text version; the rest fills templates/emails/notice.html.

    details: rows of {"label", "value", "mono"?, "highlight"?}. button: {"label", "url"} or None.
    """
    fg, bg = TONES[tone]
    html = render_to_string("emails/notice.html", {
        "subject": subject, "heading": heading, "eyebrow": eyebrow, "tone": {"fg": fg, "bg": bg},
        "paragraphs": paragraphs, "code": code, "details": details, "button": button, "note": note,
        "preheader": preheader, "logo_cid": LOGO_CID,
    })
    message = BrandedEmail(subject, text, settings.DEFAULT_FROM_EMAIL, list(recipients))
    message.attach_alternative(html, "text/html")
    return message


def send_branded_email(subject, text, recipients, **content):
    branded_email(subject, text, recipients, **content).send()


def _run(func, args, kwargs):
    try:
        func(*args, **kwargs)
    except Exception:
        logger.exception("Background email task %s failed", getattr(func, "__name__", func))
    finally:
        # The thread gets its own DB connections; close them so they don't leak.
        connections.close_all()


def send_in_background(func, *args, **kwargs):
    """Run an email-sending function in a background thread and return immediately.

    Runs inline when EMAIL_ASYNC is off, or with the locmem backend (tests), so
    mail.outbox is filled before the response is checked. Failures are logged, not raised.
    Call it from transaction.on_commit when the email reads rows written in the transaction.
    """
    if not settings.EMAIL_ASYNC or settings.EMAIL_BACKEND == LOCMEM_BACKEND:
        try:
            func(*args, **kwargs)
        except Exception:
            logger.exception("Email task %s failed", getattr(func, "__name__", func))
        return
    # Not a daemon thread: a graceful worker shutdown waits for the send (bounded by EMAIL_TIMEOUT).
    try:
        threading.Thread(target=_run, args=(func, args, kwargs), name="email-sender").start()
    except Exception:
        # Usually called after the commit: the change is saved, so never fail the request over an email.
        logger.exception("Could not start background email task %s", getattr(func, "__name__", func))
