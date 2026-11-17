import logging
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from core.utils.currencies import DEFAULT_CURRENCY, currency_info, validate_currency
from core.utils.phone import calling_code_for_time_zone, validate_phone_country_code
from core.utils.mail import login_button, send_branded_email, send_in_background
from core.utils.timezones import UNSET_BUSINESS_ZONE, business_tz, request_time_zone, validate_time_zone
from core.utils.plan_limits import (
    PLAN_LIMIT_LABELS,
    PLAN_LIMIT_TYPES
)

from .account_emails import LEGACY_DEFAULT_PASSWORD, send_login_details, set_temporary_password
from .authentication import PASSWORD_STAMP_CLAIM, password_stamp
from .models import BusinessModel, CouponModel, PasswordOTPModel, PlanLimitModel, PlanModel, SubscriptionModel, User
from .otp import get_verified_otp, issue_otp, verify_otp
from .subscription_status import ACTIVE, business_for_user, subscription_state
from .subscriptions import calculate_subscription_end_date

logger = logging.getLogger(__name__)


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "username", "email", "role")
        read_only_fields = ("id", "role")


class SubscriptionStateSerializer(serializers.Serializer):
    status = serializers.CharField()
    plan_name = serializers.CharField(allow_null=True)
    is_trial = serializers.BooleanField()
    end_date = serializers.DateTimeField(allow_null=True)
    grace_ends_at = serializers.DateTimeField(allow_null=True)
    days_left = serializers.IntegerField(allow_null=True)
    read_only = serializers.BooleanField()
    suspension_reason = serializers.CharField(allow_null=True)


class TokenUserSerializer(UserSerializer):
    business_id = serializers.SerializerMethodField()
    subscription = serializers.SerializerMethodField()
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
            "subscription",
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

    def get_subscription(self, obj):
        if obj.role == User.Role.SUPER_ADMIN:
            return None
        return SubscriptionStateSerializer(subscription_state(business_for_user(obj))).data

    def get_staff_role(self, obj):
        staff = getattr(obj, "staff_profile", None)
        return staff.role if staff else None


def get_tokens_for_user(user):
    refresh = RefreshToken.for_user(user)
    refresh[PASSWORD_STAMP_CLAIM] = password_stamp(user)
    return {
        "refresh": str(refresh),
        "access": str(refresh.access_token),
    }


TRIAL_PLAN_ERROR = "The Trail plan can only be given as a free trial by a super admin."


def reject_trial_plan(plan):
    if plan and plan.is_trial_only:
        raise serializers.ValidationError({"plan_id": TRIAL_PLAN_ERROR})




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
    email = serializers.EmailField()
    business_name = serializers.CharField(max_length=100)
    contact_person = serializers.CharField(max_length=100)
    business_address = serializers.CharField(max_length=200)
    business_phone_number = serializers.CharField(max_length=15)
    business_email = serializers.EmailField()
    business_website = serializers.URLField(required=False, allow_blank=True, allow_null=True)
    # Omitted: the X-Timezone header of the registering device, otherwise UTC.
    time_zone = serializers.CharField(required=False, validators=[validate_time_zone])
    currency = serializers.CharField(required=False, default=DEFAULT_CURRENCY)
    # Optional: defaults to the dialling code of the time zone's country.
    phone_country_code = serializers.CharField(required=False, allow_blank=True, max_length=5)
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

    def validate_currency(self, value):
        return validate_currency(value)

    def validate_phone_country_code(self, value):
        return validate_phone_country_code(value)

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
        reject_trial_plan(plan)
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
            "time_zone": (
                validated_data.pop("time_zone", None) or request_time_zone(self.context.get("request")) or UNSET_BUSINESS_ZONE
            ),
            "currency": validated_data.pop("currency"),
        }
        business_data["phone_country_code"] = (
            validated_data.pop("phone_country_code", "") or calling_code_for_time_zone(business_data["time_zone"])
        )

        user = User(
            email=validated_data.pop("email"),
            role=User.Role.BUSINESS_ADMIN,
        )
        user.username = user.email
        password = set_temporary_password(user)
        user.save()
        send_login_details(user, password, business_data["name"], "business admin")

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
        if subscription:
            # The plan starts now; its invoice is emailed and waits for payment.
            from billing.emails import send_invoice_email
            from billing.models import AuditLog
            from billing.services import create_invoice, log_action

            actor = self.context.get("request").user if self.context.get("request") else None
            invoice = create_invoice(business=business, plan=plan, coupon=coupon, subscription=subscription, created_by=actor)
            log_action(actor, AuditLog.Action.INVOICE_CREATED, f"{business.name} signed up with {plan.name} ({invoice.number})",
                       business=business, target=invoice, total=invoice.total_amount)
            if invoice.status != invoice.Status.PAID:
                transaction.on_commit(lambda: send_in_background(send_invoice_email, invoice.pk))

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
        if attrs["password"] == LEGACY_DEFAULT_PASSWORD and not user.must_change_password:
            # Accounts made before temporary passwords were emailed share this password.
            user.must_change_password = True
            user.save(update_fields=("must_change_password",))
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


def get_active_user_by_email(email):
    return User.objects.filter(email__iexact=email, is_active=True).first()


class OTPCodeField(serializers.RegexField):
    def __init__(self, **kwargs):
        super().__init__(r"^\d{6}$", error_messages={"invalid": "Enter the 6-digit OTP."}, **kwargs)


class SetPasswordWithOTPSerializer(NewPasswordMixin, serializers.Serializer):
    """Final step: set the password using the token returned by OTP verification."""
    purpose = None

    verification_token = serializers.CharField()
    new_password = serializers.CharField(write_only=True)
    new_password_confirm = serializers.CharField(write_only=True)

    def get_user(self, attrs):
        raise NotImplementedError

    @transaction.atomic
    def save(self):
        # Password checks run only after the token is confirmed, so they reveal nothing without a valid OTP.
        data = self.validated_data
        user = self.get_user(data)
        otp = get_verified_otp(user, self.purpose, data["verification_token"])
        if user.check_password(data["new_password"]):
            raise serializers.ValidationError({"new_password": "New password must be different from the current password."})
        self.validate_new_password_pair(data, user)
        change_user_password(user, data["new_password"])
        otp.used_at = timezone.now()
        otp.save(update_fields=("used_at",))
        return user


class ChangePasswordOTPRequestSerializer(serializers.Serializer):
    def save(self):
        issue_otp(self.context["request"].user, PasswordOTPModel.Purpose.CHANGE)


class ChangePasswordOTPVerifySerializer(serializers.Serializer):
    otp = OTPCodeField()

    def save(self):
        return verify_otp(self.context["request"].user, PasswordOTPModel.Purpose.CHANGE, self.validated_data["otp"])


class ChangePasswordSerializer(SetPasswordWithOTPSerializer):
    purpose = PasswordOTPModel.Purpose.CHANGE

    def get_user(self, attrs):
        return self.context["request"].user


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()

    def save(self):
        user = get_active_user_by_email(self.validated_data["email"])
        if user and user.has_usable_password():
            issue_otp(user, PasswordOTPModel.Purpose.RESET)


class PasswordResetOTPVerifySerializer(serializers.Serializer):
    email = serializers.EmailField()
    otp = OTPCodeField()

    def save(self):
        user = get_active_user_by_email(self.validated_data["email"])
        return verify_otp(user, PasswordOTPModel.Purpose.RESET, self.validated_data["otp"])


class PasswordResetConfirmSerializer(SetPasswordWithOTPSerializer):
    purpose = PasswordOTPModel.Purpose.RESET

    email = serializers.EmailField()

    def get_user(self, attrs):
        return get_active_user_by_email(attrs["email"])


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
    # Plan prices are in the platform currency (PLATFORM_CURRENCY, INR), not the business's own currency.
    currency = serializers.SerializerMethodField()

    class Meta:
        model = PlanModel
        fields = (
            "id",
            "name",
            "billing_cycle",
            "description",
            "price",
            "currency",
            "plan_order_id",
            "limits",
            "created_at",
            "updated_at"
        )

    def get_currency(self, obj) -> dict:
        return currency_info(settings.PLATFORM_CURRENCY)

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
    granted_by = UserSerializer(read_only=True)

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
            "is_trial",
            "granted_by",
        )
        read_only_fields = fields


class BusinessSerializer(serializers.ModelSerializer):
    created_by = UserSerializer(read_only=True)
    subscription = SubscriptionSerializer(read_only=True)
    subscription_status = serializers.SerializerMethodField()
    currency_symbol = serializers.SerializerMethodField()
    phone_country_code = serializers.SerializerMethodField()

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
            "logo",
            "time_zone",
            "currency",
            "currency_symbol",
            "phone_country_code",
            "subscription",
            "subscription_status",
            "joined_date",
            "is_active",
            "created_by",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields
        
    def get_subscription_status(self, obj) -> str:
        return subscription_state(obj)["status"]

    def get_phone_country_code(self, obj) -> str:
        return obj.phone_country_code or calling_code_for_time_zone(obj.time_zone)

    def get_currency_symbol(self, obj) -> str:
        return currency_info(obj.currency)["symbol"]


class BusinessUpdateSerializer(serializers.ModelSerializer):
    """Profile fields a business admin can change. Plan and subscription change through change-subscription."""
    MAX_LOGO_BYTES = 2 * 1024 * 1024

    name = serializers.CharField(max_length=100)
    contact_person = serializers.CharField(max_length=100)
    address = serializers.CharField(max_length=200)
    phone_number = serializers.CharField(max_length=15)
    email = serializers.EmailField()
    time_zone = serializers.CharField(validators=[validate_time_zone])
    # Optional so clients that predate currency can still PUT the profile.
    currency = serializers.CharField(required=False)
    phone_country_code = serializers.CharField(required=False, allow_blank=True, max_length=5)
    logo = serializers.ImageField(required=False, allow_null=True)

    class Meta:
        model = BusinessModel
        fields = ("name", "contact_person", "address", "phone_number", "email", "website", "time_zone", "currency",
                  "phone_country_code", "logo", "is_active")
        validators = []

    def validate_is_active(self, value):
        if self.context["request"].user.role != User.Role.SUPER_ADMIN and value != self.instance.is_active:
            raise serializers.ValidationError("Only super admins can suspend or reactivate a business.")
        return value

    def validate_currency(self, value):
        return validate_currency(value)

    def validate_phone_country_code(self, value):
        return validate_phone_country_code(value)

    def validate_logo(self, value):
        if value and value.size > self.MAX_LOGO_BYTES:
            raise serializers.ValidationError("Logo must be 2 MB or smaller.")
        return value

    def validate(self, attrs):
        # Unique, case-insensitive, with readable errors instead of database errors.
        for field, lookup, label in (("name", "name__iexact", "name"), ("email", "email__iexact", "email"),
                                     ("phone_number", "phone_number", "phone number")):
            if field in attrs and BusinessModel.objects.filter(**{lookup: attrs[field]}).exclude(pk=self.instance.pk).exists():
                raise serializers.ValidationError({field: f"A business with this {label} already exists."})
        return attrs

    def update(self, instance, validated_data):
        if "logo" in validated_data and instance.logo and validated_data["logo"] != instance.logo:
            instance.logo.delete(save=False)
        return super().update(instance, validated_data)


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
            "time_zone",
            "currency",
            "is_active",
        )
        read_only_fields = fields


class SubscriptionPaymentSerializer(serializers.Serializer):
    """Money already received for the new subscription; recorded on its invoice straight away."""
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, min_value=Decimal("0.01"))
    method = serializers.ChoiceField(choices=(("UPI", "UPI"), ("BANK_TRANSFER", "Bank transfer"), ("CASH", "Cash"),
                                              ("CARD", "Card"), ("CHEQUE", "Cheque"), ("OTHER", "Other")))
    reference = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    paid_at = serializers.DateTimeField(required=False)
    note = serializers.CharField(required=False, allow_blank=True, default="")


class BusinessSubscriptionChangeSerializer(serializers.Serializer):
    plan_id = serializers.PrimaryKeyRelatedField(queryset=PlanModel.objects.all(), source="plan")
    coupon_code = serializers.CharField(required=False, allow_blank=True, write_only=True)
    # Optional: without it the invoice is left unpaid and emailed to the owner.
    payment = SubscriptionPaymentSerializer(required=False)

    def validate(self, attrs):
        plan = attrs["plan"]
        reject_trial_plan(plan)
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
        from billing.services import change_subscription

        business = self.context["business"]
        if not business.owner:
            raise serializers.ValidationError({"business": "Business has no owner."})
        self.previous_subscription, self.subscription, self.invoice = change_subscription(
            business, self.validated_data["plan"], self.validated_data.get("coupon"),
            user=self.context["request"].user, payment=self.validated_data.get("payment"),
        )
        self.over_limit_usages = []
        return business


class BusinessTrialGrantSerializer(serializers.Serializer):
    """A super admin gives a business a plan for free for a number of days."""
    plan_id = serializers.PrimaryKeyRelatedField(queryset=PlanModel.objects.all(), source="plan")
    days = serializers.IntegerField(min_value=1, required=False)

    def validate_days(self, value):
        from billing.platform import platform_settings

        maximum = platform_settings().trial_max_days
        if value > maximum:
            raise serializers.ValidationError(f"A trial can be at most {maximum} days.")
        return value

    def validate(self, attrs):
        business = self.context["business"]
        if not business.owner:
            raise serializers.ValidationError({"business": "Business has no owner."})
        current = business.subscription
        if current and not current.is_trial and subscription_state(business)["status"] == ACTIVE:
            raise serializers.ValidationError(
                {"business": "This business already has an active paid subscription. A trial can be given before it subscribes or after the subscription ends."}
            )
        if "days" not in attrs:
            from billing.platform import platform_settings

            attrs["days"] = platform_settings().trial_default_days
        return attrs

    @transaction.atomic
    def save(self, **kwargs):
        business = self.context["business"]
        plan, days = self.validated_data["plan"], self.validated_data["days"]
        now = timezone.now()
        self.previous_subscription = business.subscription
        # A new trial replaces whatever the business had; running subscriptions end now.
        running = business.owner.subscriptions.filter(is_active=True)
        running.filter(Q(end_date__isnull=True) | Q(end_date__gt=now)).update(end_date=now)
        running.update(is_active=False)
        self.subscription = SubscriptionModel.objects.create(
            user=business.owner, plan=plan, original_price=0, discount_amount=0, final_price=0,
            end_date=now + timedelta(days=days), is_trial=True, granted_by=self.context["request"].user,
        )
        business.plan = plan
        business.subscription = self.subscription
        business.save(update_fields=("plan", "subscription", "updated_at"))
        subscription = self.subscription
        from billing.models import AuditLog
        from billing.services import log_action

        log_action(self.context["request"].user, AuditLog.Action.TRIAL_GRANTED,
                   f"{business.name}: {days}-day {plan.name} trial", business=business, target=subscription, days=days, plan=plan.name)
        transaction.on_commit(lambda: send_in_background(send_trial_email, business, subscription))
        return business


def send_trial_email(business, subscription):
    if not business.owner.email:
        return
    end = timezone.localtime(subscription.end_date, business_tz(business))
    plan = subscription.plan.name
    days = round((subscription.end_date - subscription.start_date).total_seconds() / 86400)
    try:
        send_branded_email(
            f"Your free {plan} trial has started",
            f"{business.name} now has a free trial of the {plan} plan until {end:%Y-%m-%d %H:%M}.\n\n"
            "Choose a plan before it ends to keep full access. When the trial ends your data stays safe but becomes "
            "read-only until you subscribe.",
            [business.owner.email],
            tone="success", eyebrow="Free trial", heading=f"Your free {plan} trial has started",
            preheader=f"Full access to the {plan} plan until {end:%d %b %Y}.",
            paragraphs=[f"{business.name} now has full access to the {plan} plan, free of charge."],
            details=[
                {"label": "Business", "value": business.name},
                {"label": "Plan", "value": plan},
                {"label": "Length", "value": f"{days} day{'s' if days != 1 else ''}"},
                {"label": "Trial ends", "value": f"{end:%d %b %Y, %I:%M %p}", "highlight": True},
            ],
            button=login_button("Open Stokogen"),
            note="Choose a plan before the trial ends to keep full access. When it ends your data stays safe "
                 "but becomes read-only until you subscribe.",
        )
    except Exception:
        logger.exception("Could not send the trial email for business %s", business.pk)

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
