from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from branches.models import BranchModel, WarehouseModel
from branches.serializers import BranchLiteSerializer, WarehouseSerializer
from core.utils.timezones import branch_localdate, business_localdate
from inventory_purchasing_management.models import (
    BranchTransferItemModel,
    BranchTransferModel,
    GoodsReceivedItemModel,
    GoodsReceivedModel,
    IngredientCategoryModel,
    IngredientModel,
    IngredientStockModel,
    InventoryConsumptionModel,
    KitchenWastageModel,
    PurchaseOrderItemModel,
    PurchaseOrderModel,
    RecipeIngredientModel,
    StockAdjustmentModel,
    StockMovementModel,
    SupplierModel,
    SupplierPaymentModel,
    UnitModel,
)
from inventory_purchasing_management.stock import decrease_stock, get_stock, increase_stock
from inventory_purchasing_management.supplier_ledger import (
    CONFIRMED_STATUSES,
    completed_payments,
    supplier_owed,
    sync_purchase_order_payments,
    sync_supplier_balance,
)
from menu_management.models import MenuItem, MenuItemVariant
from users_auth.models import BusinessModel, User
from users_auth.serializers import UserSerializer


def get_user_business(user):
    try:
        return user.business_owner
    except BusinessModel.DoesNotExist:
        staff = getattr(user, "staff_profile", None)
        return staff.business if staff else None


def user_can_access_branch(user, branch):
    if user.role == User.Role.SUPER_ADMIN:
        return True
    business = get_user_business(user)
    if user.role == User.Role.BUSINESS_ADMIN:
        return bool(business and branch.business_id == business.id)
    staff = getattr(user, "staff_profile", None)
    return bool(staff and staff.status == "active" and staff.branch_id == branch.id)


class InventoryValidationMixin:
    def user_business(self):
        business = get_user_business(self.context["request"].user)
        if not business:
            raise serializers.ValidationError("No business is available for your account.")
        return business

    def validate_business_object(self, obj, field):
        business = self.user_business()
        if obj and obj.business_id != business.id:
            raise serializers.ValidationError({field: "This record does not belong to your business."})
        return obj

    def validate_branch(self, branch, field="branch_id"):
        if not user_can_access_branch(self.context["request"].user, branch):
            raise serializers.ValidationError({field: "This branch is not available for your account."})
        return branch

    def validate_warehouse(self, warehouse, branch, field="warehouse_id"):
        if warehouse.branch_id != branch.id:
            raise serializers.ValidationError({field: "Warehouse must belong to the selected branch."})
        return warehouse


class UnitSerializer(InventoryValidationMixin, serializers.ModelSerializer):
    business_id = serializers.UUIDField(source="business.id", read_only=True)

    class Meta:
        model = UnitModel
        fields = ("id", "business_id", "name", "short_name", "status", "created_at", "updated_at")
        read_only_fields = ("id", "business_id", "created_at", "updated_at")
        validators = []

    def validate(self, attrs):
        business = self.user_business()
        for field in ("name", "short_name"):
            value = attrs.get(field, getattr(self.instance, field, None))
            duplicate = UnitModel.objects.filter(business=business, **{f"{field}__iexact": value})
            if self.instance:
                duplicate = duplicate.exclude(pk=self.instance.pk)
            if duplicate.exists():
                raise serializers.ValidationError({field: f"Unit {field} already exists."})
        attrs["business"] = business
        return attrs


class SupplierSerializer(InventoryValidationMixin, serializers.ModelSerializer):
    business_id = serializers.UUIDField(source="business.id", read_only=True)

    class Meta:
        model = SupplierModel
        fields = ("id", "business_id", "name", "contact_person", "email", "phone", "address", "tax_number",
                  "opening_balance", "current_balance", "status", "created_at", "updated_at")
        read_only_fields = ("id", "business_id", "current_balance", "created_at", "updated_at")
        validators = []

    def validate(self, attrs):
        business = self.user_business()
        name = attrs.get("name", getattr(self.instance, "name", None))
        duplicate = SupplierModel.objects.filter(business=business, name__iexact=name)
        if self.instance:
            duplicate = duplicate.exclude(pk=self.instance.pk)
        if duplicate.exists():
            raise serializers.ValidationError({"name": "Supplier with this name already exists."})
        attrs["business"] = business
        return attrs

    def create(self, validated_data):
        validated_data["current_balance"] = validated_data.get("opening_balance", Decimal("0.00"))
        return super().create(validated_data)

    @transaction.atomic
    def update(self, instance, validated_data):
        supplier = super().update(instance, validated_data)
        return sync_supplier_balance(supplier)


class SupplierLiteSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()


class IngredientCategorySerializer(InventoryValidationMixin, serializers.ModelSerializer):
    business_id = serializers.UUIDField(source="business.id", read_only=True)

    class Meta:
        model = IngredientCategoryModel
        fields = ("id", "business_id", "name", "description", "status", "created_at", "updated_at")
        read_only_fields = ("id", "business_id", "created_at", "updated_at")
        validators = []

    def validate(self, attrs):
        business = self.user_business()
        name = attrs.get("name", getattr(self.instance, "name", None))
        duplicate = IngredientCategoryModel.objects.filter(business=business, name__iexact=name)
        if self.instance:
            duplicate = duplicate.exclude(pk=self.instance.pk)
        if duplicate.exists():
            raise serializers.ValidationError({"name": "Category with this name already exists."})
        attrs["business"] = business
        return attrs


class IngredientSerializer(InventoryValidationMixin, serializers.ModelSerializer):
    business_id = serializers.UUIDField(source="business.id", read_only=True)
    category_id = serializers.PrimaryKeyRelatedField(queryset=IngredientCategoryModel.objects.all(), source="category", required=False, allow_null=True)
    unit_id = serializers.PrimaryKeyRelatedField(queryset=UnitModel.objects.all(), source="unit")
    unit = UnitSerializer(read_only=True)

    class Meta:
        model = IngredientModel
        fields = ("id", "business_id", "category_id", "unit", "unit_id", "name", "sku", "cost_per_unit",
                  "reorder_level", "is_perishable", "status", "created_at", "updated_at")
        read_only_fields = ("id", "business_id", "unit", "created_at", "updated_at")
        validators = []

    def validate(self, attrs):
        business = self.user_business()
        attrs["business"] = business
        self.validate_business_object(attrs.get("category"), "category_id")
        self.validate_business_object(attrs.get("unit"), "unit_id")
        for field in ("name", "sku"):
            value = attrs.get(field, getattr(self.instance, field, None))
            duplicate = IngredientModel.objects.filter(business=business, **{f"{field}__iexact": value})
            if self.instance:
                duplicate = duplicate.exclude(pk=self.instance.pk)
            if duplicate.exists():
                raise serializers.ValidationError({field: f"Ingredient {field} already exists."})
        return attrs


class RecipeIngredientSerializer(InventoryValidationMixin, serializers.ModelSerializer):
    business_id = serializers.UUIDField(source="business.id", read_only=True)
    menu_item_id = serializers.PrimaryKeyRelatedField(
        queryset=MenuItem.objects.select_related("category", "category__branch").filter(is_deleted=False), source="menu_item",
    )
    menu_item_name = serializers.CharField(source="menu_item.name", read_only=True)
    variant_id = serializers.PrimaryKeyRelatedField(
        queryset=MenuItemVariant.objects.all(), source="variant", required=False, allow_null=True,
    )
    variant_name = serializers.CharField(source="variant.name", read_only=True, default=None)
    ingredient_id = serializers.PrimaryKeyRelatedField(queryset=IngredientModel.objects.all(), source="ingredient")
    ingredient = IngredientSerializer(read_only=True)

    class Meta:
        model = RecipeIngredientModel
        fields = ("id", "business_id", "menu_item_id", "menu_item_name", "variant_id", "variant_name", "ingredient_id",
                  "ingredient", "quantity", "note", "created_at", "updated_at")
        read_only_fields = ("id", "business_id", "menu_item_name", "variant_name", "ingredient", "created_at", "updated_at")
        validators = []

    def validate(self, attrs):
        business = self.user_business()
        menu_item = attrs.get("menu_item", getattr(self.instance, "menu_item", None))
        variant = attrs.get("variant", getattr(self.instance, "variant", None))
        ingredient = attrs.get("ingredient", getattr(self.instance, "ingredient", None))
        branch = menu_item.category.branch
        if branch.business_id != business.id:
            raise serializers.ValidationError({"menu_item_id": "This menu item does not belong to your business."})
        self.validate_branch(branch, "menu_item_id")
        if variant and variant.food_item_id != menu_item.id:
            raise serializers.ValidationError({"variant_id": "Variant must belong to the selected menu item."})
        self.validate_business_object(ingredient, "ingredient_id")
        if attrs.get("quantity", getattr(self.instance, "quantity", None)) <= 0:
            raise serializers.ValidationError({"quantity": "Quantity must be greater than zero."})
        duplicate = RecipeIngredientModel.objects.filter(menu_item=menu_item, variant=variant, ingredient=ingredient)
        if self.instance:
            duplicate = duplicate.exclude(pk=self.instance.pk)
        if duplicate.exists():
            raise serializers.ValidationError({"ingredient_id": "This ingredient is already in the recipe."})
        attrs["business"] = business
        return attrs


class IngredientStockSerializer(serializers.ModelSerializer):
    ingredient = IngredientSerializer(read_only=True)
    branch = BranchLiteSerializer(read_only=True)
    warehouse = WarehouseSerializer(read_only=True)
    is_low_stock = serializers.SerializerMethodField()

    class Meta:
        model = IngredientStockModel
        fields = ("id", "branch", "warehouse", "ingredient", "quantity", "avg_cost", "last_purchase_price", "is_low_stock",
                  "created_at", "updated_at")
        read_only_fields = fields

    def get_is_low_stock(self, obj):
        level = obj.ingredient.reorder_level
        return bool(level) and obj.quantity <= level


class StockLocationSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()


class StockIngredientSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    sku = serializers.CharField()
    unit = serializers.CharField(source="unit.short_name")


class StockMovementSerializer(serializers.ModelSerializer):
    branch = StockLocationSerializer(read_only=True)
    warehouse = StockLocationSerializer(read_only=True)
    ingredient = StockIngredientSerializer(read_only=True)
    value = serializers.SerializerMethodField()
    created_by_email = serializers.EmailField(source="created_by.email", read_only=True, default=None)

    class Meta:
        model = StockMovementModel
        fields = ("id", "branch", "warehouse", "ingredient", "movement_type", "quantity", "unit_cost", "value",
                  "reference_type", "reference_id", "note", "created_by_email", "created_at")
        read_only_fields = fields

    def get_value(self, obj):
        return str((obj.quantity * obj.unit_cost).quantize(Decimal("0.01")))


class StockAdjustmentSerializer(InventoryValidationMixin, serializers.ModelSerializer):
    branch_id = serializers.PrimaryKeyRelatedField(queryset=BranchModel.objects.all(), source="branch", write_only=True)
    warehouse_id = serializers.PrimaryKeyRelatedField(
        queryset=WarehouseModel.objects.select_related("branch"), source="warehouse", write_only=True,
    )
    ingredient_id = serializers.PrimaryKeyRelatedField(queryset=IngredientModel.objects.all(), source="ingredient", write_only=True)
    branch = StockLocationSerializer(read_only=True)
    warehouse = StockLocationSerializer(read_only=True)
    ingredient = StockIngredientSerializer(read_only=True)
    unit_cost = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0"), required=False)
    created_by_email = serializers.EmailField(source="created_by.email", read_only=True, default=None)

    class Meta:
        model = StockAdjustmentModel
        fields = ("id", "branch_id", "warehouse_id", "ingredient_id", "branch", "warehouse", "ingredient", "adjustment_type",
                  "reason", "quantity", "unit_cost", "previous_quantity", "new_quantity", "difference", "note",
                  "created_by_email", "created_at")
        read_only_fields = ("id", "branch", "warehouse", "ingredient", "previous_quantity", "new_quantity", "difference",
                            "created_by_email", "created_at")

    def validate(self, attrs):
        branch = attrs["branch"]
        self.validate_branch(branch)
        self.validate_warehouse(attrs["warehouse"], branch)
        self.validate_business_object(attrs["ingredient"], "ingredient_id")
        adjustment_type = attrs["adjustment_type"]
        if attrs["quantity"] < 0 or (adjustment_type != StockAdjustmentModel.AdjustmentType.SET and attrs["quantity"] == 0):
            raise serializers.ValidationError({"quantity": "Quantity must be greater than zero (zero is allowed only for SET)."})
        if "unit_cost" in attrs and adjustment_type == StockAdjustmentModel.AdjustmentType.REMOVE:
            raise serializers.ValidationError({"unit_cost": "unit_cost is only used when stock is added."})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        branch, warehouse, ingredient = validated_data["branch"], validated_data["warehouse"], validated_data["ingredient"]
        adjustment_type, quantity = validated_data["adjustment_type"], validated_data["quantity"]
        stock = get_stock(branch, warehouse, ingredient)
        previous = stock.quantity
        if adjustment_type == StockAdjustmentModel.AdjustmentType.ADD:
            difference = quantity
        elif adjustment_type == StockAdjustmentModel.AdjustmentType.REMOVE:
            difference = -quantity
        else:
            difference = quantity - previous
        if difference == 0:
            raise serializers.ValidationError({"quantity": f"Stock is already {previous}; nothing to adjust."})
        if previous + difference < 0:
            raise serializers.ValidationError({"quantity": f"Cannot remove {quantity}; only {previous} in stock."})
        # Added stock is valued at the given cost, else the current average cost (or the ingredient cost for new stock).
        unit_cost = validated_data.pop("unit_cost", None)
        if difference < 0 or unit_cost is None:
            unit_cost = stock.avg_cost or ingredient.cost_per_unit
        adjustment = StockAdjustmentModel.objects.create(
            previous_quantity=previous, new_quantity=previous + difference, difference=difference, unit_cost=unit_cost,
            created_by=self.context["request"].user, **validated_data,
        )
        movement = dict(branch=branch, warehouse=warehouse, ingredient=ingredient, reference=adjustment,
                        note=adjustment.note or adjustment.get_reason_display(), user=adjustment.created_by)
        if difference > 0:
            increase_stock(quantity=difference, unit_cost=unit_cost, movement_type=StockMovementModel.MovementType.ADJUSTMENT_IN,
                           is_purchase=False, **movement)
        else:
            decrease_stock(quantity=-difference, movement_type=StockMovementModel.MovementType.ADJUSTMENT_OUT, **movement)
        return adjustment


class PurchaseOrderItemSerializer(serializers.ModelSerializer):
    ingredient_id = serializers.PrimaryKeyRelatedField(queryset=IngredientModel.objects.all(), source="ingredient")
    ingredient = IngredientSerializer(read_only=True)

    class Meta:
        model = PurchaseOrderItemModel
        fields = ("id", "ingredient", "ingredient_id", "quantity", "unit_price", "total_price", "received_quantity", "note", "created_at", "updated_at")
        read_only_fields = ("id", "ingredient", "total_price", "received_quantity", "created_at", "updated_at")

    def validate(self, attrs):
        if attrs.get("quantity") <= 0:
            raise serializers.ValidationError({"quantity": "Quantity must be greater than zero."})
        if attrs.get("unit_price") < 0:
            raise serializers.ValidationError({"unit_price": "Unit price cannot be negative."})
        return attrs


class PurchaseOrderSerializer(InventoryValidationMixin, serializers.ModelSerializer):
    branch = BranchLiteSerializer(read_only=True)
    branch_id = serializers.PrimaryKeyRelatedField(queryset=BranchModel.objects.all(), source="branch")
    warehouse = WarehouseSerializer(read_only=True)
    warehouse_id = serializers.PrimaryKeyRelatedField(queryset=WarehouseModel.objects.select_related("branch"), source="warehouse")
    supplier = SupplierSerializer(read_only=True)
    supplier_id = serializers.PrimaryKeyRelatedField(queryset=SupplierModel.objects.all(), source="supplier")
    items = PurchaseOrderItemSerializer(many=True)
    payable_amount = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    # Create only, recorded as a supplier payment. Later payments use /api/supplier-payments/.
    paid_amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"), required=False)
    created_by = UserSerializer(read_only=True)

    class Meta:
        model = PurchaseOrderModel
        fields = ("id", "business", "purchase_number", "branch", "branch_id", "warehouse", "warehouse_id", "supplier",
                  "supplier_id", "purchase_date", "expected_delivery_date", "status", "subtotal", "discount_amount",
                  "tax_amount", "shipping_charge", "paid_amount", "payable_amount", "payment_status", "notes",
                  "items", "created_by", "created_at", "updated_at")
        read_only_fields = ("id", "business", "purchase_number", "branch", "warehouse", "supplier", "subtotal",
                            "payment_status", "created_by", "created_at", "updated_at")
        validators = []

    def validate(self, attrs):
        business = self.user_business()
        branch = attrs.get("branch", getattr(self.instance, "branch", None))
        warehouse = attrs.get("warehouse", getattr(self.instance, "warehouse", None))
        self.validate_branch(branch)
        self.validate_warehouse(warehouse, branch)
        self.validate_business_object(attrs.get("supplier"), "supplier_id")
        for item in attrs.get("items", []):
            self.validate_business_object(item["ingredient"], "ingredient_id")
        self._validate_payments(attrs)
        attrs["business"] = business
        return attrs

    def _validate_payments(self, attrs):
        status_value = attrs.get("status", getattr(self.instance, "status", PurchaseOrderModel.Status.DRAFT))
        if self.instance is None:
            if attrs.get("paid_amount") and status_value not in CONFIRMED_STATUSES:
                raise serializers.ValidationError({"paid_amount": "Only a confirmed (ORDERED) purchase order can be paid."})
            return
        if "paid_amount" in attrs:
            raise serializers.ValidationError({"paid_amount": "Use /api/supplier-payments/ to record payments."})
        if not completed_payments(purchase_order=self.instance).exists():
            return
        if "supplier" in attrs and attrs["supplier"].pk != self.instance.supplier_id:
            raise serializers.ValidationError({"supplier_id": "A purchase order with payments cannot change supplier."})
        if status_value not in CONFIRMED_STATUSES:
            raise serializers.ValidationError({"status": "A purchase order with payments must stay confirmed. Void its payments first."})

    def _set_totals(self, po):
        subtotal = Decimal("0.00")
        for item in po.items.all():
            item.total_price = item.quantity * item.unit_price
            item.save(update_fields=("total_price", "updated_at"))
            subtotal += item.total_price
        po.subtotal = subtotal
        po.save(update_fields=("subtotal", "updated_at"))
        sync_purchase_order_payments(po)
        if po.paid_amount > po.payable_amount:
            raise serializers.ValidationError(
                {"subtotal": f"The payable amount cannot be less than the {po.paid_amount} already paid."}
            )

    @transaction.atomic
    def create(self, validated_data):
        items = validated_data.pop("items")
        validated_data["created_by"] = self.context["request"].user
        validated_data["purchase_number"] = PurchaseOrderModel.generate_purchase_number(validated_data["business"])
        validated_data.setdefault("purchase_date", branch_localdate(validated_data["branch"]))
        paid_amount = validated_data.pop("paid_amount", None)
        po = PurchaseOrderModel.objects.create(**validated_data)
        for item in items:
            PurchaseOrderItemModel.objects.create(purchase_order=po, **item)
        self._set_totals(po)
        if paid_amount:
            if paid_amount > po.payable_amount:
                raise serializers.ValidationError({"paid_amount": "Paid amount cannot be more than the payable amount."})
            SupplierPaymentModel.objects.create(
                business=po.business, payment_number=SupplierPaymentModel.generate_payment_number(po.business),
                supplier=po.supplier, purchase_order=po, amount=paid_amount, payment_method=SupplierPaymentModel.Method.OTHER,
                payment_date=po.purchase_date, note="Recorded when the purchase order was created.", created_by=po.created_by,
            )
            sync_purchase_order_payments(po)
        sync_supplier_balance(po.supplier)
        return po

    @transaction.atomic
    def update(self, instance, validated_data):
        items = validated_data.pop("items", None)
        previous_supplier = instance.supplier
        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save()
        if items is not None:
            instance.items.all().delete()
            for item in items:
                PurchaseOrderItemModel.objects.create(purchase_order=instance, **item)
        self._set_totals(instance)
        sync_supplier_balance(instance.supplier)
        if previous_supplier.pk != instance.supplier_id:
            sync_supplier_balance(previous_supplier)
        return instance


class GoodsReceivedItemSerializer(serializers.ModelSerializer):
    purchase_item_id = serializers.PrimaryKeyRelatedField(queryset=PurchaseOrderItemModel.objects.select_related("purchase_order", "ingredient"), source="purchase_item")
    product = IngredientSerializer(read_only=True)

    class Meta:
        model = GoodsReceivedItemModel
        fields = ("id", "purchase_item_id", "product", "received_quantity", "purchase_price", "created_at", "updated_at")
        read_only_fields = ("id", "product", "created_at", "updated_at")

    def validate(self, attrs):
        if attrs.get("received_quantity") <= 0:
            raise serializers.ValidationError({"received_quantity": "Received quantity must be greater than zero."})
        if attrs.get("purchase_price") < 0:
            raise serializers.ValidationError({"purchase_price": "Purchase price cannot be negative."})
        return attrs


class GoodsReceivedSerializer(InventoryValidationMixin, serializers.ModelSerializer):
    purchase_ref_id = serializers.PrimaryKeyRelatedField(queryset=PurchaseOrderModel.objects.select_related("business", "branch", "warehouse"), source="purchase_ref")
    branch = BranchLiteSerializer(read_only=True)
    items = GoodsReceivedItemSerializer(many=True)
    created_by = UserSerializer(read_only=True)

    class Meta:
        model = GoodsReceivedModel
        fields = ("id", "business", "grn_no", "purchase_ref", "purchase_ref_id", "branch", "warehouse", "received_date",
                  "notes", "items", "created_by", "created_at", "updated_at")
        read_only_fields = ("id", "business", "grn_no", "purchase_ref", "branch", "warehouse", "created_by", "created_at", "updated_at")

    def validate(self, attrs):
        po = attrs["purchase_ref"]
        self.validate_branch(po.branch)
        self.validate_business_object(po, "purchase_ref_id")
        if po.status == PurchaseOrderModel.Status.CANCELLED:
            raise serializers.ValidationError({"purchase_ref_id": "Cancelled purchase cannot be received."})
        for item in attrs.get("items", []):
            purchase_item = item["purchase_item"]
            if purchase_item.purchase_order_id != po.id:
                raise serializers.ValidationError({"purchase_item_id": "Purchase item must belong to purchase_ref."})
            remaining = purchase_item.quantity - purchase_item.received_quantity
            if item["received_quantity"] > remaining:
                raise serializers.ValidationError({"received_quantity": "Cannot receive more than remaining quantity."})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        items = validated_data.pop("items")
        po = PurchaseOrderModel.objects.select_for_update().get(pk=validated_data["purchase_ref"].pk)
        validated_data.setdefault("received_date", branch_localdate(po.branch))
        grn = GoodsReceivedModel.objects.create(
            business=po.business, branch=po.branch, warehouse=po.warehouse,
            grn_no=GoodsReceivedModel.generate_grn_no(po.business),
            created_by=self.context["request"].user, **validated_data,
        )
        for item in items:
            purchase_item = PurchaseOrderItemModel.objects.select_for_update().get(pk=item["purchase_item"].pk)
            gri = GoodsReceivedItemModel.objects.create(grn=grn, product=purchase_item.ingredient, **item)
            purchase_item.received_quantity += gri.received_quantity
            purchase_item.save(update_fields=("received_quantity", "updated_at"))
            increase_stock(
                branch=po.branch, warehouse=po.warehouse, ingredient=purchase_item.ingredient,
                quantity=gri.received_quantity, unit_cost=gri.purchase_price,
                movement_type=StockMovementModel.MovementType.PURCHASE, reference=grn, user=self.context["request"].user,
            )
        all_items = po.items.all()
        if all(item.received_quantity >= item.quantity for item in all_items):
            po.status = PurchaseOrderModel.Status.RECEIVED
        elif any(item.received_quantity > 0 for item in all_items):
            po.status = PurchaseOrderModel.Status.PARTIAL_RECEIVED
        po.save(update_fields=("status", "updated_at"))
        sync_supplier_balance(po.supplier)
        return grn


class StockDecreaseSerializer(InventoryValidationMixin, serializers.ModelSerializer):
    branch_id = serializers.PrimaryKeyRelatedField(queryset=BranchModel.objects.all(), source="branch")
    warehouse_id = serializers.PrimaryKeyRelatedField(queryset=WarehouseModel.objects.select_related("branch"), source="warehouse")
    ingredient_id = serializers.PrimaryKeyRelatedField(queryset=IngredientModel.objects.all(), source="ingredient")

    def validate(self, attrs):
        branch = attrs["branch"]
        self.validate_branch(branch)
        self.validate_warehouse(attrs["warehouse"], branch)
        self.validate_business_object(attrs["ingredient"], "ingredient_id")
        if attrs["quantity"] <= 0:
            raise serializers.ValidationError({"quantity": "Quantity must be greater than zero."})
        stock = get_stock(branch, attrs["warehouse"], attrs["ingredient"])
        attrs["unit_cost"] = stock.avg_cost
        return attrs


class InventoryConsumptionSerializer(StockDecreaseSerializer):
    class Meta:
        model = InventoryConsumptionModel
        fields = ("id", "branch_id", "warehouse_id", "ingredient_id", "quantity", "unit_cost", "note", "created_by", "created_at", "updated_at")
        read_only_fields = ("id", "unit_cost", "created_by", "created_at", "updated_at")

    @transaction.atomic
    def create(self, validated_data):
        obj = InventoryConsumptionModel.objects.create(created_by=self.context["request"].user, **validated_data)
        decrease_stock(branch=obj.branch, warehouse=obj.warehouse, ingredient=obj.ingredient, quantity=obj.quantity,
                       movement_type=StockMovementModel.MovementType.CONSUMPTION, reference=obj, note=obj.note, user=obj.created_by)
        return obj


class KitchenWastageSerializer(StockDecreaseSerializer):
    class Meta:
        model = KitchenWastageModel
        fields = ("id", "branch_id", "warehouse_id", "ingredient_id", "quantity", "unit_cost", "reason", "note", "created_by", "created_at", "updated_at")
        read_only_fields = ("id", "unit_cost", "created_by", "created_at", "updated_at")

    @transaction.atomic
    def create(self, validated_data):
        obj = KitchenWastageModel.objects.create(created_by=self.context["request"].user, **validated_data)
        decrease_stock(branch=obj.branch, warehouse=obj.warehouse, ingredient=obj.ingredient, quantity=obj.quantity,
                       movement_type=StockMovementModel.MovementType.WASTAGE, reference=obj, note=obj.note, user=obj.created_by)
        return obj


class BranchTransferItemSerializer(serializers.ModelSerializer):
    ingredient_id = serializers.PrimaryKeyRelatedField(queryset=IngredientModel.objects.all(), source="ingredient")

    class Meta:
        model = BranchTransferItemModel
        fields = ("id", "ingredient_id", "quantity", "unit_cost", "created_at", "updated_at")
        read_only_fields = ("id", "unit_cost", "created_at", "updated_at")

    def validate(self, attrs):
        if attrs.get("quantity") <= 0:
            raise serializers.ValidationError({"quantity": "Quantity must be greater than zero."})
        return attrs


class BranchTransferSerializer(InventoryValidationMixin, serializers.ModelSerializer):
    from_branch_id = serializers.PrimaryKeyRelatedField(queryset=BranchModel.objects.all(), source="from_branch")
    from_warehouse_id = serializers.PrimaryKeyRelatedField(queryset=WarehouseModel.objects.select_related("branch"), source="from_warehouse")
    to_branch_id = serializers.PrimaryKeyRelatedField(queryset=BranchModel.objects.all(), source="to_branch")
    to_warehouse_id = serializers.PrimaryKeyRelatedField(queryset=WarehouseModel.objects.select_related("branch"), source="to_warehouse")
    items = BranchTransferItemSerializer(many=True)
    created_by = UserSerializer(read_only=True)

    class Meta:
        model = BranchTransferModel
        fields = ("id", "business", "transfer_no", "from_branch_id", "from_warehouse_id", "to_branch_id", "to_warehouse_id",
                  "transfer_date", "status", "notes", "items", "created_by", "created_at", "updated_at")
        read_only_fields = ("id", "business", "transfer_no", "created_by", "created_at", "updated_at")

    def validate(self, attrs):
        business = self.user_business()
        from_branch = attrs.get("from_branch", getattr(self.instance, "from_branch", None))
        to_branch = attrs.get("to_branch", getattr(self.instance, "to_branch", None))
        from_warehouse = attrs.get("from_warehouse", getattr(self.instance, "from_warehouse", None))
        to_warehouse = attrs.get("to_warehouse", getattr(self.instance, "to_warehouse", None))
        self.validate_branch(from_branch, "from_branch_id")
        self.validate_branch(to_branch, "to_branch_id")
        self.validate_warehouse(from_warehouse, from_branch, "from_warehouse_id")
        self.validate_warehouse(to_warehouse, to_branch, "to_warehouse_id")
        for item in attrs.get("items", []):
            self.validate_business_object(item["ingredient"], "ingredient_id")
        attrs["business"] = business
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        items = validated_data.pop("items")
        validated_data["transfer_no"] = BranchTransferModel.generate_transfer_no(validated_data["business"])
        validated_data.setdefault("transfer_date", branch_localdate(validated_data["from_branch"]))
        validated_data["created_by"] = self.context["request"].user
        transfer = BranchTransferModel.objects.create(**validated_data)
        for item in items:
            stock = get_stock(transfer.from_branch, transfer.from_warehouse, item["ingredient"])
            BranchTransferItemModel.objects.create(transfer=transfer, unit_cost=stock.avg_cost, **item)
        if transfer.status == BranchTransferModel.Status.COMPLETED:
            self._apply_transfer(transfer)
        return transfer

    @transaction.atomic
    def update(self, instance, validated_data):
        previous_status = instance.status
        items = validated_data.pop("items", None)
        if previous_status == BranchTransferModel.Status.COMPLETED:
            raise serializers.ValidationError("Completed transfers cannot be changed.")
        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save()
        if items is not None:
            instance.items.all().delete()
            for item in items:
                stock = get_stock(instance.from_branch, instance.from_warehouse, item["ingredient"])
                BranchTransferItemModel.objects.create(transfer=instance, unit_cost=stock.avg_cost, **item)
        if previous_status != BranchTransferModel.Status.COMPLETED and instance.status == BranchTransferModel.Status.COMPLETED:
            self._apply_transfer(instance)
        return instance

    def _apply_transfer(self, transfer):
        for item in transfer.items.all():
            decrease_stock(branch=transfer.from_branch, warehouse=transfer.from_warehouse, ingredient=item.ingredient,
                           quantity=item.quantity, movement_type=StockMovementModel.MovementType.TRANSFER_OUT,
                           reference=transfer, note=transfer.notes, user=transfer.created_by)
            increase_stock(branch=transfer.to_branch, warehouse=transfer.to_warehouse, ingredient=item.ingredient,
                           quantity=item.quantity, unit_cost=item.unit_cost, movement_type=StockMovementModel.MovementType.TRANSFER_IN,
                           reference=transfer, note=transfer.notes, user=transfer.created_by)


class SupplierPaymentPurchaseOrderSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    purchase_number = serializers.CharField()


class SupplierPaymentSerializer(InventoryValidationMixin, serializers.ModelSerializer):
    supplier_id = serializers.PrimaryKeyRelatedField(
        queryset=SupplierModel.objects.all(), source="supplier", write_only=True, required=False,
    )
    purchase_order_id = serializers.PrimaryKeyRelatedField(
        queryset=PurchaseOrderModel.objects.select_related("branch", "supplier"), source="purchase_order",
        write_only=True, required=False, allow_null=True,
    )
    supplier = SupplierLiteSerializer(read_only=True)
    purchase_order = SupplierPaymentPurchaseOrderSerializer(read_only=True)
    payment_date = serializers.DateField(required=False)
    created_by_email = serializers.EmailField(source="created_by.email", read_only=True, default=None)
    voided_by_email = serializers.EmailField(source="voided_by.email", read_only=True, default=None)

    class Meta:
        model = SupplierPaymentModel
        fields = ("id", "payment_number", "supplier_id", "purchase_order_id", "supplier", "purchase_order", "amount",
                  "payment_method", "payment_date", "status", "transaction_reference", "note", "created_by_email",
                  "voided_at", "voided_by_email", "void_reason", "created_at")
        read_only_fields = ("id", "payment_number", "supplier", "purchase_order", "status", "created_by_email",
                            "voided_at", "voided_by_email", "void_reason", "created_at")

    def validate(self, attrs):
        business = self.user_business()
        po = attrs.get("purchase_order")
        supplier = attrs.get("supplier")
        if attrs["amount"] <= 0:
            raise serializers.ValidationError({"amount": "Amount must be greater than zero."})
        if po:
            self.validate_business_object(po, "purchase_order_id")
            self.validate_branch(po.branch, "purchase_order_id")
            if supplier and supplier.pk != po.supplier_id:
                raise serializers.ValidationError({"supplier_id": "The purchase order belongs to another supplier."})
            if po.status not in CONFIRMED_STATUSES:
                raise serializers.ValidationError({"purchase_order_id": f"A {po.status} purchase order cannot be paid."})
            attrs["supplier"] = po.supplier
        elif not supplier:
            raise serializers.ValidationError({"supplier_id": "Send supplier_id, purchase_order_id, or both."})
        elif self.context["request"].user.role != User.Role.BUSINESS_ADMIN:
            raise serializers.ValidationError({"purchase_order_id": "Only business admins can pay a supplier on account."})
        self.validate_business_object(attrs["supplier"], "supplier_id")
        attrs["business"] = business
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        po = validated_data.get("purchase_order")
        supplier = SupplierModel.objects.select_for_update().get(pk=validated_data["supplier"].pk)
        if po:
            po = PurchaseOrderModel.objects.select_for_update().get(pk=po.pk)
            due = po.payable_amount - po.paid_amount
            if validated_data["amount"] > due:
                raise serializers.ValidationError({"amount": f"Amount is more than the {due} due on this purchase order."})
        else:
            owed = supplier_owed(supplier)
            if validated_data["amount"] > owed:
                raise serializers.ValidationError({"amount": f"Amount is more than the {owed} owed to this supplier."})
        validated_data.setdefault("payment_date", business_localdate(validated_data["business"]))
        payment = SupplierPaymentModel.objects.create(
            payment_number=SupplierPaymentModel.generate_payment_number(validated_data["business"]),
            created_by=self.context["request"].user, **validated_data,
        )
        if po:
            sync_purchase_order_payments(po)
        sync_supplier_balance(supplier)
        return payment


class SupplierPaymentVoidSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500)

    @transaction.atomic
    def save(self, payment, user):
        payment = SupplierPaymentModel.objects.select_for_update().get(pk=payment.pk)
        if payment.status == SupplierPaymentModel.Status.VOID:
            raise serializers.ValidationError({"status": "This payment is already void."})
        payment.status = SupplierPaymentModel.Status.VOID
        payment.voided_at = timezone.now()
        payment.voided_by = user
        payment.void_reason = self.validated_data["reason"]
        payment.save(update_fields=("status", "voided_at", "voided_by", "void_reason", "updated_at"))
        if payment.purchase_order_id:
            sync_purchase_order_payments(PurchaseOrderModel.objects.select_for_update().get(pk=payment.purchase_order_id))
        sync_supplier_balance(payment.supplier)
        return payment


class SupplierStatementQuerySerializer(serializers.Serializer):
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)

    def validate(self, attrs):
        if attrs.get("date_from") and attrs.get("date_to") and attrs["date_from"] > attrs["date_to"]:
            raise serializers.ValidationError({"date_from": "date_from cannot be after date_to."})
        return attrs
