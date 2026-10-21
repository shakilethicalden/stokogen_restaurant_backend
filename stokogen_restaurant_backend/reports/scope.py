"""Report access: which branches a user may see, and the shared query parameters."""
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from branches.models import BranchModel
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
