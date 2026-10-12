import uuid
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


class Record(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
        ordering = ("-created_at", "id")


class SupplierModel(Record):
    branch = models.ForeignKey("branches.BranchModel", on_delete=models.PROTECT, related_name="suppliers")
    name = models.CharField(max_length=255)
    contact_person = models.CharField(max_length=255, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    address = models.TextField(blank=True)
    tax_number = models.CharField(max_length=100, blank=True)
    payment_terms_days = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)

    class Meta(Record.Meta):
        constraints = [models.UniqueConstraint(fields=("branch", "name"), name="supplier_branch_name_unique")]

    def __str__(self):
        return self.name


class IngredientModel(Record):
    class Unit(models.TextChoices):
        G = "G", "Gram"
        ML = "ML", "Millilitre"
        PIECE = "PIECE", "Piece"

    branch = models.ForeignKey("branches.BranchModel", on_delete=models.PROTECT, related_name="ingredients")
    name = models.CharField(max_length=255)
    sku = models.CharField(max_length=80)
    category = models.CharField(max_length=100, blank=True)
    base_unit = models.CharField(max_length=10, choices=Unit.choices)
    reorder_level = models.DecimalField(max_digits=14, decimal_places=3, default=0, validators=[MinValueValidator(0)])
    is_perishable = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    storage_instructions = models.TextField(blank=True)
    notes = models.TextField(blank=True)

    class Meta(Record.Meta):
        constraints = [
            models.UniqueConstraint(fields=("branch", "sku"), name="ingredient_branch_sku_unique"),
            models.CheckConstraint(condition=models.Q(reorder_level__gte=0), name="ingredient_reorder_nonnegative"),
        ]

    def __str__(self):
        return f"{self.name} ({self.base_unit})"


class PurchaseModel(Record):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        ORDERED = "ORDERED", "Ordered"
        PARTIALLY_RECEIVED = "PARTIALLY_RECEIVED", "Partially Received"
        RECEIVED = "RECEIVED", "Received"
        CANCELLED = "CANCELLED", "Cancelled"

    branch = models.ForeignKey("branches.BranchModel", on_delete=models.PROTECT, related_name="purchases")
    supplier = models.ForeignKey(SupplierModel, on_delete=models.PROTECT, related_name="purchases")
    warehouse = models.ForeignKey("branches.WarehouseModel", on_delete=models.PROTECT, related_name="purchases")
    purchase_number = models.CharField(max_length=40, unique=True, editable=False)
    status = models.CharField(max_length=25, choices=Status.choices, default=Status.DRAFT)
    order_date = models.DateField(default=timezone.localdate)
    expected_delivery_date = models.DateField(null=True, blank=True)
    due_date = models.DateField(null=True, blank=True)
    supplier_invoice_number = models.CharField(max_length=100, blank=True)
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    shipping_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    paid_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey("users_auth.User", on_delete=models.SET_NULL, null=True, related_name="purchases_created")

    @property
    def balance_due(self):
        return self.total_amount - self.paid_amount

    @property
    def payment_status(self):
        if self.paid_amount == self.total_amount:
            return "PAID"
        return "PARTIAL" if self.paid_amount else "UNPAID"

    def __str__(self):
        return self.purchase_number


class PurchaseItemModel(Record):
    purchase = models.ForeignKey(PurchaseModel, on_delete=models.CASCADE, related_name="items")
    ingredient = models.ForeignKey(IngredientModel, on_delete=models.PROTECT, related_name="purchase_items")
    ingredient_name = models.CharField(max_length=255)
    base_unit = models.CharField(max_length=10)
    purchase_unit = models.CharField(max_length=10, choices=[(u, u) for u in ("G", "KG", "ML", "L", "PIECE")])
    conversion_factor = models.DecimalField(max_digits=8, decimal_places=3)
    quantity = models.DecimalField(max_digits=12, decimal_places=3, validators=[MinValueValidator(Decimal("0.001"))])
    received_quantity = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    total_cost = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta(Record.Meta):
        constraints = [
            models.UniqueConstraint(fields=("purchase", "ingredient"), name="purchase_ingredient_unique"),
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="purchase_quantity_positive"),
            models.CheckConstraint(condition=models.Q(received_quantity__gte=0, received_quantity__lte=models.F("quantity")), name="purchase_received_in_range"),
        ]


class GoodsReceiptModel(Record):
    purchase = models.ForeignKey(PurchaseModel, on_delete=models.PROTECT, related_name="receipts")
    reference = models.CharField(max_length=100)
    notes = models.TextField(blank=True)
    received_by = models.ForeignKey("users_auth.User", on_delete=models.SET_NULL, null=True, related_name="goods_received")

    class Meta(Record.Meta):
        constraints = [models.UniqueConstraint(fields=("purchase", "reference"), name="receipt_reference_unique")]


class StockLotModel(Record):
    receipt = models.ForeignKey(GoodsReceiptModel, on_delete=models.PROTECT, related_name="lots")
    purchase_item = models.ForeignKey(PurchaseItemModel, on_delete=models.PROTECT, related_name="lots")
    warehouse = models.ForeignKey("branches.WarehouseModel", on_delete=models.PROTECT, related_name="ingredient_lots")
    ingredient = models.ForeignKey(IngredientModel, on_delete=models.PROTECT, related_name="stock_lots")
    batch_number = models.CharField(max_length=100, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    received_quantity = models.DecimalField(max_digits=14, decimal_places=3)
    quantity_remaining = models.DecimalField(max_digits=14, decimal_places=3)

    class Meta(Record.Meta):
        constraints = [models.CheckConstraint(condition=models.Q(quantity_remaining__gte=0), name="stock_lot_nonnegative")]


class IngredientStockModel(Record):
    warehouse = models.ForeignKey("branches.WarehouseModel", on_delete=models.PROTECT, related_name="ingredient_stock")
    ingredient = models.ForeignKey(IngredientModel, on_delete=models.PROTECT, related_name="warehouse_stock")
    quantity_on_hand = models.DecimalField(max_digits=14, decimal_places=3, default=0)

    class Meta(Record.Meta):
        constraints = [
            models.UniqueConstraint(fields=("warehouse", "ingredient"), name="warehouse_ingredient_unique"),
            models.CheckConstraint(condition=models.Q(quantity_on_hand__gte=0), name="ingredient_stock_nonnegative"),
        ]


class StockMovementModel(Record):
    class Reason(models.TextChoices):
        RECEIPT = "RECEIPT", "Receipt"
        USAGE = "USAGE", "Kitchen Usage"
        WASTE = "WASTE", "Wastage"
        CORRECTION = "CORRECTION", "Stock Count Correction"

    lot = models.ForeignKey(StockLotModel, on_delete=models.PROTECT, related_name="movements")
    quantity = models.DecimalField(max_digits=14, decimal_places=3)
    reason = models.CharField(max_length=20, choices=Reason.choices)
    reference = models.CharField(max_length=100)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey("users_auth.User", on_delete=models.SET_NULL, null=True, related_name="stock_movements")

    class Meta(Record.Meta):
        constraints = [
            models.UniqueConstraint(fields=("lot", "reference"), name="stock_movement_reference_unique"),
            models.CheckConstraint(condition=~models.Q(quantity=0), name="stock_movement_nonzero"),
        ]


class PurchasePaymentModel(Record):
    purchase = models.ForeignKey(PurchaseModel, on_delete=models.PROTECT, related_name="payments")
    amount = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    payment_method = models.CharField(max_length=20, choices=[(m, m) for m in ("CASH", "CARD", "BANK_TRANSFER", "MOBILE_BANKING", "OTHER")])
    reference = models.CharField(max_length=100)
    notes = models.TextField(blank=True)
    paid_by = models.ForeignKey("users_auth.User", on_delete=models.SET_NULL, null=True, related_name="supplier_payments")

    class Meta(Record.Meta):
        constraints = [
            models.UniqueConstraint(fields=("purchase", "reference"), name="purchase_payment_reference_unique"),
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="purchase_payment_positive"),
        ]
