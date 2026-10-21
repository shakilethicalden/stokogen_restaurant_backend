"""Per-business and per-branch time zones. Datetimes are stored in UTC; local dates/times use these zones."""
from functools import lru_cache
from zoneinfo import ZoneInfo, available_timezones

from django.conf import settings
from django.utils import timezone
from rest_framework import serializers


@lru_cache(maxsize=1)
def time_zone_names():
    return sorted(name for name in available_timezones() if "/" in name or name == "UTC")


def validate_time_zone(value):
    if value not in time_zone_names():
        raise serializers.ValidationError("Enter a valid IANA time zone, for example Asia/Dhaka.")
    return value


def business_tz(business):
    name = getattr(business, "time_zone", None) or settings.TIME_ZONE
    return ZoneInfo(name)


def branch_tz(branch):
    """The branch's own zone, otherwise its business zone."""
    if branch.time_zone:
        return ZoneInfo(branch.time_zone)
    return business_tz(branch.business)


def branch_localdate(branch):
    return timezone.localdate(timezone=branch_tz(branch))


def business_localdate(business):
    return timezone.localdate(timezone=business_tz(business))
