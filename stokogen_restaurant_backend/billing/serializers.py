import copy
from decimal import Decimal
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from billing.models import Announcement, AuditLog, Invoice, InvoicePayment, PlatformSettings
from billing.platform import EffectiveSettings, platform_currency, platform_today
from users_auth.models import BusinessModel, CouponModel, PlanModel, User

MAX_RANGE_DAYS = 731


def _parse_day_list(value):
    try:
        days = [int(part) for part in value.split(",") if part.strip()]
    except ValueError:
        raise serializers.ValidationError("Use whole numbers separated by commas, e.g. 7,3,1.")
    return ",".join(str(day) for day in days)


class PeriodQuerySerializer(serializers.Serializer):
    """date_from/date_to in the platform time zone. Without them: the current month so far."""
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    months = serializers.IntegerField(required=False, min_value=1, max_value=36, default=12)
    renewal_days = serializers.IntegerField(required=False, min_value=1, max_value=365, default=30)

    def validate(self, attrs):
        date_from, date_to = attrs.get("date_from"), attrs.get("date_to")
        if bool(date_from) != bool(date_to):
            raise serializers.ValidationError({"date_from": "Send both date_from and date_to, or neither."})
        if not date_from:
            date_to = platform_today()
            date_from = date_to.replace(day=1)
        if date_from > date_to:
            raise serializers.ValidationError({"date_from": "date_from cannot be after date_to."})
        if (date_to - date_from).days >= MAX_RANGE_DAYS:
            raise serializers.ValidationError({"date_to": f"The date range cannot be longer than {MAX_RANGE_DAYS} days."})
        attrs["date_from"], attrs["date_to"] = date_from, date_to
        return attrs


class MiniBusinessSerializer(serializers.ModelSerializer):
    owner_email = serializers.EmailField(source="owner.email", read_only=True, allow_null=True)

    class Meta:
        model = BusinessModel
        fields = ("id", "name", "email", "owner_email")


class MiniUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "email")


class InvoicePaymentSerializer(serializers.ModelSerializer):
    method_display = serializers.CharField(source="get_method_display", read_only=True)
    recorded_by = MiniUserSerializer(read_only=True)
    invoice_id = serializers.UUIDField(source="invoice.id", read_only=True)
    invoice_number = serializers.CharField(source="invoice.number", read_only=True)
    business = MiniBusinessSerializer(source="invoice.business", read_only=True)

    class Meta:
        model = InvoicePayment
        fields = ("id", "invoice_id", "invoice_number", "business", "kind", "amount", "method", "method_display", "reference",
                  "paid_at", "note", "recorded_by", "created_at")
        read_only_fields = fields


class InvoiceSerializer(serializers.ModelSerializer):
    business = MiniBusinessSerializer(read_only=True)
    plan = serializers.SerializerMethodField()
    coupon_code = serializers.CharField(source="coupon.code", read_only=True, allow_null=True)
    subscription_id = serializers.UUIDField(read_only=True, allow_null=True)
    net_paid = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    balance_due = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    is_overdue = serializers.BooleanField(read_only=True)
    currency_symbol = serializers.SerializerMethodField()
    payments = serializers.SerializerMethodField()
    created_by = MiniUserSerializer(read_only=True)

    class Meta:
        model = Invoice
        fields = ("id", "number", "kind", "status", "business", "plan", "coupon_code", "subscription_id", "billing_cycle",
                  "period_start", "period_end", "original_amount", "discount_amount", "total_amount", "amount_paid",
                  "amount_refunded", "net_paid", "balance_due", "currency", "currency_symbol", "issued_at", "due_date",
                  "is_overdue", "paid_at", "note", "void_reason", "payments", "created_by", "created_at", "updated_at")
        read_only_fields = fields

    def get_plan(self, obj) -> dict:
        return {"id": str(obj.plan_id), "name": obj.plan.name, "billing_cycle": obj.plan.billing_cycle}

    def get_currency_symbol(self, obj) -> str:
        return platform_currency()["symbol"]

    def get_payments(self, obj) -> list:
        rows = obj.payments.all()
        return [{"id": str(p.id), "kind": p.kind, "amount": f"{p.amount:.2f}", "method": p.method,
                 "method_display": p.get_method_display(), "reference": p.reference, "paid_at": p.paid_at, "note": p.note}
                for p in rows]


class PaymentInputSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, min_value=Decimal("0.01"))
    method = serializers.ChoiceField(choices=InvoicePayment.Method.choices)
    reference = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    paid_at = serializers.DateTimeField(required=False)
    note = serializers.CharField(required=False, allow_blank=True, default="")

    def validate_paid_at(self, value):
        if value > timezone.now() + timedelta(minutes=5):
            raise serializers.ValidationError("paid_at cannot be in the future.")
        return value


class RefundInputSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, min_value=Decimal("0.01"))
    method = serializers.ChoiceField(choices=InvoicePayment.Method.choices)
    reference = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    # When the money went back; like payments, it can be backdated but not in the future. Default: now.
    paid_at = serializers.DateTimeField(required=False)
    note = serializers.CharField(required=False, allow_blank=True, default="")
    end_subscription = serializers.BooleanField(default=False)

    validate_paid_at = PaymentInputSerializer.validate_paid_at


class ReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500)


class PlanRequestSerializer(serializers.Serializer):
    plan_id = serializers.PrimaryKeyRelatedField(queryset=PlanModel.objects.all(), source="plan")
    coupon_code = serializers.CharField(required=False, allow_blank=True)

    def validate(self, attrs):
        from users_auth.serializers import reject_trial_plan

        plan = attrs["plan"]
        reject_trial_plan(plan)
        business = self.context["business"]
        if business.invoices.filter(kind=Invoice.Kind.PLAN_REQUEST, status__in=Invoice.OPEN_STATUSES).exists():
            raise serializers.ValidationError({"plan_id": "You already have an open plan request. Pay or cancel it first."})
        code = attrs.pop("coupon_code", "").strip()
        coupon = None
        if code:
            coupon = CouponModel.objects.filter(code__iexact=code).prefetch_related("plans").first()
            if not coupon:
                raise serializers.ValidationError({"coupon_code": "Coupon not found."})
            if not coupon.is_available_for_plan(plan):
                raise serializers.ValidationError({"coupon_code": "Coupon is not available for this plan."})
        attrs["coupon"] = coupon
        return attrs


class ExtendSerializer(serializers.Serializer):
    days = serializers.IntegerField(min_value=1, max_value=365)
    reason = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class PlatformSettingsSerializer(serializers.ModelSerializer):
    """Writes the stored values (null/"" = server default); reads both the effective and the stored values."""
    effective = serializers.SerializerMethodField()
    currency = serializers.SerializerMethodField()
    updated_by = MiniUserSerializer(read_only=True)

    class Meta:
        model = PlatformSettings
        fields = ("trial_default_days", "trial_max_days", "grace_days", "reminder_days", "invoice_due_days",
                  "invoice_reminder_days", "company_name", "company_address", "company_email", "company_phone", "tax_id",
                  "payment_instructions", "currency", "effective", "updated_by", "updated_at")
        read_only_fields = ("currency", "effective", "updated_by", "updated_at")
        extra_kwargs = {"trial_default_days": {"min_value": 1, "max_value": 365}, "trial_max_days": {"min_value": 1, "max_value": 365},
                        "grace_days": {"max_value": 60}, "invoice_due_days": {"max_value": 90}}

    def validate_reminder_days(self, value):
        return _parse_day_list(value) if value else ""

    def validate_invoice_reminder_days(self, value):
        return _parse_day_list(value) if value else ""

    def validate(self, attrs):
        # Check the values as they will be after this change, with server defaults filled in.
        merged = copy.copy(self.instance)
        for field, value in attrs.items():
            setattr(merged, field, value)
        effective = EffectiveSettings(merged)
        if effective.trial_default_days > effective.trial_max_days:
            raise serializers.ValidationError({"trial_default_days": "The default trial cannot be longer than the maximum trial."})
        return attrs

    def get_effective(self, obj) -> dict:
        effective = EffectiveSettings(obj)
        return {"trial_default_days": effective.trial_default_days, "trial_max_days": effective.trial_max_days,
                "grace_days": effective.grace_days, "reminder_days": effective.reminder_days,
                "invoice_due_days": effective.invoice_due_days, "invoice_reminder_days": effective.invoice_reminder_days}

    def get_currency(self, obj) -> dict:
        return platform_currency()


class AnnouncementSerializer(serializers.ModelSerializer):
    business_ids = serializers.PrimaryKeyRelatedField(source="businesses", queryset=BusinessModel.objects.all(), many=True,
                                                      required=False)
    created_by = MiniUserSerializer(read_only=True)
    is_live = serializers.SerializerMethodField()

    class Meta:
        model = Announcement
        fields = ("id", "title", "message", "level", "audience", "business_ids", "starts_at", "ends_at", "is_live",
                  "send_email", "emailed_at", "created_by", "created_at", "updated_at")
        read_only_fields = ("id", "emailed_at", "created_by", "created_at", "updated_at")

    def get_is_live(self, obj) -> bool:
        now = timezone.now()
        return obj.starts_at <= now and (obj.ends_at is None or obj.ends_at > now)

    def validate(self, attrs):
        audience = attrs.get("audience", getattr(self.instance, "audience", Announcement.Audience.ALL))
        businesses = attrs.get("businesses")
        if businesses is None and self.instance is not None:
            businesses = list(self.instance.businesses.all())
        if audience == Announcement.Audience.SELECTED and not businesses:
            raise serializers.ValidationError({"business_ids": "Choose at least one business for a SELECTED announcement."})
        starts_at = attrs.get("starts_at", getattr(self.instance, "starts_at", None) or timezone.now())
        ends_at = attrs.get("ends_at", getattr(self.instance, "ends_at", None))
        if ends_at and ends_at <= starts_at:
            raise serializers.ValidationError({"ends_at": "ends_at must be after starts_at."})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        validated_data["created_by"] = self.context["request"].user
        return super().create(validated_data)


class PublicAnnouncementSerializer(serializers.ModelSerializer):
    class Meta:
        model = Announcement
        fields = ("id", "title", "message", "level", "starts_at", "ends_at")
        read_only_fields = fields


class AuditLogSerializer(serializers.ModelSerializer):
    action_display = serializers.CharField(source="get_action_display", read_only=True)
    business = MiniBusinessSerializer(read_only=True)

    class Meta:
        model = AuditLog
        fields = ("id", "action", "action_display", "summary", "actor_email", "business", "target_type", "target_id", "details",
                  "created_at")
        read_only_fields = fields


class SuperAdminSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "email", "is_active", "last_login", "date_joined")
        read_only_fields = fields
