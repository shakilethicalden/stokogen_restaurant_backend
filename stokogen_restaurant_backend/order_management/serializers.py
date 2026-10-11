from django.db.models import Sum
from rest_framework import serializers

from branches.models import BranchModel, TableModel
from branches.serializers import BranchLiteSerializer, BranchSerializer, TableLiteSerializer
from order_management.models import CustomerModel, ReservationModel
from users_auth.models import BusinessModel, User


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
