"""Platform billing (invoices and the payments received for them), audit log, announcements and platform settings.

Income is the sum of payments minus refunds in InvoicePayment. Subscriptions say what a business is entitled to;
invoices say what it owes; payments say what was actually received.
"""
import uuid
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone


class PlatformSettings(models.Model):
    """One row (pk=1). An empty number means "use the server default" from the environment (.env)."""

    trial_default_days = models.PositiveSmallIntegerField(null=True, blank=True)
    trial_max_days = models.PositiveSmallIntegerField(null=True, blank=True)
    grace_days = models.PositiveSmallIntegerField(null=True, blank=True)
    # Comma-separated days before the end date, e.g. "7,3,1".
    reminder_days = models.CharField(max_length=50, blank=True, default="")
    invoice_due_days = models.PositiveSmallIntegerField(null=True, blank=True)
    # Days relative to the due date: positive before it, 0 on it, negative after it, e.g. "3,0,-3,-7".
    invoice_reminder_days = models.CharField(max_length=50, blank=True, default="")
    # Shown on invoices and in invoice emails.
    company_name = models.CharField(max_length=150, blank=True, default="")
    company_address = models.TextField(blank=True, default="")
    company_email = models.EmailField(blank=True, default="")
    company_phone = models.CharField(max_length=30, blank=True, default="")
    tax_id = models.CharField(max_length=50, blank=True, default="")
    # How businesses should pay: UPI ID, bank account, etc.
    payment_instructions = models.TextField(blank=True, default="")
    updated_by = models.ForeignKey("users_auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = verbose_name_plural = "Platform settings"

    def __str__(self):
        return "Platform settings"


class Invoice(models.Model):
    class Kind(models.TextChoices):
        SUBSCRIPTION = "SUBSCRIPTION", "Subscription"
        # Requested by the business; the subscription starts when the invoice is fully paid.
        PLAN_REQUEST = "PLAN_REQUEST", "Plan request"

    class Status(models.TextChoices):
        UNPAID = "UNPAID", "Unpaid"
        PARTIALLY_PAID = "PARTIALLY_PAID", "Partially paid"
        PAID = "PAID", "Paid"
        VOID = "VOID", "Void"
        REFUNDED = "REFUNDED", "Refunded"

    OPEN_STATUSES = (Status.UNPAID, Status.PARTIALLY_PAID)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    number = models.CharField(max_length=30, unique=True)
    business = models.ForeignKey("users_auth.BusinessModel", on_delete=models.PROTECT, related_name="invoices")
    subscription = models.ForeignKey("users_auth.SubscriptionModel", on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="invoices")
    plan = models.ForeignKey("users_auth.PlanModel", on_delete=models.PROTECT, related_name="invoices")
    coupon = models.ForeignKey("users_auth.CouponModel", on_delete=models.SET_NULL, null=True, blank=True, related_name="invoices")
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.SUBSCRIPTION)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.UNPAID)
    billing_cycle = models.CharField(max_length=20)
    period_start = models.DateTimeField(null=True, blank=True)
    period_end = models.DateTimeField(null=True, blank=True)
    original_amount = models.DecimalField(max_digits=12, decimal_places=2)
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    total_amount = models.DecimalField(max_digits=12, decimal_places=2)
    # Totals of the payments and refunds recorded against the invoice.
    amount_paid = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    amount_refunded = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    currency = models.CharField(max_length=3, default=settings.PLATFORM_CURRENCY)
    issued_at = models.DateTimeField(default=timezone.now)
    due_date = models.DateField()
    paid_at = models.DateTimeField(null=True, blank=True)
    note = models.TextField(blank=True, default="")
    void_reason = models.TextField(blank=True, default="")
    created_by = models.ForeignKey("users_auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    # Local date of the last payment reminder, so one is sent at most once a day.
    last_reminder_on = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-issued_at",)
        indexes = [models.Index(fields=("status", "due_date"))]

    def __str__(self):
        return self.number

    @property
    def net_paid(self):
        return self.amount_paid - self.amount_refunded

    @property
    def balance_due(self):
        """What is still owed. Refunds do not add to it (see services.refresh_invoice)."""
        if self.status in (self.Status.VOID, self.Status.REFUNDED):
            return Decimal("0.00")
        return max(self.total_amount - self.amount_paid, Decimal("0.00"))

    @property
    def is_overdue(self):
        from billing.platform import platform_today

        return self.status in self.OPEN_STATUSES and self.due_date < platform_today()

    @classmethod
    def generate_number(cls, when=None):
        """INV-2026-00001: numbered per calendar year across the platform. Call inside a transaction."""
        prefix = f"INV-{(when or timezone.now()).year}-"
        last = cls.objects.select_for_update().filter(number__startswith=prefix).order_by("-number").first()
        sequence = int(last.number.rsplit("-", 1)[1]) + 1 if last else 1
        return f"{prefix}{sequence:05d}"


class InvoicePayment(models.Model):
    """Money received for an invoice, or given back (refund). Recorded by a super admin; there is no gateway."""

    class Kind(models.TextChoices):
        PAYMENT = "PAYMENT", "Payment"
        REFUND = "REFUND", "Refund"

    class Method(models.TextChoices):
        UPI = "UPI", "UPI"
        BANK_TRANSFER = "BANK_TRANSFER", "Bank transfer (NEFT/IMPS/RTGS)"
        CASH = "CASH", "Cash"
        CARD = "CARD", "Card"
        CHEQUE = "CHEQUE", "Cheque"
        OTHER = "OTHER", "Other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="payments")
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.PAYMENT)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    method = models.CharField(max_length=20, choices=Method.choices)
    reference = models.CharField(max_length=100, blank=True, default="")
    paid_at = models.DateTimeField(default=timezone.now)
    note = models.TextField(blank=True, default="")
    recorded_by = models.ForeignKey("users_auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-paid_at",)
        indexes = [models.Index(fields=("kind", "paid_at"))]

    def __str__(self):
        return f"{self.get_kind_display()} {self.amount} for {self.invoice.number}"


class AuditLog(models.Model):
    """What super admins (and businesses, for plan requests) did to accounts, billing and platform settings."""

    class Action(models.TextChoices):
        TRIAL_GRANTED = "TRIAL_GRANTED", "Trial granted"
        SUBSCRIPTION_CHANGED = "SUBSCRIPTION_CHANGED", "Subscription changed"
        SUBSCRIPTION_EXTENDED = "SUBSCRIPTION_EXTENDED", "Subscription extended"
        BUSINESS_SUSPENDED = "BUSINESS_SUSPENDED", "Business suspended"
        BUSINESS_REACTIVATED = "BUSINESS_REACTIVATED", "Business reactivated"
        LOGIN_DETAILS_RESENT = "LOGIN_DETAILS_RESENT", "Login details resent"
        INVOICE_CREATED = "INVOICE_CREATED", "Invoice created"
        INVOICE_VOIDED = "INVOICE_VOIDED", "Invoice voided"
        PAYMENT_RECORDED = "PAYMENT_RECORDED", "Payment recorded"
        REFUND_RECORDED = "REFUND_RECORDED", "Refund recorded"
        PLAN_REQUESTED = "PLAN_REQUESTED", "Plan requested"
        PLAN_REQUEST_CANCELLED = "PLAN_REQUEST_CANCELLED", "Plan request cancelled"
        PLAN_CREATED = "PLAN_CREATED", "Plan created"
        PLAN_UPDATED = "PLAN_UPDATED", "Plan updated"
        PLAN_DELETED = "PLAN_DELETED", "Plan deleted"
        COUPON_CREATED = "COUPON_CREATED", "Coupon created"
        COUPON_UPDATED = "COUPON_UPDATED", "Coupon updated"
        COUPON_DELETED = "COUPON_DELETED", "Coupon deleted"
        SETTINGS_UPDATED = "SETTINGS_UPDATED", "Platform settings updated"
        ANNOUNCEMENT_CREATED = "ANNOUNCEMENT_CREATED", "Announcement created"
        ANNOUNCEMENT_UPDATED = "ANNOUNCEMENT_UPDATED", "Announcement updated"
        ANNOUNCEMENT_DELETED = "ANNOUNCEMENT_DELETED", "Announcement deleted"
        SUPER_ADMIN_CREATED = "SUPER_ADMIN_CREATED", "Super admin created"
        SUPER_ADMIN_DEACTIVATED = "SUPER_ADMIN_DEACTIVATED", "Super admin deactivated"
        SUPER_ADMIN_REACTIVATED = "SUPER_ADMIN_REACTIVATED", "Super admin reactivated"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor = models.ForeignKey("users_auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="audit_logs")
    # Kept when the actor's account is deleted.
    actor_email = models.CharField(max_length=254, blank=True, default="")
    action = models.CharField(max_length=40, choices=Action.choices)
    business = models.ForeignKey("users_auth.BusinessModel", on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="audit_logs")
    target_type = models.CharField(max_length=50, blank=True, default="")
    target_id = models.CharField(max_length=64, blank=True, default="")
    summary = models.CharField(max_length=255)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=("action", "created_at"))]

    def __str__(self):
        return self.summary


class Announcement(models.Model):
    """A notice from the platform shown to businesses while it is live, and optionally emailed to their owners."""

    class Level(models.TextChoices):
        INFO = "INFO", "Information"
        WARNING = "WARNING", "Warning"
        CRITICAL = "CRITICAL", "Critical"

    class Audience(models.TextChoices):
        ALL = "ALL", "All businesses"
        SELECTED = "SELECTED", "Selected businesses"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=150)
    message = models.TextField()
    level = models.CharField(max_length=10, choices=Level.choices, default=Level.INFO)
    audience = models.CharField(max_length=10, choices=Audience.choices, default=Audience.ALL)
    businesses = models.ManyToManyField("users_auth.BusinessModel", blank=True, related_name="announcements")
    starts_at = models.DateTimeField(default=timezone.now)
    ends_at = models.DateTimeField(null=True, blank=True)
    send_email = models.BooleanField(default=False)
    emailed_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey("users_auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-starts_at",)

    def __str__(self):
        return self.title
