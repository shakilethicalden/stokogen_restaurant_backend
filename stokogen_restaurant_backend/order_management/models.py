import secrets
import uuid
from datetime import datetime, timedelta
from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from core.utils.timezones import branch_localdate, branch_tz


class CustomerModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey("branches.BranchModel", on_delete=models.CASCADE, related_name="customers")
    full_name = models.CharField(max_length=255)
    email = models.EmailField(null=True, blank=True)
    phone = models.CharField(max_length=20, null=True, blank=True)
    address = models.TextField(null=True, blank=True)
    loyalty_points = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("full_name",)
        constraints = [
            models.UniqueConstraint(
                fields=("branch", "email"),
                name="unique_customer_email_per_branch",
            ),
            models.UniqueConstraint(
                fields=("branch", "phone"),
                name="unique_customer_phone_per_branch",
            ),
        ]

    def __str__(self):
        return f"{self.full_name} - {self.branch.name}"


class ReservationModel(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        CONFIRMED = "CONFIRMED", "Confirmed"
        CANCELLED = "CANCELLED", "Cancelled"
        COMPLETED = "COMPLETED", "Completed"
        NO_SHOW = "NO_SHOW", "No Show"

    ACTIVE_STATUSES = (Status.PENDING, Status.CONFIRMED)

    class Source(models.TextChoices):
        PHONE = "phone", "Phone"
        WEB = "web", "Web"
        APP = "app", "App"
        WALK_IN = "walk_in", "Walk In"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey("branches.BranchModel", on_delete=models.CASCADE, related_name="reservations")
    customer = models.ForeignKey(
        "CustomerModel",
        on_delete=models.SET_NULL,
        related_name="reservations",
        null=True,
        blank=True,
    )
    tables = models.ManyToManyField("branches.TableModel", related_name="reservations", blank=True)
    guest_name = models.CharField(max_length=255, null=True, blank=True)
    guest_phone = models.CharField(max_length=20, null=True, blank=True)
    reservation_date = models.DateField()
    reservation_time = models.TimeField()
    duration_minutes = models.PositiveIntegerField(
        default=90, validators=[MinValueValidator(15), MaxValueValidator(720)]
    )
    number_of_guests = models.PositiveIntegerField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    source = models.CharField(max_length=20, choices=Source.choices, default=Source.PHONE)
    note = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("reservation_date", "reservation_time", "id")

    def __str__(self):
        guest = self.customer.full_name if self.customer else self.guest_name or "Guest"
        return f"{guest} - {self.reservation_date} {self.reservation_time}"

    @property
    def starts_at(self):
        """reservation_date/time are the branch's local time."""
        return timezone.make_aware(datetime.combine(self.reservation_date, self.reservation_time), branch_tz(self.branch))

    @property
    def ends_at(self):
        return self.starts_at + timedelta(minutes=self.duration_minutes)


class OrderModel(models.Model):
    class OrderType(models.TextChoices):
        DINE_IN = "DINE_IN", "Dine In"
        TAKEAWAY = "TAKEAWAY", "Takeaway"
        DELIVERY = "DELIVERY", "Delivery"
        ONLINE = "ONLINE", "Online"

    class PaymentStatus(models.TextChoices):
        UNPAID = "UNPAID", "Unpaid"
        PARTIAL = "PARTIAL", "Partial"
        PAID = "PAID", "Paid"
        REFUNDED = "REFUNDED", "Refunded"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order_number = models.CharField(max_length=30, editable=False)
    branch = models.ForeignKey("branches.BranchModel", on_delete=models.CASCADE, related_name="orders")
    customer = models.ForeignKey(
        "CustomerModel", on_delete=models.SET_NULL, related_name="orders", null=True, blank=True
    )
    tables = models.ManyToManyField("branches.TableModel", related_name="orders", blank=True)
    waiter = models.ForeignKey(
        "staff_management.StaffModel", on_delete=models.SET_NULL, related_name="waiter_orders", null=True, blank=True
    )
    order_by = models.ForeignKey(
        "users_auth.User", on_delete=models.SET_NULL, related_name="orders_created", null=True, blank=True
    )
    offer = models.ForeignKey(
        "menu_management.Offer", on_delete=models.SET_NULL, related_name="orders", null=True, blank=True
    )
    reservation = models.OneToOneField(
        "ReservationModel", on_delete=models.SET_NULL, related_name="order", null=True, blank=True
    )
    guest_count = models.PositiveIntegerField(null=True, blank=True)
    order_type = models.CharField(max_length=20, choices=OrderType.choices, default=OrderType.DINE_IN)
    subtotal = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    service_charge = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    delivery_charge = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    paid_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    payment_status = models.CharField(max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.UNPAID)
    notes = models.TextField(null=True, blank=True)
    # Unguessable key for the public invoice link (GET /api/public/orders/{share_token}/). Rotating it revokes the link.
    share_token = models.CharField(max_length=40, unique=True, null=True, blank=True, editable=False)
    share_token_created_at = models.DateTimeField(null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at", "id")
        constraints = [
            models.UniqueConstraint(fields=("branch", "order_number"), name="unique_order_number_per_branch"),
        ]

    def save(self, *args, **kwargs):
        if not self.share_token:
            self.new_share_token()
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = {*kwargs["update_fields"], "share_token", "share_token_created_at"}
        super().save(*args, **kwargs)

    def new_share_token(self):
        """Set a fresh token (24 URL-safe characters, 144 random bits). Call save() to store it."""
        self.share_token = secrets.token_urlsafe(18)
        self.share_token_created_at = timezone.now()

    @property
    def payable_amount(self):
        return self.subtotal - self.discount_amount + self.tax_amount + self.service_charge + self.delivery_charge

    def __str__(self):
        return f"{self.order_number} - {self.branch.name}"

    @classmethod
    def generate_order_number(cls, branch):
        date_part = branch_localdate(branch).strftime("%Y%m%d")
        prefix = f"ORD-{date_part}-"
        last_order = (
            cls.objects.select_for_update()
            .filter(branch=branch, order_number__startswith=prefix)
            .order_by("-order_number")
            .first()
        )
        next_number = 1
        if last_order:
            next_number = int(last_order.order_number.rsplit("-", 1)[-1]) + 1
        return f"{prefix}{next_number:04d}"


class PaymentModel(models.Model):
    class Method(models.TextChoices):
        CASH = "CASH", "Cash"
        CARD = "CARD", "Card"
        MOBILE_BANKING = "MOBILE_BANKING", "Mobile Banking"
        BANK_TRANSFER = "BANK_TRANSFER", "Bank Transfer"
        LOYALTY_POINTS = "LOYALTY_POINTS", "Loyalty Points"
        OTHER = "OTHER", "Other"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        COMPLETED = "COMPLETED", "Completed"
        FAILED = "FAILED", "Failed"
        REFUNDED = "REFUNDED", "Refunded"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey("OrderModel", on_delete=models.CASCADE, related_name="payments")
    amount = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    # Points spent when payment_method is LOYALTY_POINTS; amount = points x point value.
    loyalty_points = models.PositiveIntegerField(default=0)
    payment_method = models.CharField(max_length=20, choices=Method.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.COMPLETED)
    transaction_reference = models.CharField(max_length=255, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    received_by = models.ForeignKey(
        "users_auth.User", on_delete=models.SET_NULL, related_name="payments_received", null=True, blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at", "id")
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0), name="payment_amount_positive")]

    def __str__(self):
        return f"{self.order.order_number} - {self.amount} ({self.payment_method})"


class OrderItemModel(models.Model):
    class KitchenStatus(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PREPARING = "PREPARING", "Preparing"
        READY = "READY", "Ready"
        SERVED = "SERVED", "Served"
        CANCELLED = "CANCELLED", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey("OrderModel", on_delete=models.CASCADE, related_name="items")
    menu_item = models.ForeignKey(
        "menu_management.MenuItem", on_delete=models.SET_NULL, related_name="order_items", null=True, blank=True
    )
    variant = models.ForeignKey(
        "menu_management.MenuItemVariant", on_delete=models.SET_NULL, related_name="order_items", null=True, blank=True
    )
    combo = models.ForeignKey(
        "menu_management.ComboMeal", on_delete=models.SET_NULL, related_name="order_items", null=True, blank=True
    )
    item_name = models.CharField(max_length=255)
    quantity = models.PositiveIntegerField(default=1)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    total_price = models.DecimalField(max_digits=10, decimal_places=2)
    kitchen_status = models.CharField(max_length=20, choices=KitchenStatus.choices, default=KitchenStatus.PENDING)
    note = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("created_at", "id")

    def __str__(self):
        return f"{self.item_name} x {self.quantity}"


class OrderItemAddonModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order_item = models.ForeignKey("OrderItemModel", on_delete=models.CASCADE, related_name="addons")
    addon = models.ForeignKey(
        "menu_management.MenuItemAddon", on_delete=models.SET_NULL, related_name="order_item_addons", null=True, blank=True
    )
    name = models.CharField(max_length=100)
    price = models.DecimalField(max_digits=8, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("created_at", "id")

    def __str__(self):
        return f"{self.name} (+{self.price})"


class OrderItemModifierModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order_item = models.ForeignKey("OrderItemModel", on_delete=models.CASCADE, related_name="modifiers")
    modifier_option = models.ForeignKey(
        "menu_management.ModifierOption", on_delete=models.SET_NULL, related_name="order_item_modifiers", null=True, blank=True
    )
    group_name = models.CharField(max_length=100)
    name = models.CharField(max_length=100)
    extra_price = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("created_at", "id")

    def __str__(self):
        return f"{self.group_name}: {self.name} (+{self.extra_price})"


class LoyaltySettingsModel(models.Model):
    """How a business's customers earn and spend loyalty points. Off until the business enables it."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    business = models.OneToOneField("users_auth.BusinessModel", on_delete=models.CASCADE, related_name="loyalty_settings")
    is_enabled = models.BooleanField(default=False)
    # Customers earn `earn_points` for every `earn_per_amount` paid.
    earn_points = models.PositiveIntegerField(default=1)
    earn_per_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("100.00"),
                                          validators=[MinValueValidator(Decimal("0.01"))])
    # Money value of one point when it is redeemed.
    point_value = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("1.00"),
                                      validators=[MinValueValidator(Decimal("0.01"))])
    min_redeem_points = models.PositiveIntegerField(default=0)
    max_redeem_percent = models.PositiveSmallIntegerField(default=100, validators=[MinValueValidator(1), MaxValueValidator(100)])
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Loyalty - {self.business.name}"


class LoyaltyTransactionModel(models.Model):
    """Every change to a customer's points, with the balance after it."""

    class Type(models.TextChoices):
        EARN = "EARN", "Earned"
        EARN_REVERSAL = "EARN_REVERSAL", "Earned Points Reversed"
        REDEEM = "REDEEM", "Redeemed"
        REDEEM_RETURN = "REDEEM_RETURN", "Redeemed Points Returned"
        ADJUSTMENT = "ADJUSTMENT", "Manual Adjustment"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    customer = models.ForeignKey("CustomerModel", on_delete=models.CASCADE, related_name="loyalty_transactions")
    order = models.ForeignKey("OrderModel", on_delete=models.SET_NULL, related_name="loyalty_transactions", null=True, blank=True)
    payment = models.ForeignKey("PaymentModel", on_delete=models.SET_NULL, related_name="loyalty_transactions", null=True, blank=True)
    # Kept so history still shows the order after the order itself is deleted.
    order_number = models.CharField(max_length=30, blank=True, default="")
    transaction_type = models.CharField(max_length=20, choices=Type.choices)
    points = models.IntegerField()
    balance_after = models.PositiveIntegerField()
    note = models.TextField(blank=True, default="")
    created_by = models.ForeignKey("users_auth.User", on_delete=models.SET_NULL, related_name="loyalty_transactions", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "id")

    def __str__(self):
        return f"{self.customer.full_name} {self.points:+d} ({self.transaction_type})"
