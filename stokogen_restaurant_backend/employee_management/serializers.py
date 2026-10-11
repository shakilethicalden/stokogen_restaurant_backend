from rest_framework import serializers

from branches.models import BranchModel
from employee_management.models import StaffModel
from users_auth.models import User


class StaffSerializer(serializers.ModelSerializer):
    business_id = serializers.UUIDField(read_only=True)
    branch_id = serializers.PrimaryKeyRelatedField(
        source="branch", queryset=BranchModel.objects.all(), required=False, allow_null=True
    )
    user_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = StaffModel
        fields = (
            "id", "user_id", "full_name", "business_id", "branch_id", "email",
            "phone", "join_date", "role", "status", "created_at", "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate(self, attrs):
        user = self.context["request"].user
        branch = attrs.get("branch", getattr(self.instance, "branch", None))
        if user.role == User.Role.BUSINESS_ADMIN:
            business = user.business_owner
            if branch and branch.business_id != business.pk:
                raise serializers.ValidationError({"branch_id": "Branch must belong to your business."})
        else:
            if not branch or not BranchModel.objects.filter(
                pk=branch.pk, branch_manager__user=user, branch_manager__role="MANAGER",
                branch_manager__status="active", business__isnull=False,
            ).exists():
                raise serializers.ValidationError({"branch_id": "Select a branch that you manage."})
            business = branch.business

        if self.instance and self.instance.business_id != business.pk:
            raise serializers.ValidationError({"branch_id": "Staff cannot be moved to another business."})

        email = attrs.get("email", getattr(self.instance, "email", None))
        duplicate = StaffModel.objects.filter(business=business, email__iexact=email)
        if self.instance:
            duplicate = duplicate.exclude(pk=self.instance.pk)
        if duplicate.exists():
            raise serializers.ValidationError({"email": "Staff with this email already exists in this business."})
        attrs["business"] = business
        return attrs
