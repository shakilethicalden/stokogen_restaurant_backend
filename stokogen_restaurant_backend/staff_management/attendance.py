"""Shift and attendance rules: access scope, matching a clock-in to a shift, and overlap checks."""
from datetime import timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from branches.models import BranchModel
from core.utils.periods import LocalPeriod
from core.utils.timezones import branch_localdate
from staff_management.models import AttendanceModel, ShiftModel, StaffModel
from users_auth.models import User


def managed_branches(user):
    """Branches whose shifts and attendance the user may manage."""
    branches = BranchModel.objects.filter(business__isnull=False)
    if user.role == User.Role.BUSINESS_ADMIN:
        return branches.filter(business__owner=user)
    if user.role == User.Role.MANAGER:
        return branches.filter(branch_manager__user=user, branch_manager__role="MANAGER", branch_manager__status="active")
    return branches.none()


def can_manage(user):
    return managed_branches(user).exists()


def active_staff_profile(user):
    staff = getattr(user, "staff_profile", None)
    if staff and staff.status == "active" and staff.branch_id:
        return staff
    return None


def visible_q(user):
    """Shifts or attendance the user may read: managed branches plus their own records."""
    if user.role == User.Role.SUPER_ADMIN:
        return Q()
    query = Q(branch__in=managed_branches(user))
    staff = active_staff_profile(user)
    if staff:
        query |= Q(staff=staff)
    return query


def manageable_staff(user):
    if user.role == User.Role.BUSINESS_ADMIN:
        return StaffModel.objects.filter(business__owner=user)
    return StaffModel.objects.filter(branch__in=managed_branches(user))


def overlapping_shifts(staff, starts_at, ends_at, exclude_pk=None):
    # Shift dates are local, so look one day either side and compare exact times.
    day = timezone.localtime(starts_at).date()
    candidates = ShiftModel.objects.filter(staff=staff, date__range=(day - timedelta(days=2), day + timedelta(days=1))).select_related("branch__business")
    if exclude_pk:
        candidates = candidates.exclude(pk=exclude_pk)
    return [shift for shift in candidates if shift.starts_at < ends_at and starts_at < shift.ends_at]


def overlapping_attendance(staff, clock_in, clock_out, exclude_pk=None):
    records = AttendanceModel.objects.filter(staff=staff)
    if exclude_pk:
        records = records.exclude(pk=exclude_pk)
    records = records.filter(Q(clock_out__isnull=True) | Q(clock_out__gt=clock_in))
    if clock_out:
        records = records.filter(clock_in__lt=clock_out)
    return records


def shift_for_clock_in(staff, now=None):
    """The staff member's shift that is running, or starts soon, and has no attendance yet."""
    now = now or timezone.now()
    early = timedelta(minutes=settings.CLOCK_IN_EARLY_MINUTES)
    today = branch_localdate(staff.branch)
    shifts = (
        ShiftModel.objects.filter(staff=staff, date__range=(today - timedelta(days=1), today + timedelta(days=1)))
        .exclude(attendance__isnull=False)
        .select_related("branch__business")
    )
    open_shifts = [shift for shift in shifts if shift.starts_at - early <= now < shift.ends_at]
    return min(open_shifts, key=lambda shift: abs(shift.starts_at - now), default=None)


def next_shift(staff, now=None):
    now = now or timezone.now()
    today = branch_localdate(staff.branch)
    shifts = ShiftModel.objects.filter(staff=staff, date__gte=today - timedelta(days=1)).select_related("branch__business")[:20]
    upcoming = [shift for shift in shifts if shift.ends_at > now]
    return min(upcoming, key=lambda shift: shift.starts_at, default=None)


def attendance_summary(user, params):
    """Per staff member: scheduled shifts, absences, lateness and time worked between two local dates."""
    shifts = ShiftModel.objects.filter(visible_q(user), date__range=(params["date_from"], params["date_to"]))
    records = AttendanceModel.objects.filter(visible_q(user))
    for field in ("branch_id", "staff_id"):
        if params.get(field):
            shifts = shifts.filter(**{field: params[field]})
            records = records.filter(**{field: params[field]})
    branches = list(BranchModel.objects.filter(Q(pk__in=records.values("branch_id")) | Q(pk__in=shifts.values("branch_id"))).select_related("business"))
    records = records.filter(LocalPeriod(branches, params["date_from"], params["date_to"]).q("branch", "clock_in"))

    now = timezone.now()
    rows = {}

    def row(staff):
        return rows.setdefault(staff.pk, {
            "staff": {"id": staff.pk, "full_name": staff.full_name, "role": staff.role},
            "scheduled_shifts": 0, "scheduled_minutes": 0, "attended_shifts": 0, "absent_shifts": 0,
            "late_count": 0, "late_minutes": 0, "left_early_count": 0,
            "attendance_records": 0, "worked_minutes": 0, "on_duty": False,
        })

    attended_shift_ids = set(AttendanceModel.objects.filter(shift__in=shifts).values_list("shift_id", flat=True))
    for shift in shifts.select_related("staff", "branch__business"):
        data = row(shift.staff)
        data["scheduled_shifts"] += 1
        data["scheduled_minutes"] += shift.scheduled_minutes
        if shift.pk in attended_shift_ids:
            data["attended_shifts"] += 1
        elif shift.ends_at <= now:
            data["absent_shifts"] += 1
    for record in records.select_related("staff", "shift__branch__business"):
        data = row(record.staff)
        data["attendance_records"] += 1
        data["worked_minutes"] += record.worked_minutes
        data["on_duty"] = data["on_duty"] or record.clock_out is None
        if record.late_minutes:
            data["late_count"] += 1
            data["late_minutes"] += record.late_minutes
        if record.left_early_minutes:
            data["left_early_count"] += 1
    return {
        "date_from": params["date_from"],
        "date_to": params["date_to"],
        "staff": sorted(rows.values(), key=lambda data: data["staff"]["full_name"]),
    }
