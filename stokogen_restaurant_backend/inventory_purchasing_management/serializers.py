from decimal import Decimal, ROUND_HALF_UP

from rest_framework import serializers

from order_management.serializers import user_can_access_branch
from .models import (
    GoodsReceiptModel, IngredientModel, IngredientStockModel, PurchaseItemModel,
    PurchaseModel, PurchasePaymentModel, StockLotModel, StockMovementModel, SupplierModel,
)


class BranchSerializerMixin:
    def validate_branch(self, branch):
        if not user_can_access_branch(self.context["request"].user, branch):
            raise serializers.ValidationError("This branch is not available for your account.")
        if not branch.business_id:
            raise serializers.ValidationError("The branch must belong to a business.")
        if self.instance and branch.pk != self.instance.branch_id:
            raise serializers.ValidationError("Branch cannot be changed. Create a new record instead.")
        return branch


class SupplierSerializer(BranchSerializerMixin, serializers.ModelSerializer):
    class Meta:
        model = SupplierModel
        fields = ("id", "branch", "name", "contact_person", "email", "phone", "address", "tax_number",
                  "payment_terms_days", "is_active", "notes", "created_at", "updated_at")
        read_only_fields = ("id", "created_at", "updated_at")


class IngredientSerializer(BranchSerializerMixin, serializers.ModelSerializer):
    class Meta:
        model = IngredientModel
        fields = ("id", "branch", "name", "sku", "category", "base_unit", "reorder_level", "is_perishable",
                  "is_active", "storage_instructions", "notes", "created_at", "updated_at")
        read_only_fields = ("id", "created_at", "updated_at")

    def validate_sku(self, value):
        return value.strip().upper()

    def validate_base_unit(self, value):
        if self.instance and value != self.instance.base_unit and self.instance.purchase_items.exists():
            raise serializers.ValidationError("Base unit cannot change after the ingredient is used in a purchase.")
        return value


class PurchaseItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = PurchaseItemModel
        fields = ("id", "ingredient", "ingredient_name", "base_unit", "purchase_unit", "conversion_factor",
                  "quantity", "received_quantity", "unit_cost", "total_cost")
        read_only_fields = ("id", "ingredient_name", "base_unit", "conversion_factor", "received_quantity", "total_cost")


class PurchasePaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = PurchasePaymentModel
        fields = ("id", "purchase", "amount", "payment_method", "reference", "notes", "paid_by", "created_at", "updated_at")
        read_only_fields = fields


class PurchaseSerializer(BranchSerializerMixin, serializers.ModelSerializer):
    items = PurchaseItemSerializer(many=True)
    payments = PurchasePaymentSerializer(many=True, read_only=True)
    balance_due = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    payment_status = serializers.CharField(read_only=True)

    class Meta:
        model = PurchaseModel
        fields = ("id", "branch", "supplier", "warehouse", "purchase_number", "status", "order_date",
                  "expected_delivery_date", "due_date", "supplier_invoice_number", "subtotal", "discount_amount",
                  "tax_amount", "shipping_amount", "total_amount", "paid_amount", "balance_due", "payment_status",
                  "notes", "created_by", "items", "payments", "created_at", "updated_at")
        read_only_fields = ("id", "purchase_number", "status", "subtotal", "total_amount", "paid_amount",
                            "created_by", "created_at", "updated_at")

    def validate(self, attrs):
        if self.instance and self.instance.status != PurchaseModel.Status.DRAFT:
            raise serializers.ValidationError("Only draft purchases can be edited.")
        branch = attrs.get("branch", getattr(self.instance, "branch", None))
        self.validate_branch(branch)
        supplier = attrs.get("supplier", getattr(self.instance, "supplier", None))
        warehouse = attrs.get("warehouse", getattr(self.instance, "warehouse", None))
        if supplier.branch_id != branch.pk or not supplier.is_active:
            raise serializers.ValidationError({"supplier": "Select an active supplier in the purchase branch."})
        if warehouse.branch_id != branch.pk or warehouse.status != "active":
            raise serializers.ValidationError({"warehouse": "Select an active warehouse in the purchase branch."})
        order_date = attrs.get("order_date", getattr(self.instance, "order_date", None))
        if order_date is None:
            from django.utils import timezone
            order_date = timezone.localdate()
        for field in ("expected_delivery_date", "due_date"):
            date = attrs.get(field, getattr(self.instance, field, None))
            if date and date < order_date:
                raise serializers.ValidationError({field: "Cannot be before order_date."})
        if "items" in attrs:
            if not attrs["items"]:
                raise serializers.ValidationError({"items": "At least one purchase item is required."})
            seen = set()
            subtotal = Decimal("0")
            conversions = {"G": ("G", 1), "KG": ("G", 1000), "ML": ("ML", 1), "L": ("ML", 1000), "PIECE": ("PIECE", 1)}
            for item in attrs["items"]:
                if not all(field in item for field in ("ingredient", "purchase_unit", "quantity", "unit_cost")):
                    raise serializers.ValidationError({"items": "Each replacement item requires ingredient, purchase_unit, quantity, and unit_cost."})
                ingredient = item["ingredient"]
                if ingredient.branch_id != branch.pk or not ingredient.is_active:
                    raise serializers.ValidationError({"items": "Select active ingredients in the purchase branch."})
                if ingredient.pk in seen:
                    raise serializers.ValidationError({"items": "An ingredient can appear only once per purchase."})
                seen.add(ingredient.pk)
                base_unit, factor = conversions[item["purchase_unit"]]
                if base_unit != ingredient.base_unit:
                    raise serializers.ValidationError({"items": "Purchase unit is incompatible with ingredient base unit."})
                if base_unit == "PIECE" and item["quantity"] % 1:
                    raise serializers.ValidationError({"items": "PIECE quantities must be whole numbers."})
                item.update(ingredient_name=ingredient.name, base_unit=base_unit, conversion_factor=Decimal(factor))
                item["total_cost"] = (item["quantity"] * item["unit_cost"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                if item["total_cost"] >= Decimal("1000000000000") or item["quantity"] * factor >= Decimal("100000000000"):
                    raise serializers.ValidationError({"items": "Quantity or line total exceeds the supported range."})
                subtotal += item["total_cost"]
        else:
            subtotal = self.instance.subtotal
        discount = attrs.get("discount_amount", getattr(self.instance, "discount_amount", Decimal(0)))
        if discount > subtotal:
            raise serializers.ValidationError({"discount_amount": "Cannot exceed the subtotal."})
        total = subtotal - discount
        for field in ("tax_amount", "shipping_amount"):
            total += attrs.get(field, getattr(self.instance, field, Decimal(0)))
        if subtotal >= Decimal("1000000000000") or total >= Decimal("1000000000000"):
            raise serializers.ValidationError({"items": "Purchase total exceeds the supported range."})
        attrs.update(subtotal=subtotal, total_amount=total)
        return attrs

    def create(self, validated_data):
        items = validated_data.pop("items")
        purchase = PurchaseModel.objects.create(**validated_data)
        for item in items:
            PurchaseItemModel.objects.create(purchase=purchase, **item)
        return purchase

    def update(self, instance, validated_data):
        items = validated_data.pop("items", None)
        instance = super().update(instance, validated_data)
        if items is not None:
            instance.items.all().delete()
            for item in items:
                PurchaseItemModel.objects.create(purchase=instance, **item)
        return instance


class ReceiptItemInputSerializer(serializers.Serializer):
    purchase_item = serializers.UUIDField()
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal("0.001"))
    batch_number = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    expiry_date = serializers.DateField(required=False, allow_null=True)


class ReceiptInputSerializer(serializers.Serializer):
    reference = serializers.CharField(max_length=100)
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    items = ReceiptItemInputSerializer(many=True, allow_empty=False)


class PaymentInputSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"))
    payment_method = serializers.ChoiceField(choices=PurchasePaymentModel._meta.get_field("payment_method").choices)
    reference = serializers.CharField(max_length=100)
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class StockLotSerializer(serializers.ModelSerializer):
    base_unit = serializers.CharField(source="purchase_item.base_unit", read_only=True)
    class Meta:
        model = StockLotModel
        fields = ("id", "receipt", "purchase_item", "warehouse", "ingredient", "base_unit", "batch_number",
                  "expiry_date", "received_quantity", "quantity_remaining", "created_at", "updated_at")
        read_only_fields = fields


class GoodsReceiptSerializer(serializers.ModelSerializer):
    lots = StockLotSerializer(many=True, read_only=True)
    class Meta:
        model = GoodsReceiptModel
        fields = ("id", "purchase", "reference", "notes", "received_by", "lots", "created_at", "updated_at")
        read_only_fields = fields


class StockSerializer(serializers.ModelSerializer):
    ingredient_name = serializers.CharField(source="ingredient.name", read_only=True)
    base_unit = serializers.CharField(source="ingredient.base_unit", read_only=True)
    reorder_level = serializers.DecimalField(source="ingredient.reorder_level", max_digits=14, decimal_places=3, read_only=True)
    usable_quantity = serializers.DecimalField(max_digits=14, decimal_places=3, read_only=True)
    low_stock = serializers.SerializerMethodField()

    class Meta:
        model = IngredientStockModel
        fields = ("id", "warehouse", "ingredient", "ingredient_name", "base_unit", "quantity_on_hand",
                  "usable_quantity", "reorder_level", "low_stock", "updated_at")
        read_only_fields = fields

    def get_low_stock(self, obj):
        return obj.usable_quantity <= obj.ingredient.reorder_level


class StockMovementSerializer(serializers.ModelSerializer):
    warehouse = serializers.UUIDField(source="lot.warehouse_id", read_only=True)
    ingredient = serializers.UUIDField(source="lot.ingredient_id", read_only=True)
    class Meta:
        model = StockMovementModel
        fields = ("id", "lot", "warehouse", "ingredient", "quantity", "reason", "reference", "notes", "created_by", "created_at")
        read_only_fields = fields


class AdjustmentInputSerializer(serializers.Serializer):
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3)
    reason = serializers.ChoiceField(choices=("USAGE", "WASTE", "CORRECTION"))
    reference = serializers.CharField(max_length=100)
    notes = serializers.CharField(allow_blank=False)

    def validate(self, attrs):
        if attrs["quantity"] == 0:
            raise serializers.ValidationError({"quantity": "Must be non-zero."})
        if attrs["reason"] in ("USAGE", "WASTE") and attrs["quantity"] > 0:
            raise serializers.ValidationError({"quantity": "Usage and waste must reduce stock; use a negative quantity."})
        return attrs
