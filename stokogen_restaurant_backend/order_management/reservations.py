"""Reservation time windows: overlap checks and which tables are held right now."""
from datetime import datetime, timedelta

from django.conf import settings
from django.utils import timezone

from order_management.models import ReservationModel

# A reservation may start slightly in the past, e.g. a walk-in entered a few minutes late.
PAST_GRACE = timedelta(minutes=15)


def hold_delta():
    return timedelta(minutes=settings.RESERVATION_HOLD_MINUTES)


def make_window(date, time, duration_minutes):
    start = timezone.make_aware(datetime.combine(date, time))
    return start, start + timedelta(minutes=duration_minutes)


def _active_around(local_date, **filters):
    # Windows can cross midnight, so look one day either side.
    return (
        ReservationModel.objects.filter(
            status__in=ReservationModel.ACTIVE_STATUSES,
            reservation_date__range=(local_date - timedelta(days=1), local_date + timedelta(days=1)),
            **filters,
        )
        .prefetch_related("tables")
        .distinct()
    )


def overlapping_reservations(table_ids, start, end, exclude_id=None):
    """Active reservations on any of the tables whose window overlaps [start, end)."""
    if not table_ids:
        return []
    queryset = _active_around(timezone.localtime(start).date(), tables__id__in=table_ids)
    if exclude_id:
        queryset = queryset.exclude(pk=exclude_id)
    return [reservation for reservation in queryset if reservation.starts_at < end and start < reservation.ends_at]


def held_reservations(at=None, **filters):
    """Active reservations whose hold window (start - hold until end) covers `at`."""
    at = at or timezone.now()
    hold = hold_delta()
    queryset = _active_around(timezone.localtime(at).date(), **filters)
    return [reservation for reservation in queryset if reservation.starts_at - hold <= at < reservation.ends_at]


def held_table_ids(branch_id, at=None):
    return {table.pk for reservation in held_reservations(at, branch_id=branch_id) for table in reservation.tables.all()}


def describe(reservation, table=None):
    start = timezone.localtime(reservation.starts_at)
    end = timezone.localtime(reservation.ends_at)
    label = f"Table {table.table_number}" if table else "Table"
    return f"{label} is reserved on {start:%Y-%m-%d} from {start:%H:%M} to {end:%H:%M}."


def conflict_details(reservation):
    return {
        "reservation_id": str(reservation.pk),
        "guest": reservation.customer.full_name if reservation.customer_id else reservation.guest_name,
        "starts_at": reservation.starts_at,
        "ends_at": reservation.ends_at,
    }
