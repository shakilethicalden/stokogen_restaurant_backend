"""Temporary passwords for new accounts, sent by email. The user must change it at first login."""
import logging
import secrets
import string

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from core.utils.mail import login_button, send_branded_email, send_in_background

logger = logging.getLogger(__name__)

TEMPORARY_PASSWORD_LENGTH = 12
# Every account created before emailed passwords got this one; it must be changed at the next login.
LEGACY_DEFAULT_PASSWORD = "12345678"
# No look-alike characters (0/O, 1/l/I) so the password is easy to type from the email.
_ALPHABET = "".join(c for c in string.ascii_letters + string.digits if c not in "0O1lI")


def temporary_password():
    while True:
        password = "".join(secrets.choice(_ALPHABET) for _ in range(TEMPORARY_PASSWORD_LENGTH))
        if any(c.isdigit() for c in password) and any(c.isalpha() for c in password):
            return password


def set_temporary_password(user):
    """Give the user a new temporary password, require a change at login, and return it.

    Updating password_changed_at signs out sessions that used an earlier password.
    """
    password = temporary_password()
    user.set_password(password)
    user.must_change_password = True
    user.password_changed_at = timezone.now()
    return password


def _send(user, password, business_name, role_label):
    lines = [
        f"Hello,\n\nA {role_label} account has been created for you"
        + (f" at {business_name}" if business_name else "") + " on Stokogen.\n",
        f"Email: {user.email}",
        f"Temporary password: {password}\n",
        "You will be asked to set a new password after you sign in.",
        "If you were not expecting this email, you can ignore it.",
    ]
    if settings.FRONTEND_LOGIN_URL:
        lines.insert(3, f"Sign in: {settings.FRONTEND_LOGIN_URL}")
    where = f" at {business_name}" if business_name else ""
    try:
        send_branded_email(
            "Your Stokogen account", "\n".join(lines), [user.email],
            eyebrow="Welcome", heading="Your Stokogen account is ready",
            preheader="Your sign-in details are inside.",
            paragraphs=[f"A {role_label} account has been created for you{where} on Stokogen. Use the details below to sign in."],
            details=[
                {"label": "Email", "value": user.email},
                {"label": "Temporary password", "value": password, "mono": True},
            ],
            button=login_button("Sign in to Stokogen"),
            note="You will be asked to set a new password after you sign in. "
                 "If you were not expecting this email, you can ignore it.",
        )
    except Exception:
        # The account still exists; an admin can resend the login details.
        logger.exception("Could not send login details to user %s", user.pk)


def send_login_details(user, password, business_name="", role_label="user"):
    """Email the login details once the surrounding transaction commits."""
    transaction.on_commit(lambda: send_in_background(_send, user, password, business_name, role_label))
