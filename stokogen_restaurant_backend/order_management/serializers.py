from django.db import transaction
from django.db.models import Sum
from decimal import Decimal
from rest_framework import serializers

from branches.models import BranchModel, TableModel
from branches.serializers import BranchLiteSerializer, BranchSerializer, TableLiteSerializer
from inventory_purchasing_management.order_stock import sync_order_stock
from menu_management.models import ComboMeal, MenuItem, MenuItemAddon, MenuItemVariant, ModifierOption, Offer
from order_management.models import (
    CustomerModel,
    OrderItemAddonModel,
    OrderItemModel,
    OrderItemModifierModel,
    OrderModel,
    PaymentModel,
    ReservationModel,
)
from staff_management.models import StaffModel
from staff_management.serializers import StaffSerializer
from users_auth.models import BusinessModel, User
from users_auth.serializers import UserSerializer
from order_management.payments import preserve_legacy_payment, sync_payment_totals
from order_management.pricing import apply_order_pricing, validate_offer_is_usable


def get_user_business(user):
    try:
        return user.business_owner
    except BusinessModel.DoesNotExist:
        return None


def get_user_staff(user):
    return getattr(user, "staff_profile", None)


def user_can_access_branch(user, branch):
    if user.role == User.Role.SUPER_ADMIN:
        return True
    if user.role == User.Role.BUSINESS_ADMIN:
        business = get_user_business(user)
        return bool(business and branch.business_id == business.id)
    staff = get_user_staff(user)
    return bool(staff and staff.status == "active" and staff.branch_id == branch.id)


class BranchOwnedValidationMixin:
    def validate_owned_branch(self, branch):
        request = self.context.get("request")
        if not request or not user_can_access_branch(request.user, branch):
            raise serializers.ValidationError("This branch is not available for your account.")
        return branch


class CustomerSerializer(BranchOwnedValidationMixin, serializers.ModelSerializer):
    branch = BranchSerializer(read_only=True)
    branch_id = serializers.PrimaryKeyRelatedField(queryset=BranchModel.objects.all(), source="branch", write_only=True)

    class Meta:
        model = CustomerModel
        fields = (
            "id",
            "branch",
            "branch_id",
            "full_name",
            "email",
            "phone",
            "address",
            "loyalty_points",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "branch", "loyalty_points", "created_at", "updated_at")
        validators = []

    def validate_branch_id(self, value):
        return self.validate_owned_branch(value)

    def validate(self, attrs):
        branch = attrs.get("branch", getattr(self.instance, "branch", None))
        email = attrs.get("email", getattr(self.instance, "email", None))
        phone = attrs.get("phone", getattr(self.instance, "phone", None))

        if email == "":
            attrs["email"] = None
            email = None
        if phone == "":
            attrs["phone"] = None
            phone = None

        if branch and email:
            duplicate = CustomerModel.objects.filter(branch=branch, email__iexact=email)
            if self.instance:
                duplicate = duplicate.exclude(pk=self.instance.pk)
            if duplicate.exists():
                raise serializers.ValidationError({"email": "Customer with this email already exists in this branch."})

        if branch and phone:
            duplicate = CustomerModel.objects.filter(branch=branch, phone=phone)
            if self.instance:
                duplicate = duplicate.exclude(pk=self.instance.pk)
            if duplicate.exists():
                raise serializers.ValidationError({"phone": "Customer with this phone already exists in this branch."})

        return attrs

class CustomerLiteSerializer(serializers.ModelSerializer):
    branch_id = serializers.UUIDField(source="branch.id", read_only=True)
    branch_name = serializers.CharField(source="branch.name", read_only=True)

    class Meta:
        model = CustomerModel
        fields = ("id", "full_name", "email", "phone","loyalty_points", "branch_id", "branch_name")
        read_only_fields = ("id", "full_name", "email", "phone", "loyalty_points", "branch_id", "branch_name")

class ReservationSerializer(BranchOwnedValidationMixin, serializers.ModelSerializer):
    branch = BranchLiteSerializer(read_only=True)
    branch_id = serializers.PrimaryKeyRelatedField(queryset=BranchModel.objects.all(), source="branch", write_only=True)
    customer = CustomerLiteSerializer(read_only=True)
    customer_id = serializers.PrimaryKeyRelatedField(
        queryset=CustomerModel.objects.select_related("branch", "branch__business"),
        source="customer",
        write_only=True,
        required=False,
        allow_null=True,
    )
    tables = TableLiteSerializer(many=True, read_only=True)
    table_ids = serializers.PrimaryKeyRelatedField(
        queryset=TableModel.objects.select_related("branch", "branch__business"),
        source="tables",
        many=True,
        write_only=True,
        required=False,
    )
    total_table_capacity = serializers.SerializerMethodField()

    class Meta:
        model = ReservationModel
        fields = (
            "id",
            "branch",
            "branch_id",
            "customer",
            "customer_id",
            "tables",
            "table_ids",
            "total_table_capacity",
            "guest_name",
            "guest_phone",
            "reservation_date",
            "reservation_time",
            "number_of_guests",
            "status",
            "source",
            "note",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "branch", "customer", "tables", "total_table_capacity", "created_at", "updated_at")
        validators = []

    def to_internal_value(self, data):
        if data.get("source") == "walik_in":
            data = data.copy()
            data["source"] = ReservationModel.Source.WALK_IN
        if "table" in data and "table_ids" not in data:
            data = data.copy()
            table_value = data["table"]
            data["table_ids"] = table_value if isinstance(table_value, list) else [table_value]
        return super().to_internal_value(data)

    def get_total_table_capacity(self, obj):
        if hasattr(obj, "_prefetched_objects_cache") and "tables" in obj._prefetched_objects_cache:
            return sum(table.capacity for table in obj.tables.all())
        return obj.tables.aggregate(total=Sum("capacity"))["total"] or 0

    def validate_branch_id(self, value):
        return self.validate_owned_branch(value)

    def validate(self, attrs):
        branch = attrs.get("branch", getattr(self.instance, "branch", None))
        customer = attrs.get("customer", getattr(self.instance, "customer", None))
        tables = attrs.get("tables")
        if tables is None and self.instance:
            tables = list(self.instance.tables.all())
        tables = list(tables or [])
        number_of_guests = attrs.get("number_of_guests", getattr(self.instance, "number_of_guests", None))
        guest_name = attrs.get("guest_name", getattr(self.instance, "guest_name", None))
        guest_phone = attrs.get("guest_phone", getattr(self.instance, "guest_phone", None))

        if branch and customer and customer.branch_id != branch.id:
            raise serializers.ValidationError({"customer_id": "Customer must belong to the selected branch."})

        if not customer and not (guest_name and guest_phone):
            raise serializers.ValidationError({
                "guest_name": "Provide guest_name and guest_phone when customer_id is not provided."
            })

        if tables:
            invalid_tables = [str(table.id) for table in tables if table.branch_id != branch.id]
            if invalid_tables:
                raise serializers.ValidationError({"table_ids": "All selected tables must belong to the selected branch."})
            total_capacity = sum(table.capacity for table in tables)
            if number_of_guests and total_capacity < number_of_guests:
                raise serializers.ValidationError({
                    "table_ids": "Selected tables do not have enough capacity for the number of guests."
                })

        return attrs

    def create(self, validated_data):
        tables = validated_data.pop("tables", [])
        reservation = ReservationModel.objects.create(**validated_data)
        reservation.tables.set(tables)
        return reservation

    def update(self, instance, validated_data):
        tables = validated_data.pop("tables", None)
        reservation = super().update(instance, validated_data)
        if tables is not None:
            reservation.tables.set(tables)
        return reservation


class PaymentSerializer(serializers.ModelSerializer):
    order_id = serializers.PrimaryKeyRelatedField(queryset=OrderModel.objects.select_related("branch"), source="order")
    order_number = serializers.CharField(source="order.order_number", read_only=True)
    branch_id = serializers.UUIDField(source="order.branch_id", read_only=True)

    class Meta:
        model = PaymentModel
        fields = ("id", "order_id", "order_number", "branch_id", "amount", "payment_method", "status",
                  "transaction_reference", "notes", "received_by", "created_at", "updated_at")
        read_only_fields = ("id", "received_by", "created_at", "updated_at")

    def validate_order_id(self, order):
        if not user_can_access_branch(self.context["request"].user, order.branch):
            raise serializers.ValidationError("This order is not available for your account.")
        if self.instance and order.pk != self.instance.order_id:
            raise serializers.ValidationError("A payment cannot be moved to another order.")
        return order

    @transaction.atomic
    def create(self, validated_data):
        order = OrderModel.objects.select_for_update().get(pk=validated_data["order"].pk)
        self.validate_order_id(order)
        preserve_legacy_payment(order)
        validated_data["order"] = order
        payment = PaymentModel.objects.create(received_by=self.context["request"].user, **validated_data)
        sync_payment_totals(order)
        return payment

    @transaction.atomic
    def update(self, instance, validated_data):
        order = OrderModel.objects.select_for_update().get(pk=instance.order_id)
        self.validate_order_id(order)
        instance = PaymentModel.objects.get(pk=instance.pk)
        payment = super().update(instance, validated_data)
        sync_payment_totals(order)
        return payment


class OrderItemAddonSerializer(serializers.ModelSerializer):
    addon_id = serializers.PrimaryKeyRelatedField(
        queryset=MenuItemAddon.objects.select_related("food_item", "food_item__category", "food_item__category__branch"),
        source="addon",
        write_only=True,
    )

    class Meta:
        model = OrderItemAddonModel
        fields = ("id", "addon", "addon_id", "name", "price", "created_at", "updated_at")
        read_only_fields = ("id", "addon", "name", "price", "created_at", "updated_at")


class OrderItemModifierSerializer(serializers.ModelSerializer):
    modifier_option_id = serializers.PrimaryKeyRelatedField(
        queryset=ModifierOption.objects.select_related("group"),
        source="modifier_option",
        write_only=True,
    )

    class Meta:
        model = OrderItemModifierModel
        fields = ("id", "modifier_option", "modifier_option_id", "group_name", "name", "extra_price", "created_at", "updated_at")
        read_only_fields = ("id", "modifier_option", "group_name", "name", "extra_price", "created_at", "updated_at")


class OrderItemSerializer(serializers.ModelSerializer):
    menu_item_id = serializers.PrimaryKeyRelatedField(
        queryset=MenuItem.objects.select_related("category", "category__branch"),
        source="menu_item",
        write_only=True,
        required=False,
        allow_null=True,
    )
    variant_id = serializers.PrimaryKeyRelatedField(
        queryset=MenuItemVariant.objects.select_related("food_item", "food_item__category", "food_item__category__branch"),
        source="variant",
        write_only=True,
        required=False,
        allow_null=True,
    )
    combo_id = serializers.PrimaryKeyRelatedField(
        queryset=ComboMeal.objects.select_related("branch"),
        source="combo",
        write_only=True,
        required=False,
        allow_null=True,
    )
    addons = OrderItemAddonSerializer(many=True, required=False)
    modifiers = OrderItemModifierSerializer(many=True, required=False)

    class Meta:
        model = OrderItemModel
        fields = (
            "id",
            "menu_item",
            "menu_item_id",
            "variant",
            "variant_id",
            "combo",
            "combo_id",
            "item_name",
            "quantity",
            "unit_price",
            "total_price",
            "kitchen_status",
            "note",
            "addons",
            "modifiers",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "menu_item",
            "variant",
            "combo",
            "item_name",
            "unit_price",
            "total_price",
            "created_at",
            "updated_at",
        )


class OrderOfferSerializer(serializers.ModelSerializer):
    class Meta:
        model = Offer
        fields = ("id", "title", "code", "discount_type", "discount_value", "max_discount")
        read_only_fields = fields


class OrderSerializer(BranchOwnedValidationMixin, serializers.ModelSerializer):
    branch = BranchLiteSerializer(read_only=True)
    branch_id = serializers.PrimaryKeyRelatedField(queryset=BranchModel.objects.all(), source="branch", write_only=True)
    customer = CustomerLiteSerializer(read_only=True)
    customer_id = serializers.PrimaryKeyRelatedField(
        queryset=CustomerModel.objects.select_related("branch", "branch__business"),
        source="customer",
        write_only=True,
        required=False,
        allow_null=True,
    )
    tables = TableLiteSerializer(many=True, read_only=True)
    table_ids = serializers.PrimaryKeyRelatedField(
        queryset=TableModel.objects.select_related("branch"), source="tables",
        many=True, write_only=True, required=False,
    )
    waiter = StaffSerializer(read_only=True)
    waiter_id = serializers.PrimaryKeyRelatedField(
        queryset=StaffModel.objects.select_related("business", "branch"),
        source="waiter",
        write_only=True,
        required=False,
        allow_null=True,
    )
    offer = OrderOfferSerializer(read_only=True)
    offer_id = serializers.PrimaryKeyRelatedField(
        queryset=Offer.objects.select_related("branch"),
        source="offer",
        write_only=True,
        required=False,
        allow_null=True,
    )
    offer_code = serializers.CharField(write_only=True, required=False, allow_blank=True, allow_null=True)
    order_by = UserSerializer(read_only=True)
    items = OrderItemSerializer(many=True)
    payments = PaymentSerializer(many=True, read_only=True)
    payable_amount = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = OrderModel
        fields = (
            "id",
            "order_number",
            "branch",
            "branch_id",
            "customer",
            "customer_id",
            "tables",
            "table_ids",
            "waiter",
            "waiter_id",
            "order_by",
            "offer",
            "offer_id",
            "offer_code",
            "guest_count",
            "order_type",
            "subtotal",
            "discount_amount",
            "tax_amount",
            "service_charge",
            "delivery_charge",
            "paid_amount",
            "payable_amount",
            "payment_status",
            "notes",
            "items",
            "payments",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "order_number",
            "branch",
            "customer",
            "waiter",
            "order_by",
            "offer",
            "subtotal",
            "payment_status",
            "created_at",
            "updated_at",
        )
        validators = []

    def _validate_offer(self, attrs, branch):
        offer_code = attrs.pop("offer_code", None)
        if offer_code:
            offer = Offer.objects.filter(branch=branch, code__iexact=offer_code.strip(), is_deleted=False).first()
            if not offer:
                raise serializers.ValidationError({"offer_code": "Invalid offer code for this branch."})
            if attrs.get("offer") and attrs["offer"].pk != offer.pk:
                raise serializers.ValidationError({"offer_code": "offer_id and offer_code point to different offers."})
            attrs["offer"] = offer
        offer = attrs.get("offer", getattr(self.instance, "offer", None))
        if offer and attrs.get("discount_amount"):
            raise serializers.ValidationError({"discount_amount": "Discount is calculated from the offer; do not send both."})
        if "offer" in attrs and attrs["offer"] and attrs["offer"] != getattr(self.instance, "offer", None):
            validate_offer_is_usable(attrs["offer"], branch)
        elif offer and offer.branch_id != branch.id:
            raise serializers.ValidationError({"offer_id": "Offer must belong to the selected branch."})
        if "offer" in attrs and attrs["offer"] is None and getattr(self.instance, "offer", None) and "discount_amount" not in attrs:
            attrs["discount_amount"] = Decimal("0.00")

    def validate(self, attrs):
        branch = attrs.get("branch", getattr(self.instance, "branch", None))
        self.validate_owned_branch(branch)
        self._validate_offer(attrs, branch)
        if self.instance and "paid_amount" in attrs:
            raise serializers.ValidationError({"paid_amount": "Use the payments API to change payments."})
        for field in ("paid_amount", "discount_amount", "tax_amount", "service_charge", "delivery_charge"):
            if attrs.get(field, 0) < 0:
                raise serializers.ValidationError({field: "Must be non-negative."})
        customer = attrs.get("customer", getattr(self.instance, "customer", None))
        tables = attrs.get("tables")
        if tables is None:
            tables = list(self.instance.tables.all()) if self.instance else []
        if len({table.pk for table in tables}) != len(tables):
            raise serializers.ValidationError({"table_ids": "Select each table only once."})
        waiter = attrs.get("waiter", getattr(self.instance, "waiter", None))
        order_type = attrs.get("order_type", getattr(self.instance, "order_type", OrderModel.OrderType.DINE_IN))
        items = attrs.get("items")

        if not self.instance and not items:
            raise serializers.ValidationError({"items": "At least one order item is required."})
        if branch and customer and customer.branch_id != branch.id:
            raise serializers.ValidationError({"customer_id": "Customer must belong to the selected branch."})
        if any(table.branch_id != branch.id for table in tables):
            raise serializers.ValidationError({"table_ids": "All tables must belong to the selected branch."})
        if order_type == OrderModel.OrderType.DINE_IN and not tables:
            raise serializers.ValidationError({"table_ids": "At least one table is required for dine-in orders."})
        previous_ids = set(self.instance.tables.values_list("pk", flat=True)) if self.instance else set()
        if any(table.pk not in previous_ids and table.status != TableModel.TableStatus.AVAILABLE for table in tables):
            raise serializers.ValidationError({"table_ids": "One or more selected tables are not available."})
        self._validate_staff(waiter, branch, StaffModel.Role.WAITER, "waiter_id")
        if items is not None:
            self._validate_items(items, branch)
        return attrs

    def _lock_tables(self, tables, previous_ids=()):
        locked = TableModel.objects.select_for_update().filter(pk__in=[table.pk for table in tables]).order_by("pk")
        for table in locked:
            if table.pk not in previous_ids and table.status != TableModel.TableStatus.AVAILABLE:
                raise serializers.ValidationError({"table_ids": "One or more selected tables are not available."})

    def _validate_staff(self, staff, branch, role, field):
        if not staff:
            return
        if staff.branch_id != branch.id or staff.role != role or staff.status != "active":
            raise serializers.ValidationError({field: f"Select an active {role} staff member in this branch."})

    def _validate_items(self, items, branch):
        for item in items:
            menu_item = item.get("menu_item")
            variant = item.get("variant")
            combo = item.get("combo")
            if bool(combo) == bool(menu_item):
                raise serializers.ValidationError({"items": "Each item must use either menu_item_id or combo_id."})
            if menu_item and menu_item.category.branch_id != branch.id:
                raise serializers.ValidationError({"menu_item_id": "Menu item must belong to the selected branch."})
            if combo and combo.branch_id != branch.id:
                raise serializers.ValidationError({"combo_id": "Combo must belong to the selected branch."})
            if menu_item and not variant:
                variant = menu_item.variants.filter(is_default=True, is_available=True, is_deleted=False).first()
                if not variant:
                    raise serializers.ValidationError({"variant_id": "Select a variant for this menu item."})
                item["variant"] = variant
            if variant and (not menu_item or variant.food_item_id != menu_item.id):
                raise serializers.ValidationError({"variant_id": "Variant must belong to the selected menu item."})
            for addon_data in item.get("addons", []):
                addon = addon_data["addon"]
                if not menu_item or addon.food_item_id != menu_item.id:
                    raise serializers.ValidationError({"addon_id": "Addon must belong to the selected menu item."})
            item["modifiers"] = self._validate_modifiers(item.get("modifiers", []), menu_item)

    def _validate_modifiers(self, modifier_data, menu_item):
        """Check selections against each modifier group and fill required groups from their defaults."""
        options = [data["modifier_option"] for data in modifier_data]
        if options and not menu_item:
            raise serializers.ValidationError({"modifier_option_id": "Modifiers can only be used with menu items."})
        if len({option.pk for option in options}) != len(options):
            raise serializers.ValidationError({"modifier_option_id": "Select each modifier option only once."})
        if not menu_item:
            return []
        groups = {group.pk: group for group in menu_item.modifier_groups.filter(is_deleted=False).prefetch_related("options")}
        selected = {group_id: [] for group_id in groups}
        for option in options:
            if option.group_id not in groups:
                raise serializers.ValidationError({"modifier_option_id": f"{option.name} is not a modifier of {menu_item.name}."})
            if option.is_deleted or not option.is_available:
                raise serializers.ValidationError({"modifier_option_id": f"{option.name} is not available."})
            selected[option.group_id].append(option)
        for group_id, group in groups.items():
            minimum = max(group.min_select, 1 if group.is_required else 0)
            if not selected[group_id] and minimum:
                selected[group_id] = [
                    option for option in group.options.all() if option.is_default and option.is_available and not option.is_deleted
                ]
            count = len(selected[group_id])
            if count < minimum:
                raise serializers.ValidationError({"modifiers": f"Select at least {minimum} option(s) for {group.name}."})
            if group.max_select and count > group.max_select:
                raise serializers.ValidationError({"modifiers": f"Select at most {group.max_select} option(s) for {group.name}."})
        return [option for group_id in groups for option in selected[group_id]]

    def _price_for_item(self, item_data):
        combo = item_data.get("combo")
        menu_item = item_data.get("menu_item")
        variant = item_data.get("variant")
        if combo:
            return combo.name, combo.combo_price
        if variant:
            return f"{menu_item.name} - {variant.name}", variant.final_price
        return menu_item.name, Decimal("0.00")

    def _sync_items(self, order, items):
        order.items.all().delete()
        subtotal = Decimal("0.00")
        for item_data in items:
            addon_data = item_data.pop("addons", [])
            modifier_options = item_data.pop("modifiers", [])
            quantity = item_data.get("quantity", 1)
            item_name, unit_price = self._price_for_item(item_data)
            addon_total = sum((data["addon"].price for data in addon_data), Decimal("0.00"))
            modifier_total = sum((option.extra_price for option in modifier_options), Decimal("0.00"))
            total_price = (unit_price + addon_total + modifier_total) * quantity
            order_item = OrderItemModel.objects.create(
                order=order,
                item_name=item_name,
                unit_price=unit_price,
                total_price=total_price,
                **item_data,
            )
            for addon_item in addon_data:
                addon = addon_item["addon"]
                OrderItemAddonModel.objects.create(
                    order_item=order_item,
                    addon=addon,
                    name=addon.name,
                    price=addon.price,
                )
            for option in modifier_options:
                OrderItemModifierModel.objects.create(
                    order_item=order_item,
                    modifier_option=option,
                    group_name=option.group.name,
                    name=option.name,
                    extra_price=option.extra_price,
                )
            subtotal += total_price
        order.subtotal = subtotal
        self._set_payment_status(order)
        order.save(update_fields=("subtotal", "payment_status", "updated_at"))

    def _set_payment_status(self, order):
        payable = order.payable_amount
        if order.paid_amount <= 0:
            order.payment_status = OrderModel.PaymentStatus.UNPAID
        elif order.paid_amount < payable:
            order.payment_status = OrderModel.PaymentStatus.PARTIAL
        else:
            order.payment_status = OrderModel.PaymentStatus.PAID

    @transaction.atomic
    def create(self, validated_data):
        tables = validated_data.pop("tables", [])
        items = validated_data.pop("items")
        branch = validated_data["branch"]
        if not validated_data.get("order_number"):
            validated_data["order_number"] = OrderModel.generate_order_number(branch)
        request = self.context.get("request")
        if request and request.user and request.user.is_authenticated:
            validated_data["order_by"] = request.user
        self._lock_tables(tables)
        order = OrderModel.objects.create(**validated_data)
        order.tables.set(tables)
        self._sync_items(order, items)
        apply_order_pricing(order)
        preserve_legacy_payment(order)
        sync_payment_totals(order)
        from kitchen_management.services import sync_kitchen_ticket_for_order

        sync_kitchen_ticket_for_order(order)
        sync_order_stock(order, user=request.user if request else None)
        return order

    @transaction.atomic
    def update(self, instance, validated_data):
        instance = OrderModel.objects.select_for_update().get(pk=instance.pk)
        preserve_legacy_payment(instance)
        if "branch" in validated_data and validated_data["branch"].pk != instance.branch_id and instance.payments.exists():
            raise serializers.ValidationError({"branch_id": "An order with payments cannot change branch."})
        tables = validated_data.pop("tables", None)
        if tables is not None:
            previous_ids = set(instance.tables.values_list("pk", flat=True))
            self._lock_tables(tables, previous_ids)
        items = validated_data.pop("items", None)
        for field, value in validated_data.items():
            setattr(instance, field, value)
        self._set_payment_status(instance)
        instance.save()
        if tables is not None:
            instance.tables.set(tables)
        if items is not None:
            self._sync_items(instance, items)
        apply_order_pricing(instance)
        sync_payment_totals(instance)
        from kitchen_management.services import sync_kitchen_ticket_for_order

        sync_kitchen_ticket_for_order(instance)
        request = self.context.get("request")
        sync_order_stock(instance, user=request.user if request else None)
        return instance
