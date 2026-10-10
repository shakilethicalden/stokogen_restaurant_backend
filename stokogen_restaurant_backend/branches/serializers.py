from rest_framework import serializers

from branches.models import BranchModel, TableModel
from users_auth.models import BusinessModel, User
from users_auth.serializers import BusinessLiteSerializer, UserSerializer


def get_user_owned_business(user):
    try:
        return user.business_owner
    except BusinessModel.DoesNotExist:
        return None


class BranchSerializer(serializers.ModelSerializer):
    business = BusinessLiteSerializer(read_only=True)
    business_id = serializers.UUIDField(source="business.id", read_only=True)
    branch_manager = UserSerializer(read_only=True)
    branch_manager_id = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(),
        source="branch_manager",
        write_only=True,
        required=False,
        allow_null=True,
    )

    class Meta:
        model = BranchModel
        fields = (
            "id",
            "name",
            "business",
            "business_id",
            "address",
            "phone_number",
            "branch_manager",
            "branch_manager_id",
            "opening_time",
            "closing_time",
            "vat_tax_percentage",
            "map_url",
            "status",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "business", "business_id", "branch_manager", "created_at", "updated_at")

    def validate_branch_manager_id(self, value):
        if value and value.role == User.Role.SUPER_ADMIN:
            raise serializers.ValidationError("Super admin cannot be assigned as branch manager.")
        return value

    def validate(self, attrs):
        request = self.context.get("request")
        if request and request.user.role == User.Role.BUSINESS_ADMIN:
            try:
                business = request.user.business_owner
            except BusinessModel.DoesNotExist:
                raise serializers.ValidationError({"business": "Business admin has no business."})

            branch_manager = attrs.get("branch_manager")
            if branch_manager:
                manager_business = get_user_owned_business(branch_manager)
                employee_profile = getattr(branch_manager, "employee_profile", None)
                same_owner = manager_business and manager_business.id == business.id
                same_employee_business = employee_profile and employee_profile.business_id == business.id
                if not same_owner and not same_employee_business:
                    raise serializers.ValidationError(
                        {"branch_manager_id": "Branch manager must belong to your business."}
                    )
        return attrs


class TableSerializer(serializers.ModelSerializer):
    branch = BranchSerializer(read_only=True)
    branch_id = serializers.PrimaryKeyRelatedField(
        queryset=BranchModel.objects.all(),
        source="branch",
        write_only=True,
    )
    business_id = serializers.UUIDField(source="branch.business_id", read_only=True)

    class Meta:
        model = TableModel
        fields = (
            "id",
            "branch",
            "branch_id",
            "business_id",
            "table_number",
            "capacity",
            "status",
            "table_location",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "branch", "business_id", "created_at", "updated_at")

    def validate_branch_id(self, value):
        request = self.context.get("request")
        if request and request.user.role == User.Role.BUSINESS_ADMIN:
            try:
                business = request.user.business_owner
            except BusinessModel.DoesNotExist:
                raise serializers.ValidationError("Business admin has no business.")
            if value.business_id != business.id:
                raise serializers.ValidationError("Branch does not belong to your business.")
        return value

    def validate(self, attrs):
        branch = attrs.get("branch", getattr(self.instance, "branch", None))
        table_number = attrs.get("table_number", getattr(self.instance, "table_number", None))
        if branch and table_number:
            duplicate = TableModel.objects.filter(branch=branch, table_number__iexact=table_number)
            if self.instance:
                duplicate = duplicate.exclude(pk=self.instance.pk)
            if duplicate.exists():
                raise serializers.ValidationError(
                    {"table_number": "This table number already exists in this branch."}
                )
        return attrs
