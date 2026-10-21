from datetime import timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework import serializers
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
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
    staff_id = serializers.SerializerMethodField()
    branch_id = serializers.SerializerMethodField()
    staff_role = serializers.SerializerMethodField()

    class Meta(UserSerializer.Meta):
        fields = UserSerializer.Meta.fields + (
            "business_id",
            "staff_id",
            "branch_id",
            "staff_role",
            "must_change_password",
        )
        read_only_fields = UserSerializer.Meta.read_only_fields + ("must_change_password",)

    def get_business_id(self, obj):
        business = getattr(obj, "business_owner", None)
        if business:
            return str(business.id)
        staff = getattr(obj, "staff_profile", None)
        return str(staff.business_id) if staff else None

    def get_staff_id(self, obj):
        staff = getattr(obj, "staff_profile", None)
        return str(staff.id) if staff else None

    def get_branch_id(self, obj):
        staff = getattr(obj, "staff_profile", None)
        return str(staff.branch_id) if staff and staff.branch_id else None

    def get_staff_role(self, obj):
        staff = getattr(obj, "staff_profile", None)
        return staff.role if staff else None


def get_tokens_for_user(user):
    refresh = RefreshToken.for_user(user)
    return {
        "refresh": str(refresh),
        "access": str(refresh.access_token),
    }


def calculate_subscription_end_date(plan):
    if plan.billing_cycle == PlanModel.BillingCycle.YEARLY:
        return timezone.now() + timedelta(days=365)
    return timezone.now() + timedelta(days=30)


class SuperAdminRegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8)
    password_confirm = serializers.CharField(write_only=True, min_length=8)

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "password",
            "password_confirm",
        )
        read_only_fields = ("id",)

    def validate_email(self, value):
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value

    def validate(self, attrs):
        if attrs["password"] != attrs["password_confirm"]:
            raise serializers.ValidationError({"password_confirm": "Passwords do not match."})
        return attrs

    def create(self, validated_data):
        validated_data.pop("password_confirm")
        password = validated_data.pop("password")
        user = User(**validated_data, role=User.Role.SUPER_ADMIN, is_staff=True, is_superuser=True)
        user.username = user.email
        user.set_password(password)
        user.save()
        return user


class BusinessAdminRegisterSerializer(serializers.Serializer):
    DEFAULT_PASSWORD = "12345678"

    email = serializers.EmailField()
    business_name = serializers.CharField(max_length=100)
    contact_person = serializers.CharField(max_length=100)
    business_address = serializers.CharField(max_length=200)
    business_phone_number = serializers.CharField(max_length=15)
    business_email = serializers.EmailField()
    business_website = serializers.URLField(required=False, allow_blank=True, allow_null=True)
    plan_id = serializers.PrimaryKeyRelatedField(
        queryset=PlanModel.objects.all(),
        source="plan",
        required=False,
        allow_null=True,
    )
    coupon_code = serializers.CharField(required=False, allow_blank=True, write_only=True)

    def validate_email(self, value):
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value

    def validate_business_name(self, value):
        if BusinessModel.objects.filter(name__iexact=value).exists():
            raise serializers.ValidationError("A business with this name already exists.")
        return value

    def validate_business_email(self, value):
        if BusinessModel.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("A business with this email already exists.")
        return value

    def validate_business_phone_number(self, value):
        if BusinessModel.objects.filter(phone_number=value).exists():
            raise serializers.ValidationError("A business with this phone number already exists.")
        return value

    def validate(self, attrs):
        plan = attrs.get("plan")
        coupon_code = attrs.get("coupon_code", "").strip().upper()
        coupon = None
        if coupon_code:
            if not plan:
                raise serializers.ValidationError({"coupon_code": "A plan_id is required when using a coupon."})
            coupon = CouponModel.objects.filter(code__iexact=coupon_code).prefetch_related("plans").first()
            if not coupon:
                raise serializers.ValidationError({"coupon_code": "Coupon not found."})
            if not coupon.is_available_for_plan(plan):
                raise serializers.ValidationError({"coupon_code": "Coupon is not available for this plan."})
        attrs["coupon"] = coupon
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        plan = validated_data.pop("plan", None)
        coupon = validated_data.pop("coupon", None)
        validated_data.pop("coupon_code", None)

        business_data = {
            "name": validated_data.pop("business_name"),
            "contact_person": validated_data.pop("contact_person"),
            "address": validated_data.pop("business_address"),
            "phone_number": validated_data.pop("business_phone_number"),
            "email": validated_data.pop("business_email"),
            "website": validated_data.pop("business_website", None) or None,
        }

        user = User(
            email=validated_data.pop("email"),
            role=User.Role.BUSINESS_ADMIN,
        )
        user.username = user.email
        user.set_password(self.DEFAULT_PASSWORD)
        user.must_change_password = True
        user.save()

        subscription = None
        if plan:
            discount_amount = coupon.calculate_discount(plan.price) if coupon else 0
            end_date = calculate_subscription_end_date(plan)
            subscription = SubscriptionModel.objects.create(
                user=user,
                plan=plan,
                coupon=coupon,
                original_price=plan.price,
                discount_amount=discount_amount,
                final_price=plan.price - discount_amount,
                end_date=end_date,
            )
            if coupon:
                coupon.used_count += 1
                coupon.save(update_fields=("used_count", "updated_at"))

        business = BusinessModel.objects.create(
            owner=user,
            created_by=self._get_created_by_user(user),
            plan=plan,
            subscription=subscription,
            **business_data,
        )

        self.user = user
        self.business = business
        self.subscription = subscription
        return business

    def _get_created_by_user(self, fallback_user):
        request = self.context.get("request")
        if request and request.user and request.user.is_authenticated:
            return request.user
        return fallback_user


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


def change_user_password(user, password):
    """Set a new password and sign the user out of every existing session."""
    user.set_password(password)
    user.must_change_password = False
    user.password_changed_at = timezone.now()
    user.save(update_fields=("password", "must_change_password", "password_changed_at"))
    for token in OutstandingToken.objects.filter(user=user, blacklistedtoken__isnull=True):
        BlacklistedToken.objects.get_or_create(token=token)


class NewPasswordMixin:
    def validate_new_password_pair(self, attrs, user):
        if attrs["new_password"] != attrs["new_password_confirm"]:
            raise serializers.ValidationError({"new_password_confirm": "Passwords do not match."})
        try:
            validate_password(attrs["new_password"], user)
        except DjangoValidationError as error:
            raise serializers.ValidationError({"new_password": list(error.messages)})


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()

    def validate(self, attrs):
        try:
            token = RefreshToken(attrs["refresh"])
        except TokenError:
            raise serializers.ValidationError({"refresh": "Invalid or expired refresh token."})
        if str(token.get("user_id")) != str(self.context["request"].user.pk):
            raise serializers.ValidationError({"refresh": "This refresh token belongs to another user."})
        attrs["token"] = token
        return attrs

    def save(self):
        self.validated_data["token"].blacklist()


class ChangePasswordSerializer(NewPasswordMixin, serializers.Serializer):
    old_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True)
    new_password_confirm = serializers.CharField(write_only=True)

    def validate(self, attrs):
        user = self.context["request"].user
        if not user.check_password(attrs["old_password"]):
            raise serializers.ValidationError({"old_password": "Current password is incorrect."})
        if attrs["old_password"] == attrs["new_password"]:
            raise serializers.ValidationError({"new_password": "New password must be different from the current password."})
        self.validate_new_password_pair(attrs, user)
        return attrs

    def save(self):
        user = self.context["request"].user
        change_user_password(user, self.validated_data["new_password"])
        return user


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()

    def save(self):
        user = User.objects.filter(email__iexact=self.validated_data["email"], is_active=True).first()
        if not user or not user.has_usable_password():
            return
        query = urlencode({
            "uid": urlsafe_base64_encode(force_bytes(user.pk)),
            "token": default_token_generator.make_token(user),
        })
        link = f"{settings.PASSWORD_RESET_URL}?{query}"
        minutes = settings.PASSWORD_RESET_TIMEOUT // 60
        send_mail(
            subject="Reset your Stokogen password",
            message=(
                f"We received a request to reset the password for {user.email}.\n\n"
                f"Open this link to choose a new password (valid for {minutes} minutes):\n{link}\n\n"
                "If you did not request this, you can ignore this email."
            ),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[user.email],
        )


class PasswordResetConfirmSerializer(NewPasswordMixin, serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()
    new_password = serializers.CharField(write_only=True)
    new_password_confirm = serializers.CharField(write_only=True)

    def validate(self, attrs):
        try:
            user = User.objects.get(pk=force_str(urlsafe_base64_decode(attrs["uid"])), is_active=True)
        except (User.DoesNotExist, ValueError, TypeError, OverflowError, DjangoValidationError):
            user = None
        if not user or not default_token_generator.check_token(user, attrs["token"]):
            raise serializers.ValidationError({"token": "This password reset link is invalid or has expired."})
        self.validate_new_password_pair(attrs, user)
        attrs["user"] = user
        return attrs

    def save(self):
        user = self.validated_data["user"]
        change_user_password(user, self.validated_data["new_password"])
        return user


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
    created_by = UserSerializer(read_only=True)
    subscription = SubscriptionSerializer(read_only=True)

    class Meta:
        model = BusinessModel
        fields = (
            "id",
            "name",
            "contact_person",
            "address",
            "phone_number",
            "email",
            "website",
            "subscription",
            "joined_date",
            "is_active",
            "created_by",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields
        
class BusinessLiteSerializer(serializers.ModelSerializer):
    user_details = UserSerializer(source="owner", read_only=True)
    class Meta:
        model = BusinessModel
        fields = (
            "id",
            "user_details",
            "name",
            "contact_person",
            "email",
            "phone_number",
            "is_active",
        )
        read_only_fields = fields


class BusinessSubscriptionChangeSerializer(serializers.Serializer):
    plan_id = serializers.PrimaryKeyRelatedField(queryset=PlanModel.objects.all(), source="plan")
    coupon_code = serializers.CharField(required=False, allow_blank=True, write_only=True)

    def validate(self, attrs):
        plan = attrs["plan"]
        coupon_code = attrs.get("coupon_code", "").strip().upper()
        coupon = None
        if coupon_code:
            coupon = CouponModel.objects.filter(code__iexact=coupon_code).prefetch_related("plans").first()
            if not coupon:
                raise serializers.ValidationError({"coupon_code": "Coupon not found."})
            if not coupon.is_available_for_plan(plan):
                raise serializers.ValidationError({"coupon_code": "Coupon is not available for this plan."})
        attrs["coupon"] = coupon
        return attrs

    @transaction.atomic
    def save(self, **kwargs):
        business = self.context["business"]
        plan = self.validated_data["plan"]
        coupon = self.validated_data.get("coupon")
        owner = business.owner
        if not owner:
            raise serializers.ValidationError({"business": "Business has no owner."})

        self.previous_subscription = business.subscription
        active_subscriptions = owner.subscriptions.filter(is_active=True)
        if self.previous_subscription:
            active_subscriptions = active_subscriptions.exclude(pk=self.previous_subscription.pk)
            self.previous_subscription.is_active = False
            self.previous_subscription.end_date = timezone.now()
            self.previous_subscription.save(update_fields=("is_active", "end_date"))
        active_subscriptions.update(is_active=False, end_date=timezone.now())

        discount_amount = coupon.calculate_discount(plan.price) if coupon else 0
        end_date = calculate_subscription_end_date(plan)
        self.subscription = SubscriptionModel.objects.create(
            user=owner,
            plan=plan,
            coupon=coupon,
            original_price=plan.price,
            discount_amount=discount_amount,
            final_price=plan.price - discount_amount,
            end_date=end_date,
        )
        if coupon:
            coupon.used_count += 1
            coupon.save(update_fields=("used_count", "updated_at"))

        business.plan = plan
        business.subscription = self.subscription
        business.save(update_fields=("plan", "subscription", "updated_at"))
        self.over_limit_usages = []
        return business


class BusinessSubscriptionBillingHistorySerializer(serializers.ModelSerializer):
    business_id = serializers.UUIDField(source="id")
    business_name = serializers.CharField(source="name")
    billing_history = serializers.SerializerMethodField()

    class Meta:
        model = BusinessModel
        fields = (
            "business_id",
            "business_name",
            "billing_history",
        )

    def get_billing_history(self, obj):
        if not obj.owner_id:
            return []
        subscriptions = (
            obj.owner.subscriptions.select_related("plan", "coupon", "user")
            .prefetch_related("plan__limits")
            .order_by("-start_date")
        )
        return SubscriptionSerializer(subscriptions, many=True, context=self.context).data
