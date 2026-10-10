from datetime import timedelta

from django.contrib.auth import authenticate
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework_simplejwt.tokens import RefreshToken

from core.utils.plan_limits import (
    PLAN_LIMIT_LABELS,
    PLAN_LIMIT_TYPES
)

from .models import BusinessModel, CouponModel, PlanLimitModel, PlanModel, SubscriptionModel, User


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "username", "email", "role")
        read_only_fields = ("id", "role")


class TokenUserSerializer(UserSerializer):
    business_id = serializers.SerializerMethodField()
    employee_id = serializers.SerializerMethodField()
    branch_id = serializers.SerializerMethodField()
    employee_role = serializers.SerializerMethodField()

    class Meta(UserSerializer.Meta):
        fields = UserSerializer.Meta.fields + (
            "business_id",
            "employee_id",
            "branch_id",
            "employee_role",
        )

    def get_business_id(self, obj):
        business = getattr(obj, "business_owner", None)
        if business:
            return str(business.id)
        employee = getattr(obj, "employee_profile", None)
        return str(employee.business_id) if employee else None

    def get_employee_id(self, obj):
        employee = getattr(obj, "employee_profile", None)
        return str(employee.id) if employee else None

    def get_branch_id(self, obj):
        employee = getattr(obj, "employee_profile", None)
        return str(employee.branch_id) if employee and employee.branch_id else None

    def get_employee_role(self, obj):
        employee = getattr(obj, "employee_profile", None)
        return employee.role.name if employee and employee.role_id else None


def get_tokens_for_user(user):
    refresh = RefreshToken.for_user(user)
    return {
        "refresh": str(refresh),
        "access": str(refresh.access_token),
    }


class SuperAdminRegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8)
    password_confirm = serializers.CharField(write_only=True, min_length=8)

    class Meta:
        model = User
        fields = (
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "password",
            "password_confirm",
        )
        read_only_fields = ("id",)

    def validate(self, attrs):
        if attrs["password"] != attrs["password_confirm"]:
            raise serializers.ValidationError({"password_confirm": "Passwords do not match."})
        return attrs

    def create(self, validated_data):
        validated_data.pop("password_confirm")
        password = validated_data.pop("password")
        user = User(**validated_data, role=User.Role.SUPER_ADMIN, is_staff=True, is_superuser=True)
        user.set_password(password)
        user.save()
        return user


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)

    def validate(self, attrs):
        user = authenticate(
            request=self.context.get("request"),
            username=attrs["email"],
            password=attrs["password"],
        )
        if not user:
            raise serializers.ValidationError("Invalid email or password.")
        if not user.is_active:
            raise serializers.ValidationError("This account is inactive.")
        attrs["user"] = user
        return attrs


class PlanLimitSerializer(serializers.ModelSerializer):
    code = serializers.ChoiceField(choices=PLAN_LIMIT_TYPES)
    plan_id = serializers.PrimaryKeyRelatedField(
        queryset=PlanModel.objects.all(),
        source="plan",
        write_only=True,
        required=False,
    )
    plan_name = serializers.CharField(source="plan.name", read_only=True)
    label = serializers.CharField(read_only=True)
    is_unlimited = serializers.SerializerMethodField()

    class Meta:
        model = PlanLimitModel
        fields = (
            "id",
            "plan_id",
            "plan_name",
            "code",
            "label",
            "limit_value",
            "is_unlimited"
        )
        read_only_fields = ("id", "plan_name", "is_unlimited", "created_at", "updated_at")
        validators = []

    def get_is_unlimited(self, obj):
        return obj.limit_value is None

    def validate(self, attrs):
        if not self.instance and not getattr(self, "parent", None) and "plan" not in attrs:
            raise serializers.ValidationError({"plan_id": "This field is required."})
        plan = attrs.get("plan", getattr(self.instance, "plan", None))
        code = attrs.get("code", getattr(self.instance, "code", None))
        if plan and code and not getattr(self, "parent", None):
            duplicate = PlanLimitModel.objects.filter(plan=plan, code=code)
            if self.instance:
                duplicate = duplicate.exclude(pk=self.instance.pk)
            if duplicate.exists():
                raise serializers.ValidationError({"code": "This limit code already exists for this plan."})
        return attrs



class PlanSerializer(serializers.ModelSerializer):
    limits = PlanLimitSerializer(many=True, required=False)

    class Meta:
        model = PlanModel
        fields = (
            "id",
            "name",
            "billing_cycle",
            "description",
            "price",
            "plan_order_id",
            "limits",
            "created_at",
            "updated_at"
        )

    def validate(self, attrs):
        limits = attrs.get("limits")
        if limits is not None:
            seen_codes = set()
            for limit_data in limits:
                code = limit_data["code"]
                if code in seen_codes:
                    raise serializers.ValidationError({"limits": f"Duplicate limit code: {code}"})
                seen_codes.add(code)

        return attrs

    def _sync_limits(self, plan, limits):
        if limits is None:
            return

        seen_codes = set()
        for limit_data in limits:
            code = limit_data["code"]
            seen_codes.add(code)
            PlanLimitModel.objects.update_or_create(
                plan=plan,
                code=code,
                defaults={
                    "label": PLAN_LIMIT_LABELS[code],
                    "limit_value": limit_data.get("limit_value"),
                },
            )

        plan.limits.exclude(code__in=seen_codes).delete()


    @transaction.atomic
    def create(self, validated_data):
        limits = validated_data.pop("limits", None)
        plan = super().create(validated_data)
        self._sync_limits(plan, limits)
        return plan

    @transaction.atomic
    def update(self, instance, validated_data):
        limits = validated_data.pop("limits", None)
        plan = super().update(instance, validated_data)
        self._sync_limits(plan, limits)
        return plan


class CouponSerializer(serializers.ModelSerializer):
    plans = PlanSerializer(many=True, read_only=True)
    plan_ids = serializers.PrimaryKeyRelatedField(
        queryset=PlanModel.objects.all(),
        source="plans",
        many=True,
        write_only=True,
        required=False,
    )
    applies_to_all_plans = serializers.SerializerMethodField()

    class Meta:
        model = CouponModel
        fields = (
            "id",
            "code",
            "description",
            "discount_type",
            "discount_value",
            "plans",
            "plan_ids",
            "applies_to_all_plans",
            "valid_from",
            "valid_until",
            "usage_limit",
            "used_count",
            "is_active",
            "created_by",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "plans", "applies_to_all_plans", "used_count", "created_by", "created_at", "updated_at")
        extra_kwargs = {
            "description": {"required": False},
            "valid_from": {"required": False},
            "valid_until": {"required": False},
            "usage_limit": {"required": False},
        }

    def get_applies_to_all_plans(self, obj):
        return not obj.plans.exists()

    def validate_code(self, value):
        code = value.strip().upper()
        duplicate = CouponModel.objects.filter(code__iexact=code)
        if self.instance:
            duplicate = duplicate.exclude(pk=self.instance.pk)
        if duplicate.exists():
            raise serializers.ValidationError("A coupon with this code already exists.")
        return code

    def validate(self, attrs):
        discount_type = attrs.get("discount_type", getattr(self.instance, "discount_type", None))
        discount_value = attrs.get("discount_value", getattr(self.instance, "discount_value", None))
        valid_from = attrs.get("valid_from", getattr(self.instance, "valid_from", None))
        valid_until = attrs.get("valid_until", getattr(self.instance, "valid_until", None))

        if discount_value is not None and discount_value <= 0:
            raise serializers.ValidationError({"discount_value": "Discount value must be greater than zero."})
        if discount_type == CouponModel.DiscountType.PERCENTAGE and discount_value and discount_value > 100:
            raise serializers.ValidationError({"discount_value": "Percentage discount cannot be greater than 100."})
        if valid_from and valid_until and valid_from > valid_until:
            raise serializers.ValidationError({"valid_from": "valid_from cannot be after valid_until."})
        return attrs

    def create(self, validated_data):
        plans = validated_data.pop("plans", [])
        validated_data["created_by"] = self.context["request"].user
        coupon = CouponModel.objects.create(**validated_data)
        coupon.plans.set(plans)
        return coupon

    def update(self, instance, validated_data):
        plans = validated_data.pop("plans", None)
        coupon = super().update(instance, validated_data)
        if plans is not None:
            coupon.plans.set(plans)
        return coupon


class CouponValidateSerializer(serializers.Serializer):
    code = serializers.CharField()
    plan_id = serializers.PrimaryKeyRelatedField(queryset=PlanModel.objects.all(), source="plan")

    def validate_code(self, value):
        return value.strip().upper()

    def validate(self, attrs):
        code = attrs["code"]
        plan = attrs["plan"]
        coupon = CouponModel.objects.filter(code__iexact=code).prefetch_related("plans").first()
        if not coupon:
            raise serializers.ValidationError({"code": "Coupon not found."})
        if not coupon.is_available_for_plan(plan):
            raise serializers.ValidationError({"code": "Coupon is not available for this plan."})
        attrs["coupon"] = coupon
        attrs["discount_amount"] = coupon.calculate_discount(plan.price)
        attrs["final_price"] = plan.price - attrs["discount_amount"]
        return attrs


class SubscriptionSerializer(serializers.ModelSerializer):
    plan = PlanSerializer(read_only=True)
    user = UserSerializer(read_only=True)
    coupon = CouponSerializer(read_only=True)

    class Meta:
        model = SubscriptionModel
        fields = (
            "id",
            "user",
            "plan",
            "coupon",
            "original_price",
            "discount_amount",
            "final_price",
            "start_date",
            "end_date",
            "is_active",
        )
        read_only_fields = fields


class BusinessSerializer(serializers.ModelSerializer):
    owner = UserSerializer(read_only=True)
    created_by = UserSerializer(read_only=True)
    plan = PlanSerializer(read_only=True)
    subscription = SubscriptionSerializer(read_only=True)

    class Meta:
        model = BusinessModel
        fields = (
            "id",
            "owner",
            "created_by",
            "name",
            "address",
            "phone_number",
            "email",
            "website",
            "plan",
            "subscription",
            "joined_date",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class BusinessSubscriptionBillingHistorySerializer(serializers.ModelSerializer):
    business_id = serializers.UUIDField(source="id")
    business_name = serializers.CharField(source="name")
    owner = UserSerializer(read_only=True)
    current_plan = PlanSerializer(source="plan", read_only=True)
    billing_history = serializers.SerializerMethodField()

    class Meta:
        model = BusinessModel
        fields = (
            "business_id",
            "business_name",
            "owner",
            "current_plan",
            "billing_history",
        )

    def get_billing_history(self, obj):
        if not obj.owner_id:
            return []
        subscriptions = (
            obj.owner.subscriptions.select_related("plan", "coupon", "user")
            .prefetch_related("plan__limits", "plan__features")
            .order_by("-start_date")
        )
        return SubscriptionSerializer(subscriptions, many=True, context=self.context).data
