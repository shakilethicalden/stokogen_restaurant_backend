from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from decimal import Decimal
from rest_framework import serializers

from branches.models import BranchModel, TableModel
from branches.serializers import BranchLiteSerializer, BranchSerializer, TableLiteSerializer
from core.access import can_use_branch
from inventory_purchasing_management.order_stock import sync_order_stock
from menu_management.models import ComboMeal, MenuItem, MenuItemAddon, MenuItemVariant, ModifierOption, Offer
from order_management.models import (
    CustomerModel,
    LoyaltySettingsModel,
    LoyaltyTransactionModel,
    OrderItemAddonModel,
    OrderItemModel,
    OrderItemModifierModel,
    OrderModel,
    PaymentModel,
    ReservationModel,
)
from staff_management.models import StaffModel
from staff_management.serializers import StaffSerializer
from users_auth.models import BusinessModel
from users_auth.serializers import UserSerializer
from order_management.loyalty import enabled_settings, points_value, redeem_for_payment, return_redeemed
from order_management.payments import preserve_legacy_payment, sync_payment_totals
from order_management.pricing import apply_order_pricing, validate_offer_is_usable
from core.utils.timezones import branch_tz
from menu_management.rules import addon_problem, branch_now, combo_problem, menu_item_problem, variant_problem
from order_management.reservations import (
    PAST_GRACE,
    conflict_details,
    describe,
    held_reservations,
    hold_delta,
    local_iso,
    make_window,
    overlapping_reservations,
)


def get_user_business(user):
    try:
        return user.business_owner
    except BusinessModel.DoesNotExist:
        return None


def get_user_staff(user):
    return getattr(user, "staff_profile", None)


def user_can_access_branch(user, branch):
    return can_use_branch(user, branch)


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
    starts_at = serializers.SerializerMethodField()
    ends_at = serializers.SerializerMethodField()
    order_id = serializers.SerializerMethodField()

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
            "duration_minutes",
            "starts_at",
            "ends_at",
            "number_of_guests",
            "status",
            "source",
            "note",
            "order_id",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id", "branch", "customer", "tables", "total_table_capacity", "starts_at", "ends_at", "order_id",
            "created_at", "updated_at",
        )

    def get_starts_at(self, obj):
        return local_iso(obj, obj.starts_at)

    def get_ends_at(self, obj):
        return local_iso(obj, obj.ends_at)

    def get_order_id(self, obj):
        order = getattr(obj, "order", None)
        return str(order.pk) if order else None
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

        self._validate_time(attrs, branch)
        return attrs

    def _value(self, attrs, field):
        return attrs.get(field, getattr(self.instance, field, None))

    def _validate_time(self, attrs, branch):
        status_value = self._value(attrs, "status") or ReservationModel.Status.PENDING
        duration = self._value(attrs, "duration_minutes") or ReservationModel._meta.get_field("duration_minutes").default
        start, end = make_window(branch, self._value(attrs, "reservation_date"), self._value(attrs, "reservation_time"), duration)
        now = timezone.now()
        time_changed = not self.instance or any(
            field in attrs for field in ("reservation_date", "reservation_time", "duration_minutes")
        )
        reactivated = self.instance and self.instance.status not in ReservationModel.ACTIVE_STATUSES
        if status_value in ReservationModel.ACTIVE_STATUSES and (time_changed or reactivated):
            if start < now - PAST_GRACE:
                raise serializers.ValidationError({"reservation_time": "Reservation time cannot be in the past."})
            self._validate_opening_hours(branch, start, end)
        if status_value == ReservationModel.Status.NO_SHOW and start > now:
            raise serializers.ValidationError({"status": "A reservation can be marked NO_SHOW only after its start time."})

    def _validate_opening_hours(self, branch, start, end):
        opening, closing = branch.opening_time, branch.closing_time
        if not opening or not closing:
            return
        tz = branch_tz(branch)
        local_start, local_end = timezone.localtime(start, tz), timezone.localtime(end, tz)
        start_time, end_time = local_start.time(), local_end.time()
        if opening < closing:
            within = opening <= start_time and end_time <= closing and local_end.date() == local_start.date()
        else:  # Open past midnight, e.g. 18:00 to 02:00.
            within = start_time >= opening or start_time < closing
        if not within:
            raise serializers.ValidationError(
                {"reservation_time": f"Reservation must be within branch hours {opening:%H:%M}-{closing:%H:%M}."}
            )

    def _check_table_conflicts(self, reservation):
        """Run with the tables locked so two requests cannot book the same slot."""
        if reservation.status not in ReservationModel.ACTIVE_STATUSES:
            return
        tables = list(TableModel.objects.select_for_update().filter(reservations=reservation).order_by("pk"))
        if not tables:
            return
        table_by_id = {table.pk: table for table in tables}
        for other in overlapping_reservations(list(table_by_id), reservation.starts_at, reservation.ends_at, reservation.pk):
            table = next(table_by_id[t.pk] for t in other.tables.all() if t.pk in table_by_id)
            raise serializers.ValidationError({"table_ids": describe(other, table)})
        if reservation.starts_at - hold_delta() <= timezone.now():
            occupied = [table for table in tables if table.status == TableModel.TableStatus.OCCUPIED]
            if occupied:
                raise serializers.ValidationError({"table_ids": f"Table {occupied[0].table_number} is occupied right now."})

    @transaction.atomic
    def create(self, validated_data):
        tables = validated_data.pop("tables", [])
        reservation = ReservationModel.objects.create(**validated_data)
        reservation.tables.set(tables)
        self._check_table_conflicts(reservation)
        return reservation

    @transaction.atomic
    def update(self, instance, validated_data):
        tables = validated_data.pop("tables", None)
        booking_changed = tables is not None or any(
            field in validated_data for field in ("reservation_date", "reservation_time", "duration_minutes", "status")
        )
        reservation = super().update(instance, validated_data)
        if tables is not None:
            reservation.tables.set(tables)
        if booking_changed:
            self._check_table_conflicts(reservation)
        return reservation


class ReservationAvailabilitySerializer(BranchOwnedValidationMixin, serializers.Serializer):
    branch_id = serializers.PrimaryKeyRelatedField(queryset=BranchModel.objects.all(), source="branch")
    date = serializers.DateField()
    time = serializers.TimeField()
    duration_minutes = serializers.IntegerField(min_value=15, max_value=720, default=90)
    guests = serializers.IntegerField(min_value=1, required=False)

    def validate_branch_id(self, value):
        return self.validate_owned_branch(value)

    def availability(self):
        data = self.validated_data
        start, end = make_window(data["branch"], data["date"], data["time"], data["duration_minutes"])
        tables = list(TableModel.objects.filter(branch=data["branch"]).order_by("table_number"))
        conflicts = {table.pk: [] for table in tables}
        for reservation in overlapping_reservations(list(conflicts), start, end):
            for table in reservation.tables.all():
                if table.pk in conflicts:
                    conflicts[table.pk].append(conflict_details(reservation))
        # A table in use now only matters for bookings that start soon.
        starts_soon = start - hold_delta() <= timezone.now()
        rows = []
        for table in tables:
            occupied = starts_soon and table.status == TableModel.TableStatus.OCCUPIED
            rows.append({
                "id": str(table.pk),
                "table_number": table.table_number,
                "capacity": table.capacity,
                "table_location": table.table_location,
                "available": not conflicts[table.pk] and not occupied,
                "occupied": occupied,
                "conflicts": conflicts[table.pk],
            })
        available_capacity = sum(row["capacity"] for row in rows if row["available"])
        guests = data.get("guests")
        return {
            "branch_id": str(data["branch"].pk),
            "time_zone": str(branch_tz(data["branch"])),
            "starts_at": start.isoformat(),
            "ends_at": end.isoformat(),
            "guests": guests,
            "available_capacity": available_capacity,
            "enough_capacity": None if guests is None else available_capacity >= guests,
            "tables": rows,
        }


class PaymentSerializer(serializers.ModelSerializer):
    order_id = serializers.PrimaryKeyRelatedField(queryset=OrderModel.objects.select_related("branch"), source="order")
    order_number = serializers.CharField(source="order.order_number", read_only=True)
    branch_id = serializers.UUIDField(source="order.branch_id", read_only=True)
    # Not needed for LOYALTY_POINTS payments, where the amount comes from the points.
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"), required=False)
    loyalty_points = serializers.IntegerField(min_value=1, required=False)

    class Meta:
        model = PaymentModel
        fields = ("id", "order_id", "order_number", "branch_id", "amount", "payment_method", "loyalty_points", "status",
                  "transaction_reference", "notes", "received_by", "created_at", "updated_at")
        read_only_fields = ("id", "received_by", "created_at", "updated_at")

    def validate(self, attrs):
        loyalty = PaymentModel.Method.LOYALTY_POINTS
        method = attrs.get("payment_method", getattr(self.instance, "payment_method", None))
        if self.instance:
            if loyalty in (self.instance.payment_method, method):
                if method != self.instance.payment_method:
                    raise serializers.ValidationError({"payment_method": "A payment cannot change to or from LOYALTY_POINTS."})
                if "amount" in attrs or "loyalty_points" in attrs:
                    raise serializers.ValidationError({"loyalty_points": "A points payment can only change its status or notes."})
            elif "loyalty_points" in attrs:
                raise serializers.ValidationError({"loyalty_points": "Only LOYALTY_POINTS payments use points."})
            return attrs
        if method != loyalty:
            if "loyalty_points" in attrs:
                raise serializers.ValidationError({"loyalty_points": "Only LOYALTY_POINTS payments use points."})
            if "amount" not in attrs:
                raise serializers.ValidationError({"amount": "This field is required."})
            return attrs
        return self._validate_points_payment(attrs)

    def _validate_points_payment(self, attrs):
        order = attrs["order"]
        settings = enabled_settings(order.branch.business)
        if not settings:
            raise serializers.ValidationError({"payment_method": "Loyalty points are not enabled for this business."})
        if not order.customer_id:
            raise serializers.ValidationError({"order_id": "Add a customer to the order before paying with points."})
        points = attrs.get("loyalty_points")
        if not points:
            raise serializers.ValidationError({"loyalty_points": "Enter how many points to redeem."})
        if points < settings.min_redeem_points:
            raise serializers.ValidationError({"loyalty_points": f"Redeem at least {settings.min_redeem_points} points."})
        attrs["amount"] = points_value(settings, points)
        attrs["status"] = PaymentModel.Status.COMPLETED
        already = order.payments.filter(
            payment_method=PaymentModel.Method.LOYALTY_POINTS, status=PaymentModel.Status.COMPLETED,
        ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        limit = (order.payable_amount * settings.max_redeem_percent / Decimal("100")).quantize(Decimal("0.01"))
        if already + attrs["amount"] > limit:
            raise serializers.ValidationError(
                {"loyalty_points": f"Points can pay at most {settings.max_redeem_percent}% ({limit}) of this order."}
            )
        return attrs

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
        if payment.payment_method == PaymentModel.Method.LOYALTY_POINTS:
            redeem_for_payment(payment, self.context["request"].user)
        sync_payment_totals(order)
        return payment

    @transaction.atomic
    def update(self, instance, validated_data):
        order = OrderModel.objects.select_for_update().get(pk=instance.order_id)
        self.validate_order_id(order)
        instance = PaymentModel.objects.get(pk=instance.pk)
        was_completed = instance.status == PaymentModel.Status.COMPLETED
        payment = super().update(instance, validated_data)
        if payment.payment_method == PaymentModel.Method.LOYALTY_POINTS:
            is_completed = payment.status == PaymentModel.Status.COMPLETED
            if was_completed and not is_completed:
                return_redeemed(payment, self.context["request"].user)
            elif is_completed and not was_completed:
                redeem_for_payment(payment, self.context["request"].user)
        sync_payment_totals(order)
        return payment


class LoyaltySettingsSerializer(serializers.ModelSerializer):
    business_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = LoyaltySettingsModel
        fields = ("business_id", "is_enabled", "earn_points", "earn_per_amount", "point_value", "min_redeem_points",
                  "max_redeem_percent", "updated_at")
        read_only_fields = ("business_id", "updated_at")


class LoyaltyTransactionSerializer(serializers.ModelSerializer):
    order_id = serializers.UUIDField(read_only=True, allow_null=True)
    payment_id = serializers.UUIDField(read_only=True, allow_null=True)
    created_by_email = serializers.EmailField(source="created_by.email", read_only=True, default=None)

    class Meta:
        model = LoyaltyTransactionModel
        fields = ("id", "transaction_type", "points", "balance_after", "order_id", "order_number", "payment_id", "note",
                  "created_by_email", "created_at")
        read_only_fields = fields


class LoyaltyAdjustmentSerializer(serializers.Serializer):
    points = serializers.IntegerField()
    note = serializers.CharField(max_length=500)

    def validate_points(self, value):
        if value == 0:
            raise serializers.ValidationError("Points cannot be zero.")
        return value


class SplitPaymentSerializer(serializers.Serializer):
    """Loyalty points plus money for one order in one request. Both payments are saved, or neither."""
    order_id = serializers.UUIDField()
    loyalty_points = serializers.IntegerField(min_value=1)
    payment_method = serializers.ChoiceField(
        choices=[choice for choice in PaymentModel.Method.choices if choice[0] != PaymentModel.Method.LOYALTY_POINTS]
    )
    # Omitted: whatever is left to pay after the points.
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"), required=False)
    transaction_reference = serializers.CharField(required=False, allow_blank=True, default="")
    notes = serializers.CharField(required=False, allow_blank=True, default="")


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


class OrderReservationSerializer(serializers.ModelSerializer):
    starts_at = serializers.SerializerMethodField()

    class Meta:
        model = ReservationModel
        fields = ("id", "status", "guest_name", "guest_phone", "starts_at", "number_of_guests")
        read_only_fields = fields

    def get_starts_at(self, obj):
        return local_iso(obj, obj.starts_at)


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
    reservation = OrderReservationSerializer(read_only=True)
    reservation_id = serializers.PrimaryKeyRelatedField(
        queryset=ReservationModel.objects.select_related("branch", "customer").prefetch_related("tables"),
        source="reservation",
        write_only=True,
        required=False,
        allow_null=True,
    )
    order_by = UserSerializer(read_only=True)
    items = OrderItemSerializer(many=True)
    payments = PaymentSerializer(many=True, read_only=True)
    payable_amount = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    share_token = serializers.CharField(read_only=True)
    share_url = serializers.SerializerMethodField()

    class Meta:
        model = OrderModel
        fields = (
            "id",
            "order_number",
            "share_token",
            "share_url",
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
            "reservation",
            "reservation_id",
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

    def get_share_url(self, obj) -> str | None:
        from order_management.receipts import share_url

        return share_url(obj)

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

    def _validate_reservation(self, attrs, branch):
        """Seating a reservation: link it and default tables, customer and guest count from it."""
        if "reservation" not in attrs:
            return
        reservation = attrs["reservation"]
        if self.instance:
            if reservation != self.instance.reservation:
                raise serializers.ValidationError({"reservation_id": "A reservation can only be linked when the order is created."})
            return
        if not reservation:
            return
        if reservation.branch_id != branch.id:
            raise serializers.ValidationError({"reservation_id": "Reservation must belong to the selected branch."})
        if reservation.status not in ReservationModel.ACTIVE_STATUSES:
            raise serializers.ValidationError({"reservation_id": f"This reservation is {reservation.status} and cannot be seated."})
        if OrderModel.objects.filter(reservation=reservation).exists():
            raise serializers.ValidationError({"reservation_id": "This reservation already has an order."})
        attrs.setdefault("tables", list(reservation.tables.all()))
        attrs.setdefault("customer", reservation.customer)
        attrs.setdefault("guest_count", reservation.number_of_guests)

    def _validate_reservation_holds(self, attrs, tables, previous_ids):
        new_ids = {table.pk for table in tables} - set(previous_ids)
        if not new_ids:
            return
        own = attrs.get("reservation") or getattr(self.instance, "reservation", None)
        for reservation in held_reservations(tables__id__in=new_ids):
            if own and reservation.pk == own.pk:
                continue
            table = next(table for table in tables if table.pk in {t.pk for t in reservation.tables.all()})
            raise serializers.ValidationError({
                "table_ids": f"{describe(reservation, table)} Seat that guest with reservation_id or choose another table."
            })

    def validate(self, attrs):
        branch = attrs.get("branch", getattr(self.instance, "branch", None))
        self.validate_owned_branch(branch)
        self._validate_reservation(attrs, branch)
        self._validate_offer(attrs, branch)
        if self.instance and "paid_amount" in attrs:
            raise serializers.ValidationError({"paid_amount": "Use the payments API to change payments."})
        for field in ("paid_amount", "discount_amount", "tax_amount", "service_charge", "delivery_charge"):
            if attrs.get(field, 0) < 0:
                raise serializers.ValidationError({field: "Must be non-negative."})
        customer = attrs.get("customer", getattr(self.instance, "customer", None))
        if self.instance and customer != self.instance.customer and self.instance.payments.filter(
            payment_method=PaymentModel.Method.LOYALTY_POINTS, status=PaymentModel.Status.COMPLETED,
        ).exists():
            raise serializers.ValidationError({"customer_id": "This order was paid with the customer's points; refund that payment first."})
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
        self._validate_reservation_holds(attrs, tables, previous_ids)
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

    def _already_ordered(self):
        """Menu choices already on this order. Editing an order keeps them even if the menu changed since."""
        if not self.instance:
            return {"lines": set(), "addons": set(), "options": set()}
        return {
            "lines": set(self.instance.items.values_list("menu_item_id", "variant_id", "combo_id")),
            "addons": set(OrderItemAddonModel.objects.filter(order_item__order=self.instance).values_list("addon_id", flat=True)),
            "options": set(
                OrderItemModifierModel.objects.filter(order_item__order=self.instance).values_list("modifier_option_id", flat=True)
            ),
        }

    def _validate_items(self, items, branch):
        already = self._already_ordered()
        local_now = branch_now(branch)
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
            line = (getattr(menu_item, "pk", None), getattr(variant, "pk", None), getattr(combo, "pk", None))
            if line not in already["lines"]:
                problem = combo_problem(combo, local_now) if combo else (
                    menu_item_problem(menu_item, local_now) or variant_problem(variant)
                )
                if problem:
                    raise serializers.ValidationError({"items": problem})
            for addon_data in item.get("addons", []):
                addon = addon_data["addon"]
                if not menu_item or addon.food_item_id != menu_item.id:
                    raise serializers.ValidationError({"addon_id": "Addon must belong to the selected menu item."})
                problem = None if addon.pk in already["addons"] else addon_problem(addon)
                if problem:
                    raise serializers.ValidationError({"addon_id": problem})
            item["modifiers"] = self._validate_modifiers(item.get("modifiers", []), menu_item, already["options"])

    def _validate_modifiers(self, modifier_data, menu_item, already_ordered=frozenset()):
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
        kept = []
        for option in options:
            if option.pk in already_ordered and option.group_id not in groups:
                kept.append(option)  # Its group was removed after the order was placed.
                continue
            if option.group_id not in groups:
                raise serializers.ValidationError({"modifier_option_id": f"{option.name} is not a modifier of {menu_item.name}."})
            if option.pk not in already_ordered and (option.is_deleted or not option.is_available):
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
        return [option for group_id in groups for option in selected[group_id]] + kept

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
        if order.reservation_id:
            order.reservation.status = ReservationModel.Status.COMPLETED
            order.reservation.save(update_fields=("status", "updated_at"))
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


class ReceiptEmailSerializer(serializers.Serializer):
    """Defaults to the order customer's email."""
    email = serializers.EmailField(required=False)

    def validate(self, attrs):
        if not attrs.get("email"):
            customer = self.context["order"].customer
            if not customer or not customer.email:
                raise serializers.ValidationError({"email": "This order's customer has no email. Enter an email address."})
            attrs["email"] = customer.email
        return attrs
