"""Whether a business's subscription lets it change data. Expired or suspended businesses are read-only."""
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

ACTIVE = "active"
GRACE = "grace"
EXPIRED = "expired"
SUSPENDED = "suspended"
NONE = "none"
STATUSES = (ACTIVE, GRACE, EXPIRED, SUSPENDED, NONE)
READ_ONLY_STATUSES = (EXPIRED, SUSPENDED)


def grace_period(subscription=None):
    """Free trials end without a grace period. The length is a platform setting (SUBSCRIPTION_GRACE_DAYS by default)."""
    from billing.platform import platform_settings

    if subscription is not None and subscription.is_trial:
        return timedelta(0)
    return timedelta(days=platform_settings().grace_days)


def business_for_user(user):
    business = getattr(user, "business_owner", None)
    if business:
        return business
    staff = getattr(user, "staff_profile", None)
    return staff.business if staff else None


def subscription_state(business, now=None):
    now = now or timezone.now()
    subscription = business.subscription if business else None
    end_date = subscription.end_date if subscription else None
    if not business:
        status = NONE
    elif not business.is_active:
        status = SUSPENDED
    elif not subscription:
        status = NONE
    elif not subscription.is_active:
        status = EXPIRED
    elif end_date is None or now < end_date:
        status = ACTIVE
    elif now < end_date + grace_period(subscription):
        status = GRACE
    else:
        status = EXPIRED
    if end_date is None:
        days_left = None
    elif status == ACTIVE:
        days_left = (end_date - now).days
    else:
        days_left = 0
    return {
        "status": status,
        "plan_name": subscription.plan.name if subscription else None,
        "is_trial": bool(subscription and subscription.is_trial),
        "end_date": end_date,
        "grace_ends_at": end_date + grace_period(subscription) if end_date else None,
        "days_left": days_left,
        "read_only": status in READ_ONLY_STATUSES,
        "suspension_reason": (business.suspension_reason or None) if status == SUSPENDED else None,
    }


def subscription_status_q(status, now=None):
    """Database filter for businesses with the given subscription status."""
    now = now or timezone.now()
    grace_start = now - grace_period()
    usable = Q(is_active=True, subscription__isnull=False, subscription__is_active=True)
    paid_grace_over = Q(subscription__is_trial=False, subscription__end_date__lte=grace_start)
    trial_over = Q(subscription__is_trial=True, subscription__end_date__lte=now)
    return {
        SUSPENDED: Q(is_active=False),
        NONE: Q(is_active=True, subscription__isnull=True),
        ACTIVE: usable & (Q(subscription__end_date__isnull=True) | Q(subscription__end_date__gt=now)),
        GRACE: usable & Q(subscription__is_trial=False, subscription__end_date__lte=now, subscription__end_date__gt=grace_start),
        EXPIRED: Q(is_active=True, subscription__isnull=False)
        & (Q(subscription__is_active=False) | paid_grace_over | trial_over),
    }[status]
