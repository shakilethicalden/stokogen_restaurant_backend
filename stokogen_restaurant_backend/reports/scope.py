"""Who can see which branches, and the local date range of a report."""
from datetime import datetime, time, timedelta

from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from branches.models import BranchModel
from core.utils.timezones import branch_localdate, branch_tz
from users_auth.models import BusinessModel, User

SALES_ROLES = (User.Role.BUSINESS_ADMIN, User.Role.MANAGER)
INVENTORY_ROLES = SALES_ROLES + (User.Role.INVENTORY_MANAGER, User.Role.WAREHOUSE_INCHARGE)
MAX_RANGE_DAYS = 366


class ReportQuerySerializer(serializers.Serializer):
    branch_id = serializers.UUIDField(required=False)
    business_id = serializers.UUIDField(required=False)
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    group_by = serializers.ChoiceField(choices=("day", "week", "month"), default="day")
    limit = serializers.IntegerField(min_value=1, max_value=50, default=10)
    sort = serializers.ChoiceField(choices=("quantity", "revenue"), default="quantity")

    def validate(self, attrs):
        date_from, date_to = attrs.get("date_from"), attrs.get("date_to")
        if bool(date_from) != bool(date_to):
            raise serializers.ValidationError({"date_from": "Send both date_from and date_to, or neither."})
        if date_from and date_from > date_to:
            raise serializers.ValidationError({"date_from": "date_from cannot be after date_to."})
        if date_from and (date_to - date_from).days >= MAX_RANGE_DAYS:
            raise serializers.ValidationError({"date_to": f"The date range cannot be longer than {MAX_RANGE_DAYS} days."})
        return attrs


def report_branches(user, params, allowed_roles):
    """Branches the user may report on, narrowed by branch_id / business_id."""
    if user.role not in allowed_roles + (User.Role.SUPER_ADMIN,):
        raise PermissionDenied("You do not have access to this report.")
    branches = BranchModel.objects.select_related("business").order_by("name")
    if user.role == User.Role.SUPER_ADMIN:
        if not params.get("branch_id") and not params.get("business_id"):
            raise serializers.ValidationError({"business_id": "Super admins must choose a business_id or branch_id."})
    elif user.role == User.Role.BUSINESS_ADMIN:
        business = BusinessModel.objects.filter(owner=user).first()
        branches = branches.filter(business=business) if business else branches.none()
    else:
        staff = getattr(user, "staff_profile", None)
        if not staff or staff.status != "active" or not staff.branch_id:
            raise PermissionDenied("You do not have access to this report.")
        branches = branches.filter(pk=staff.branch_id)
    if params.get("business_id"):
        branches = branches.filter(business_id=params["business_id"])
    if params.get("branch_id"):
        branches = branches.filter(pk=params["branch_id"])
        if not branches.exists():
            raise serializers.ValidationError({"branch_id": "This branch is not available for your account."})
    return list(branches)


class ReportPeriod:
    """A date range in each branch's own local time. Without dates, the last `default_days` days."""

    def __init__(self, branches, date_from=None, date_to=None, default_days=30, days_back=0):
        self.branches = branches
        self.date_from, self.date_to = date_from, date_to
        self.default_days, self.days_back = default_days, days_back

    def dates(self, branch):
        if self.date_from:
            return self.date_from, self.date_to
        date_to = branch_localdate(branch) - timedelta(days=self.days_back)
        return date_to - timedelta(days=self.default_days - 1), date_to

    def bounds(self, branch):
        date_from, date_to = self.dates(branch)
        tz = branch_tz(branch)
        start = timezone.make_aware(datetime.combine(date_from, time.min), tz)
        end = timezone.make_aware(datetime.combine(date_to + timedelta(days=1), time.min), tz)
        return start, end

    def q(self, branch_field="branch", time_field="created_at"):
        query = Q(pk__in=[])
        for branch in self.branches:
            start, end = self.bounds(branch)
            query |= Q(**{branch_field: branch, f"{time_field}__gte": start, f"{time_field}__lt": end})
        return query

    def date_q(self, branch_field="branch", date_field="purchase_date"):
        query = Q(pk__in=[])
        for branch in self.branches:
            date_from, date_to = self.dates(branch)
            query |= Q(**{branch_field: branch, f"{date_field}__range": (date_from, date_to)})
        return query

    def describe(self):
        if self.date_from:
            return {"date_from": self.date_from, "date_to": self.date_to}
        if not self.branches:
            return {"date_from": None, "date_to": None}
        # Branch zones can differ by a day; report the first branch's local dates.
        date_from, date_to = self.dates(self.branches[0])
        return {"date_from": date_from, "date_to": date_to}
