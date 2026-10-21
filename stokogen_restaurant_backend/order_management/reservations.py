"""Reservation time windows: overlap checks and which tables are held right now."""
from datetime import datetime, timedelta, timezone as dt_timezone

from django.conf import settings
from django.utils import timezone

from core.utils.timezones import branch_tz
from order_management.models import ReservationModel

# A reservation may start slightly in the past, e.g. a walk-in entered a few minutes late.
PAST_GRACE = timedelta(minutes=15)


def hold_delta():
    return timedelta(minutes=settings.RESERVATION_HOLD_MINUTES)


def make_window(branch, date, time, duration_minutes):
    """Aware start/end for a booking entered in the branch's local time."""
    start = timezone.make_aware(datetime.combine(date, time), branch_tz(branch))
    return start, start + timedelta(minutes=duration_minutes)


def _active_around(moment, **filters):
    # Reservation dates are local to each branch; two days either side covers every UTC offset
    # and windows that cross midnight.
    utc_date = timezone.localtime(moment, dt_timezone.utc).date()
    return (
        ReservationModel.objects.filter(
            status__in=ReservationModel.ACTIVE_STATUSES,
            reservation_date__range=(utc_date - timedelta(days=2), utc_date + timedelta(days=2)),
            **filters,
        )
        .select_related("branch", "branch__business", "customer")
        .prefetch_related("tables")
        .distinct()
    )


def overlapping_reservations(table_ids, start, end, exclude_id=None):
    """Active reservations on any of the tables whose window overlaps [start, end)."""
    if not table_ids:
        return []
    queryset = _active_around(start, tables__id__in=table_ids)
    if exclude_id:
        queryset = queryset.exclude(pk=exclude_id)
    return [reservation for reservation in queryset if reservation.starts_at < end and start < reservation.ends_at]


def held_reservations(at=None, **filters):
    """Active reservations whose hold window (start - hold until end) covers `at`."""
    at = at or timezone.now()
    hold = hold_delta()
    return [
        reservation for reservation in _active_around(at, **filters)
        if reservation.starts_at - hold <= at < reservation.ends_at
    ]


def held_table_ids(branch_id, at=None):
    return {table.pk for reservation in held_reservations(at, branch_id=branch_id) for table in reservation.tables.all()}


def describe(reservation, table=None):
    tz = branch_tz(reservation.branch)
    start = timezone.localtime(reservation.starts_at, tz)
    end = timezone.localtime(reservation.ends_at, tz)
    label = f"Table {table.table_number}" if table else "Table"
    return f"{label} is reserved on {start:%Y-%m-%d} from {start:%H:%M} to {end:%H:%M}."


def local_iso(reservation, value):
    return timezone.localtime(value, branch_tz(reservation.branch)).isoformat()


def conflict_details(reservation):
    return {
        "reservation_id": str(reservation.pk),
        "guest": reservation.customer.full_name if reservation.customer_id else reservation.guest_name,
        "starts_at": local_iso(reservation, reservation.starts_at),
        "ends_at": local_iso(reservation, reservation.ends_at),
    }
