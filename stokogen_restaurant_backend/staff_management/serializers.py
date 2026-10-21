from rest_framework import serializers

from branches.models import BranchModel
from staff_management.models import StaffModel
from users_auth.models import User


class StaffSerializer(serializers.ModelSerializer):
    DEFAULT_PASSWORD = "12345678"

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

        user_duplicate = User.objects.filter(email__iexact=email) | User.objects.filter(username__iexact=email)
        if self.instance and self.instance.user_id:
            user_duplicate = user_duplicate.exclude(pk=self.instance.user_id)
        if user_duplicate.exists():
            raise serializers.ValidationError({"email": "A user with this email already exists."})

        attrs["business"] = business
        return attrs

    def create(self, validated_data):
        email = validated_data["email"]
        role = validated_data.get("role", StaffModel.Role.WAITER)
        status = validated_data.get("status", "active")
        user = User(email=email, username=email, role=role, is_active=status == "active", must_change_password=True)
        user.set_password(self.DEFAULT_PASSWORD)
        user.save()
        return StaffModel.objects.create(user=user, **validated_data)

    def update(self, instance, validated_data):
        staff = super().update(instance, validated_data)
        if staff.user_id:
            update_fields = []
            if staff.user.email != staff.email:
                staff.user.email = staff.email
                staff.user.username = staff.email
                update_fields.extend(("email", "username"))
            if staff.user.role != staff.role:
                staff.user.role = staff.role
                update_fields.append("role")
            is_active = staff.status == "active"
            if staff.user.is_active != is_active:
                staff.user.is_active = is_active
                update_fields.append("is_active")
            if update_fields:
                staff.user.save(update_fields=update_fields)
        return staff
