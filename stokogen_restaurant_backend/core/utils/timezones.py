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


# Sent by the frontend on every request: Intl.DateTimeFormat().resolvedOptions().timeZone
TIME_ZONE_HEADER = "HTTP_X_TIMEZONE"
# A business on this zone never picked one (it is the model default), so the client's zone replaces it.
UNSET_BUSINESS_ZONE = "UTC"


def request_time_zone(request):
    """The client's IANA zone from the X-Timezone header, or None when missing or unknown."""
    name = (request.META.get(TIME_ZONE_HEADER) or "").strip() if request else ""
    return name if name in time_zone_names() else None


def adopt_client_time_zone(request, business):
    """A business still on the default UTC takes the zone of its own admin's or staff's device."""
    zone = request_time_zone(request)
    if not business or not zone or zone == UNSET_BUSINESS_ZONE or business.time_zone != UNSET_BUSINESS_ZONE:
        return
    type(business).objects.filter(pk=business.pk, time_zone=UNSET_BUSINESS_ZONE).update(time_zone=zone)
    business.time_zone = zone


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
