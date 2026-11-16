"""Platform-wide settings: a super admin's value when set, otherwise the server default from the environment."""
from zoneinfo import ZoneInfo

from django.conf import settings
from django.utils import timezone

from core.utils.currencies import currency_info


def platform_tz():
    return ZoneInfo(settings.PLATFORM_TIME_ZONE)


def platform_today():
    return timezone.localdate(timezone=platform_tz())


def platform_currency():
    return currency_info(settings.PLATFORM_CURRENCY)


def _parse_days(text):
    return [int(part) for part in text.split(",") if part.strip()]


def stored_settings():
    """The saved row, or an unsaved one with nothing set (every value falls back to the server default)."""
    from billing.models import PlatformSettings

    return PlatformSettings.objects.filter(pk=1).first() or PlatformSettings(pk=1)


class EffectiveSettings:
    """Read-through view of PlatformSettings with the environment defaults filled in."""

    def __init__(self, row=None):
        self.row = row or stored_settings()

    def _number(self, field, default):
        value = getattr(self.row, field)
        return default if value is None else value

    @property
    def trial_default_days(self):
        return self._number("trial_default_days", settings.TRIAL_DEFAULT_DAYS)

    @property
    def trial_max_days(self):
        return self._number("trial_max_days", settings.TRIAL_MAX_DAYS)

    @property
    def grace_days(self):
        return self._number("grace_days", settings.SUBSCRIPTION_GRACE_DAYS)

    @property
    def reminder_days(self):
        return _parse_days(self.row.reminder_days) if self.row.reminder_days else list(settings.SUBSCRIPTION_REMINDER_DAYS)

    @property
    def invoice_due_days(self):
        return self._number("invoice_due_days", settings.INVOICE_DUE_DAYS)

    @property
    def invoice_reminder_days(self):
        if self.row.invoice_reminder_days:
            return _parse_days(self.row.invoice_reminder_days)
        return list(settings.INVOICE_REMINDER_DAYS)

    def __getattr__(self, name):
        # Company details and payment instructions have no server default.
        return getattr(self.row, name)


def platform_settings():
    return EffectiveSettings()
