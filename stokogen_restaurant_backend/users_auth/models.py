from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone
from decimal import Decimal
import uuid

from core.utils.plan_limits import PLAN_LIMIT_TYPES
#SUPER_ADMIN, MANAGER, CASHIER, WAITER, KITCHEN, INVENTORY_MANAGER
class User(AbstractUser):
    class Role(models.TextChoices):
        SUPER_ADMIN = "SUPER_ADMIN", "Super Admin"
        BUSINESS_ADMIN = "BUSINESS_ADMIN", "Business Admin"
        MANAGER = "MANAGER", "Manager"
        CASHIER = "CASHIER", "Cashier"
        WAITER = "WAITER", "Waiter"
        KITCHEN = "KITCHEN", "Kitchen"
        INVENTORY_MANAGER = "INVENTORY_MANAGER", "Inventory Manager"
        WAREHOUSE_INCHARGE = "WAREHOUSE_INCHARGE", "Warehouse Incharge"
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.SUPER_ADMIN, null=True)
    email = models.EmailField(unique=True, null=True)
    must_change_password = models.BooleanField(default=False)
    # Tokens issued before the last password change are rejected (see users_auth.authentication).
    password_changed_at = models.DateTimeField(null=True, blank=True)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['username']
    
    def __str__(self):
        return f"{self.email} - {self.role}"
    
class PasswordOTPModel(models.Model):
    class Purpose(models.TextChoices):
        RESET = "RESET", "Reset Password"
        CHANGE = "CHANGE", "Change Password"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey("User", on_delete=models.CASCADE, related_name="password_otps")
    purpose = models.CharField(max_length=10, choices=Purpose.choices)
    # Only HMAC hashes are stored; the OTP and verification token are never saved in plain text.
    otp_hash = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    verification_token_hash = models.CharField(max_length=64, blank=True, default="")
    verified_at = models.DateTimeField(null=True, blank=True)
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.user.email} - {self.purpose}"


class PlanModel(models.Model):
    class PlanType(models.TextChoices):
        FREE_TIER = "Trail", "Trail"
        STARTER = "Starter", "Starter"
        BUSINESS = "Business", "Business"
        ENTERPRISE = "Enterprise", "Enterprise"

    class BillingCycle(models.TextChoices):
        MONTHLY = "monthly", "Monthly"
        YEARLY = "yearly", "Yearly"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=20, choices=PlanType.choices, null=True, blank=False)
    billing_cycle = models.CharField(max_length=20, choices=BillingCycle.choices, default=BillingCycle.MONTHLY)
    description = models.TextField(max_length=200, null=True, blank=False)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    plan_order_id = models.PositiveBigIntegerField(unique=True, null=True, blank=False)
    created_at = models.DateTimeField(auto_now_add=True,null=True)
    updated_at = models.DateTimeField(auto_now=True,null=True)

    class Meta:
        unique_together = ("name", "billing_cycle")

    def __str__(self):
        return f"{self.name} ({self.get_billing_cycle_display()}) - {settings.PLATFORM_CURRENCY} {self.price}"

    @property
    def is_trial_only(self):
        """The Trail plan is only handed out through grant-trial, never bought or picked at sign-up."""
        return self.name == self.PlanType.FREE_TIER


class PlanLimitModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    plan = models.ForeignKey('PlanModel', on_delete=models.CASCADE, related_name="limits")
    code = models.CharField(max_length=100, choices=PLAN_LIMIT_TYPES)
    label = models.CharField(max_length=150)
    limit_value = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("code",)
        unique_together = ("plan", "code")

    def __str__(self):
        value = "Unlimited" if self.limit_value is None else self.limit_value
        return f"{self.plan.name} - {self.label}: {value}"


class CouponModel(models.Model):
    class DiscountType(models.TextChoices):
        FIXED = "fixed", "Fixed Amount"
        PERCENTAGE = "percentage", "Percentage"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=50, unique=True)
    description = models.TextField(null=True, blank=True)
    discount_type = models.CharField(max_length=20, choices=DiscountType.choices)
    discount_value = models.DecimalField(max_digits=10, decimal_places=2)
    plans = models.ManyToManyField('PlanModel', related_name="coupons", blank=True)
    valid_from = models.DateTimeField(null=True, blank=True)
    valid_until = models.DateTimeField(null=True, blank=True)
    usage_limit = models.PositiveIntegerField(null=True, blank=True)
    used_count = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey("User", on_delete=models.SET_NULL, related_name="created_coupons", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return self.code

    def is_available_for_plan(self, plan):
        now = timezone.now()
        if not self.is_active:
            return False
        if self.valid_from and self.valid_from > now:
            return False
        if self.valid_until and self.valid_until < now:
            return False
        if self.usage_limit is not None and self.used_count >= self.usage_limit:
            return False
        if self.plans.exists() and not self.plans.filter(id=plan.id).exists():
            return False
        return True

    def calculate_discount(self, amount):
        if self.discount_type == self.DiscountType.PERCENTAGE:
            discount = amount * (self.discount_value / Decimal("100"))
        else:
            discount = self.discount_value
        return min(discount, amount)


class SubscriptionModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey("User", on_delete=models.CASCADE, related_name="subscriptions")
    plan = models.ForeignKey("PlanModel", on_delete=models.CASCADE, related_name="subscriptions")
    coupon = models.ForeignKey("CouponModel", on_delete=models.SET_NULL, related_name="subscriptions", null=True, blank=True)
    original_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    final_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    start_date = models.DateTimeField(auto_now_add=True)
    end_date = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    # Free trial granted by a super admin: no charge, and no grace period after it ends.
    is_trial = models.BooleanField(default=False, db_default=False)
    granted_by = models.ForeignKey("User", on_delete=models.SET_NULL, related_name="granted_subscriptions", null=True, blank=True)

    def __str__(self):
        return f"{self.user.email} - {self.plan.name} - Active: {self.is_active}"


class BusinessModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.OneToOneField('User', on_delete=models.CASCADE, related_name='business_owner', null=True)
    created_by = models.ForeignKey('User', on_delete=models.SET_NULL, related_name='created_businesses', null=True, blank=True)
    name = models.CharField(max_length=100, unique=True, null=True, blank=False)
    contact_person = models.CharField(max_length=100, null=True, blank=False)
    address = models.TextField(max_length=200, null=True, blank=False)
    phone_number = models.CharField(max_length=15, unique=True, null=True, blank=False)
    email = models.EmailField(unique=True, null=True, blank=False)
    website = models.URLField(max_length=200, null=True, blank=True)
    logo = models.ImageField(upload_to="business/logos/", null=True, blank=True)
    # IANA name, e.g. "Asia/Dhaka"; branches use it unless they set their own.
    time_zone = models.CharField(max_length=64, default="UTC", db_default="UTC")
    # ISO 4217 code for every amount in this business (menu prices, orders, reports, receipts).
    # Default matches core.utils.currencies.DEFAULT_CURRENCY.
    currency = models.CharField(max_length=3, default="INR", db_default="INR")
    # International dialling code without "+", e.g. "880", to turn local numbers into WhatsApp numbers.
    # Empty means unknown; responses then fall back to the code of the business time zone's country.
    phone_country_code = models.CharField(max_length=4, blank=True, default="", db_default="")
    # Local date of the last subscription reminder email, so one is sent at most once a day.
    reminder_sent_on = models.DateField(null=True, blank=True)
    plan = models.ForeignKey('PlanModel', on_delete=models.SET_NULL, null=True, related_name='businesses')
    subscription = models.ForeignKey('SubscriptionModel', on_delete=models.SET_NULL, null=True, related_name='businesses')
    joined_date = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)
    # Set by a super admin when suspending; shown to the business while it is suspended.
    suspension_reason = models.TextField(blank=True, default="", db_default="")
    suspended_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def __str__(self):
        return f"{self.name} - {self.email}"
