import uuid

from django.db import models
from django.utils import timezone

from core.utils.timezones import business_localdate


class TimeStampedModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class UnitModel(TimeStampedModel):
    business = models.ForeignKey("users_auth.BusinessModel", on_delete=models.CASCADE, related_name="ingredient_units")
    name = models.CharField(max_length=100)
    short_name = models.CharField(max_length=20)
    status = models.CharField(max_length=20, choices=[("active", "Active"), ("inactive", "Inactive")], default="active")

    class Meta:
        ordering = ("name",)
        unique_together = (("business", "name"), ("business", "short_name"))

    def __str__(self):
        return self.short_name


class SupplierModel(TimeStampedModel):
    business = models.ForeignKey("users_auth.BusinessModel", on_delete=models.CASCADE, related_name="suppliers")
    name = models.CharField(max_length=255)
    contact_person = models.CharField(max_length=255, null=True, blank=True)
    email = models.EmailField(null=True, blank=True)
    phone = models.CharField(max_length=20, null=True, blank=True)
    address = models.TextField(null=True, blank=True)
    tax_number = models.CharField(max_length=100, null=True, blank=True)
    opening_balance = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    current_balance = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    status = models.CharField(max_length=20, choices=[("active", "Active"), ("inactive", "Inactive")], default="active")

    class Meta:
        ordering = ("name",)
        unique_together = ("business", "name")

    def __str__(self):
        return self.name


class IngredientCategoryModel(TimeStampedModel):
    business = models.ForeignKey("users_auth.BusinessModel", on_delete=models.CASCADE, related_name="ingredient_categories")
    name = models.CharField(max_length=150)
    description = models.TextField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=[("active", "Active"), ("inactive", "Inactive")], default="active")

    class Meta:
        ordering = ("name",)
        unique_together = ("business", "name")

    def __str__(self):
        return self.name


class IngredientModel(TimeStampedModel):
    business = models.ForeignKey("users_auth.BusinessModel", on_delete=models.CASCADE, related_name="ingredients")
    category = models.ForeignKey(IngredientCategoryModel, on_delete=models.SET_NULL, related_name="ingredients", null=True, blank=True)
    unit = models.ForeignKey(UnitModel, on_delete=models.PROTECT, related_name="ingredients")
    name = models.CharField(max_length=255)
    sku = models.CharField(max_length=100)
    cost_per_unit = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    reorder_level = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    is_perishable = models.BooleanField(default=False)
    status = models.CharField(max_length=20, choices=[("active", "Active"), ("inactive", "Inactive")], default="active")

    class Meta:
        ordering = ("name",)
        unique_together = (("business", "name"), ("business", "sku"))

    def __str__(self):
        return self.name


class RecipeIngredientModel(TimeStampedModel):
    business = models.ForeignKey("users_auth.BusinessModel", on_delete=models.CASCADE, related_name="recipe_ingredients")
    menu_item = models.ForeignKey("menu_management.MenuItem", on_delete=models.CASCADE, related_name="recipe_ingredients")
    # Empty variant means the ingredient is used by every variant of the menu item.
    variant = models.ForeignKey("menu_management.MenuItemVariant", on_delete=models.CASCADE, related_name="recipe_ingredients", null=True, blank=True)
    ingredient = models.ForeignKey(IngredientModel, on_delete=models.PROTECT, related_name="recipe_ingredients")
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    note = models.TextField(null=True, blank=True)

    class Meta:
        ordering = ("menu_item__name", "ingredient__name")
        constraints = [
            models.UniqueConstraint(
                fields=("menu_item", "ingredient"),
                condition=models.Q(variant__isnull=True),
                name="unique_recipe_ingredient_per_item",
            ),
            models.UniqueConstraint(
                fields=("menu_item", "variant", "ingredient"),
                condition=models.Q(variant__isnull=False),
                name="unique_recipe_ingredient_per_variant",
            ),
        ]

    def __str__(self):
        return f"{self.menu_item.name} - {self.ingredient.name}: {self.quantity}"


class IngredientStockModel(TimeStampedModel):
    branch = models.ForeignKey("branches.BranchModel", on_delete=models.CASCADE, related_name="ingredient_stocks")
    warehouse = models.ForeignKey("branches.WarehouseModel", on_delete=models.CASCADE, related_name="ingredient_stocks")
    ingredient = models.ForeignKey(IngredientModel, on_delete=models.CASCADE, related_name="stocks")
    quantity = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    avg_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    last_purchase_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    class Meta:
        ordering = ("ingredient__name",)
        unique_together = ("branch", "warehouse", "ingredient")

    def __str__(self):
        return f"{self.ingredient.name} - {self.branch.name} - {self.quantity}"


class PurchaseOrderModel(TimeStampedModel):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        ORDERED = "ORDERED", "Ordered"
        PARTIAL_RECEIVED = "PARTIAL_RECEIVED", "Partial Received"
        RECEIVED = "RECEIVED", "Received"
        CANCELLED = "CANCELLED", "Cancelled"

    class PaymentStatus(models.TextChoices):
        UNPAID = "UNPAID", "Unpaid"
        PARTIAL = "PARTIAL", "Partial"
        PAID = "PAID", "Paid"

    business = models.ForeignKey("users_auth.BusinessModel", on_delete=models.CASCADE, related_name="purchase_orders")
    purchase_number = models.CharField(max_length=30, editable=False)
    branch = models.ForeignKey("branches.BranchModel", on_delete=models.CASCADE, related_name="purchase_orders")
    warehouse = models.ForeignKey("branches.WarehouseModel", on_delete=models.PROTECT, related_name="purchase_orders")
    supplier = models.ForeignKey(SupplierModel, on_delete=models.PROTECT, related_name="purchase_orders")
    purchase_date = models.DateField(default=timezone.localdate)
    expected_delivery_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    shipping_charge = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    paid_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    payment_status = models.CharField(max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.UNPAID)
    notes = models.TextField(null=True, blank=True)
    created_by = models.ForeignKey("users_auth.User", on_delete=models.SET_NULL, related_name="created_purchase_orders", null=True, blank=True)

    class Meta:
        ordering = ("-created_at", "id")
        unique_together = ("business", "purchase_number")

    @property
    def payable_amount(self):
        return self.subtotal - self.discount_amount + self.tax_amount + self.shipping_charge

    @classmethod
    def generate_purchase_number(cls, business):
        date_part = business_localdate(business).strftime("%Y%m%d")
        prefix = f"PUR-{date_part}-"
        last = cls.objects.select_for_update().filter(business=business, purchase_number__startswith=prefix).order_by("-purchase_number").first()
        next_number = int(last.purchase_number.rsplit("-", 1)[-1]) + 1 if last else 1
        return f"{prefix}{next_number:04d}"


class SupplierPaymentModel(TimeStampedModel):
    """Money paid to a supplier, against one purchase order or on account. Voided instead of edited or deleted."""

    class Method(models.TextChoices):
        CASH = "CASH", "Cash"
        BANK_TRANSFER = "BANK_TRANSFER", "Bank Transfer"
        CHEQUE = "CHEQUE", "Cheque"
        MOBILE_BANKING = "MOBILE_BANKING", "Mobile Banking"
        CARD = "CARD", "Card"
        OTHER = "OTHER", "Other"

    class Status(models.TextChoices):
        COMPLETED = "COMPLETED", "Completed"
        VOID = "VOID", "Void"

    business = models.ForeignKey("users_auth.BusinessModel", on_delete=models.CASCADE, related_name="supplier_payments")
    payment_number = models.CharField(max_length=30, editable=False)
    supplier = models.ForeignKey(SupplierModel, on_delete=models.PROTECT, related_name="payments")
    purchase_order = models.ForeignKey(
        PurchaseOrderModel, on_delete=models.PROTECT, related_name="payments", null=True, blank=True
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_method = models.CharField(max_length=20, choices=Method.choices)
    payment_date = models.DateField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.COMPLETED)
    transaction_reference = models.CharField(max_length=255, blank=True, default="")
    note = models.TextField(blank=True, default="")
    created_by = models.ForeignKey("users_auth.User", on_delete=models.SET_NULL, related_name="supplier_payments", null=True, blank=True)
    voided_at = models.DateTimeField(null=True, blank=True)
    voided_by = models.ForeignKey("users_auth.User", on_delete=models.SET_NULL, related_name="voided_supplier_payments", null=True, blank=True)
    void_reason = models.TextField(blank=True, default="")

    class Meta:
        ordering = ("-payment_date", "-created_at", "id")
        unique_together = ("business", "payment_number")
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0), name="supplier_payment_amount_positive")]

    def __str__(self):
        return f"{self.payment_number} - {self.supplier.name} - {self.amount}"

    @classmethod
    def generate_payment_number(cls, business):
        date_part = business_localdate(business).strftime("%Y%m%d")
        prefix = f"SPY-{date_part}-"
        last = cls.objects.select_for_update().filter(business=business, payment_number__startswith=prefix).order_by("-payment_number").first()
        next_number = int(last.payment_number.rsplit("-", 1)[-1]) + 1 if last else 1
        return f"{prefix}{next_number:04d}"


class PurchaseOrderItemModel(TimeStampedModel):
    purchase_order = models.ForeignKey(PurchaseOrderModel, on_delete=models.CASCADE, related_name="items")
    ingredient = models.ForeignKey(IngredientModel, on_delete=models.PROTECT, related_name="purchase_items")
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    total_price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    received_quantity = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    note = models.TextField(null=True, blank=True)

    class Meta:
        ordering = ("created_at", "id")


class GoodsReceivedModel(TimeStampedModel):
    business = models.ForeignKey("users_auth.BusinessModel", on_delete=models.CASCADE, related_name="goods_received")
    grn_no = models.CharField(max_length=30, editable=False)
    purchase_ref = models.ForeignKey(PurchaseOrderModel, on_delete=models.PROTECT, related_name="goods_received")
    branch = models.ForeignKey("branches.BranchModel", on_delete=models.CASCADE, related_name="goods_received")
    warehouse = models.ForeignKey("branches.WarehouseModel", on_delete=models.PROTECT, related_name="goods_received")
    received_date = models.DateField(default=timezone.localdate)
    notes = models.TextField(null=True, blank=True)
    created_by = models.ForeignKey("users_auth.User", on_delete=models.SET_NULL, related_name="created_goods_received", null=True, blank=True)

    class Meta:
        ordering = ("-created_at", "id")
        unique_together = ("business", "grn_no")

    @classmethod
    def generate_grn_no(cls, business):
        date_part = business_localdate(business).strftime("%Y%m%d")
        prefix = f"GRN-{date_part}-"
        last = cls.objects.select_for_update().filter(business=business, grn_no__startswith=prefix).order_by("-grn_no").first()
        next_number = int(last.grn_no.rsplit("-", 1)[-1]) + 1 if last else 1
        return f"{prefix}{next_number:04d}"


class GoodsReceivedItemModel(TimeStampedModel):
    grn = models.ForeignKey(GoodsReceivedModel, on_delete=models.CASCADE, related_name="items")
    purchase_item = models.ForeignKey(PurchaseOrderItemModel, on_delete=models.PROTECT, related_name="received_items")
    product = models.ForeignKey(IngredientModel, on_delete=models.PROTECT, related_name="goods_received_items")
    received_quantity = models.DecimalField(max_digits=12, decimal_places=3)
    purchase_price = models.DecimalField(max_digits=10, decimal_places=2)


class StockMovementModel(TimeStampedModel):
    class MovementType(models.TextChoices):
        PURCHASE = "PURCHASE", "Purchase"
        CONSUMPTION = "CONSUMPTION", "Consumption"
        WASTAGE = "WASTAGE", "Wastage"
        TRANSFER_IN = "TRANSFER_IN", "Transfer In"
        TRANSFER_OUT = "TRANSFER_OUT", "Transfer Out"
        SALE = "SALE", "Sale"
        SALE_RETURN = "SALE_RETURN", "Sale Return"
        ADJUSTMENT_IN = "ADJUSTMENT_IN", "Adjustment In"
        ADJUSTMENT_OUT = "ADJUSTMENT_OUT", "Adjustment Out"

    branch = models.ForeignKey("branches.BranchModel", on_delete=models.CASCADE, related_name="stock_movements")
    warehouse = models.ForeignKey("branches.WarehouseModel", on_delete=models.CASCADE, related_name="stock_movements")
    ingredient = models.ForeignKey(IngredientModel, on_delete=models.CASCADE, related_name="stock_movements")
    movement_type = models.CharField(max_length=20, choices=MovementType.choices)
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    reference_type = models.CharField(max_length=50, null=True, blank=True)
    reference_id = models.UUIDField(null=True, blank=True)
    note = models.TextField(null=True, blank=True)
    created_by = models.ForeignKey("users_auth.User", on_delete=models.SET_NULL, related_name="stock_movements", null=True, blank=True)

    class Meta:
        ordering = ("-created_at", "id")


class InventoryConsumptionModel(TimeStampedModel):
    branch = models.ForeignKey("branches.BranchModel", on_delete=models.CASCADE, related_name="inventory_consumptions")
    warehouse = models.ForeignKey("branches.WarehouseModel", on_delete=models.PROTECT, related_name="inventory_consumptions")
    ingredient = models.ForeignKey(IngredientModel, on_delete=models.PROTECT, related_name="inventory_consumptions")
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    note = models.TextField(null=True, blank=True)
    created_by = models.ForeignKey("users_auth.User", on_delete=models.SET_NULL, related_name="inventory_consumptions", null=True, blank=True)


class StockAdjustmentModel(TimeStampedModel):
    """Manual stock correction. Records are never edited; a mistake is fixed with another adjustment."""

    class AdjustmentType(models.TextChoices):
        ADD = "ADD", "Add"
        REMOVE = "REMOVE", "Remove"
        SET = "SET", "Set to Counted Quantity"

    class Reason(models.TextChoices):
        COUNT_CORRECTION = "COUNT_CORRECTION", "Stock Count Correction"
        OPENING_STOCK = "OPENING_STOCK", "Opening Stock"
        DAMAGED = "DAMAGED", "Damaged"
        EXPIRED = "EXPIRED", "Expired"
        LOST = "LOST", "Lost or Stolen"
        FOUND = "FOUND", "Found"
        OTHER = "OTHER", "Other"

    branch = models.ForeignKey("branches.BranchModel", on_delete=models.CASCADE, related_name="stock_adjustments")
    warehouse = models.ForeignKey("branches.WarehouseModel", on_delete=models.PROTECT, related_name="stock_adjustments")
    ingredient = models.ForeignKey(IngredientModel, on_delete=models.PROTECT, related_name="stock_adjustments")
    adjustment_type = models.CharField(max_length=10, choices=AdjustmentType.choices)
    reason = models.CharField(max_length=20, choices=Reason.choices)
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    previous_quantity = models.DecimalField(max_digits=12, decimal_places=3)
    new_quantity = models.DecimalField(max_digits=12, decimal_places=3)
    difference = models.DecimalField(max_digits=12, decimal_places=3)
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    note = models.TextField(null=True, blank=True)
    created_by = models.ForeignKey("users_auth.User", on_delete=models.SET_NULL, related_name="stock_adjustments", null=True, blank=True)

    class Meta:
        ordering = ("-created_at", "id")


class KitchenWastageModel(TimeStampedModel):
    branch = models.ForeignKey("branches.BranchModel", on_delete=models.CASCADE, related_name="kitchen_wastages")
    warehouse = models.ForeignKey("branches.WarehouseModel", on_delete=models.PROTECT, related_name="kitchen_wastages")
    ingredient = models.ForeignKey(IngredientModel, on_delete=models.PROTECT, related_name="kitchen_wastages")
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    reason = models.CharField(max_length=255, null=True, blank=True)
    note = models.TextField(null=True, blank=True)
    created_by = models.ForeignKey("users_auth.User", on_delete=models.SET_NULL, related_name="kitchen_wastages", null=True, blank=True)


class BranchTransferModel(TimeStampedModel):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    business = models.ForeignKey("users_auth.BusinessModel", on_delete=models.CASCADE, related_name="branch_transfers")
    transfer_no = models.CharField(max_length=30, editable=False)
    from_branch = models.ForeignKey("branches.BranchModel", on_delete=models.CASCADE, related_name="outgoing_transfers")
    from_warehouse = models.ForeignKey("branches.WarehouseModel", on_delete=models.PROTECT, related_name="outgoing_transfers")
    to_branch = models.ForeignKey("branches.BranchModel", on_delete=models.CASCADE, related_name="incoming_transfers")
    to_warehouse = models.ForeignKey("branches.WarehouseModel", on_delete=models.PROTECT, related_name="incoming_transfers")
    transfer_date = models.DateField(default=timezone.localdate)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    notes = models.TextField(null=True, blank=True)
    created_by = models.ForeignKey("users_auth.User", on_delete=models.SET_NULL, related_name="created_branch_transfers", null=True, blank=True)

    class Meta:
        ordering = ("-created_at", "id")
        unique_together = ("business", "transfer_no")

    @classmethod
    def generate_transfer_no(cls, business):
        date_part = business_localdate(business).strftime("%Y%m%d")
        prefix = f"TRF-{date_part}-"
        last = cls.objects.select_for_update().filter(business=business, transfer_no__startswith=prefix).order_by("-transfer_no").first()
        next_number = int(last.transfer_no.rsplit("-", 1)[-1]) + 1 if last else 1
        return f"{prefix}{next_number:04d}"


class BranchTransferItemModel(TimeStampedModel):
    transfer = models.ForeignKey(BranchTransferModel, on_delete=models.CASCADE, related_name="items")
    ingredient = models.ForeignKey(IngredientModel, on_delete=models.PROTECT, related_name="transfer_items")
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0)
