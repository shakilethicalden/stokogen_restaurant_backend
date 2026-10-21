"""Report access: which branches a user may see, and the shared query parameters."""
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from branches.models import BranchModel
from core.access import INVENTORY, MANAGE, WAREHOUSE, has_role_access, staff_branch_ids
from users_auth.models import BusinessModel, User

# Staff roles per report; business admins see every report (see core.access).
SALES_ROLES = MANAGE
INVENTORY_ROLES = WAREHOUSE
PURCHASE_ROLES = INVENTORY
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
    if user.role != User.Role.SUPER_ADMIN and not has_role_access(user, allowed_roles):
        raise PermissionDenied("You do not have access to this report.")
    branches = BranchModel.objects.select_related("business").order_by("name")
    if user.role == User.Role.SUPER_ADMIN:
        if not params.get("branch_id") and not params.get("business_id"):
            raise serializers.ValidationError({"business_id": "Super admins must choose a business_id or branch_id."})
    elif user.role == User.Role.BUSINESS_ADMIN:
        business = BusinessModel.objects.filter(owner=user).first()
        branches = branches.filter(business=business) if business else branches.none()
    else:
        branches = branches.filter(pk__in=staff_branch_ids(user))
    if params.get("business_id"):
        branches = branches.filter(business_id=params["business_id"])
    if params.get("branch_id"):
        branches = branches.filter(pk=params["branch_id"])
        if not branches.exists():
            raise serializers.ValidationError({"branch_id": "This branch is not available for your account."})
    return list(branches)
