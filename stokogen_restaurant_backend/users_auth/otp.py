"""Email OTP verification for password reset and password change."""
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from rest_framework import serializers

from core.utils.mail import send_branded_email, send_in_background
from users_auth.models import PasswordOTPModel

INVALID_OTP = "Invalid or expired OTP."
INVALID_TOKEN = "Invalid or expired verification token. Verify the OTP again."

EMAIL_SUBJECTS = {
    PasswordOTPModel.Purpose.RESET: "Your Stokogen password reset code",
    PasswordOTPModel.Purpose.CHANGE: "Your Stokogen password change code",
}


def _hash(value):
    return salted_hmac("users_auth.password_otp", value, algorithm="sha256").hexdigest()


def _valid_window():
    return timezone.now() - timedelta(seconds=settings.PASSWORD_OTP_TIMEOUT)


def issue_otp(user, purpose):
    """Replace any open OTP for this purpose and email a new one in the background."""
    code = f"{secrets.randbelow(10**6):06d}"
    with transaction.atomic():
        PasswordOTPModel.objects.filter(user=user, purpose=purpose, used_at__isnull=True).delete()
        PasswordOTPModel.objects.create(
            user=user,
            purpose=purpose,
            otp_hash=_hash(code),
            expires_at=timezone.now() + timedelta(seconds=settings.PASSWORD_OTP_TIMEOUT),
        )
    # Sent after the OTP is saved, outside the transaction, so the request doesn't wait on SMTP.
    send_in_background(_send_otp_email, user.email, purpose, code)


def _send_otp_email(email, purpose, code):
    minutes = settings.PASSWORD_OTP_TIMEOUT // 60
    action = "reset" if purpose == PasswordOTPModel.Purpose.RESET else "change"
    send_branded_email(
        EMAIL_SUBJECTS[purpose],
        (
            f"Your verification code is {code}\n\n"
            f"It expires in {minutes} minutes. Do not share this code with anyone.\n"
            "If you did not request this, you can ignore this email."
        ),
        [email],
        eyebrow=f"Password {action}", heading="Your verification code",
        preheader=f"Your code expires in {minutes} minutes.",
        paragraphs=[f"Enter this code in Stokogen to {action} your password."],
        code=code,
        note=f"The code expires in {minutes} minutes. Never share it with anyone, including Stokogen staff.\n"
             "If you did not request this, you can ignore this email; your password stays the same.",
    )


def verify_otp(user, purpose, code):
    """Check the OTP and return a single-use verification token."""
    # The error is raised after the transaction commits so failed attempts are counted.
    with transaction.atomic():
        otp = (
            PasswordOTPModel.objects.select_for_update()
            .filter(user=user, purpose=purpose, used_at__isnull=True, verified_at__isnull=True, expires_at__gt=timezone.now())
            .first()
            if user else None
        )
        token = None
        if otp and otp.attempts < settings.PASSWORD_OTP_MAX_ATTEMPTS:
            if constant_time_compare(otp.otp_hash, _hash(code)):
                token = secrets.token_urlsafe(32)
                otp.verified_at = timezone.now()
                otp.verification_token_hash = _hash(token)
                otp.save(update_fields=("verified_at", "verification_token_hash"))
            else:
                otp.attempts += 1
                otp.save(update_fields=("attempts",))
    if not token:
        raise serializers.ValidationError({"otp": INVALID_OTP})
    return token


def get_verified_otp(user, purpose, token):
    """Return the verified OTP record matching the token, locked for update."""
    otp = (
        PasswordOTPModel.objects.select_for_update()
        .filter(user=user, purpose=purpose, used_at__isnull=True, verified_at__gt=_valid_window())
        .first()
        if user else None
    )
    if not otp or not constant_time_compare(otp.verification_token_hash, _hash(token)):
        raise serializers.ValidationError({"verification_token": INVALID_TOKEN})
    return otp
