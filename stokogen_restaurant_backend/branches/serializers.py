from rest_framework import serializers

from branches.models import BranchModel, TableModel, WarehouseModel
from core.access import business_of, can_use_branch
from core.utils.timezones import branch_tz, validate_time_zone
from staff_management.models import StaffModel
from staff_management.serializers import StaffSerializer
from users_auth.serializers import BusinessLiteSerializer



class BranchSerializer(serializers.ModelSerializer):
    business = BusinessLiteSerializer(read_only=True)
    business_id = serializers.UUIDField(source="business.id", read_only=True)
    branch_manager = StaffSerializer(read_only=True)
    branch_manager_id = serializers.PrimaryKeyRelatedField(
        queryset=StaffModel.objects.all(),
        source="branch_manager",
        write_only=True,
        required=False,
        allow_null=True,
    )
    effective_time_zone = serializers.SerializerMethodField()

    class Meta:
        model = BranchModel
        fields = (
            "id",
            "name",
            "business",
            "business_id",
            "address",
            "phone_number",
            "branch_manager",
            "branch_manager_id",
            "opening_time",
            "closing_time",
            "vat_tax_percentage",
            "time_zone",
            "effective_time_zone",
            "map_url",
            "status",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id", "business", "business_id", "branch_manager", "effective_time_zone", "created_at", "updated_at",
        )

    def get_effective_time_zone(self, obj):
        return str(branch_tz(obj))

    def validate_time_zone(self, value):
        return validate_time_zone(value) if value else ""

    def to_internal_value(self, data):
        if "branch_manager" in data and "branch_manager_id" not in data:
            data = data.copy()
            data["branch_manager_id"] = data["branch_manager"]
        return super().to_internal_value(data)

    def validate_branch_manager_id(self, value):
        if value:
            business = business_of(self.context["request"].user)
            if not business or value.business_id != business.pk:
                raise serializers.ValidationError("Branch manager must belong to your business.")
            if value.role != StaffModel.Role.MANAGER or value.status != "active":
                raise serializers.ValidationError("Select an active staff member with the MANAGER role.")
        return value

class BranchLiteSerializer(serializers.ModelSerializer):
    business_id = serializers.UUIDField(source="business.id", read_only=True)
    business_name = serializers.CharField(source="business.name", read_only=True)
    class Meta:
        model = BranchModel
        fields = ("id", "name", "address", "phone_number", "status", "business_id", "business_name")
        read_only_fields = ("id", "name", "address", "phone_number", "status", "business_id", "business_name")

class TableStatusMixin:
    """Shows RESERVED while a reservation holds the table; the stored status is only AVAILABLE or OCCUPIED."""

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if instance.status == TableModel.TableStatus.OCCUPIED:
            return data
        from order_management.reservations import held_table_ids

        # Cached per branch for the whole response.
        held = self.context.setdefault("_held_table_ids", {})
        if instance.branch_id not in held:
            held[instance.branch_id] = held_table_ids(instance.branch_id)
        reserved = instance.pk in held[instance.branch_id]
        data["status"] = TableModel.TableStatus.RESERVED if reserved else TableModel.TableStatus.AVAILABLE
        return data


class TableSerializer(TableStatusMixin, serializers.ModelSerializer):
    branch = BranchSerializer(read_only=True)
    branch_id = serializers.PrimaryKeyRelatedField(
        queryset=BranchModel.objects.all(),
        source="branch",
        write_only=True,
    )
    business_id = serializers.UUIDField(source="branch.business_id", read_only=True)

    class Meta:
        model = TableModel
        fields = (
            "id",
            "branch",
            "branch_id",
            "business_id",
            "table_number",
            "capacity",
            "status",
            "table_location",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "branch", "business_id", "created_at", "updated_at")

    def validate_branch_id(self, value):
        request = self.context.get("request")
        if request and not can_use_branch(request.user, value):
            raise serializers.ValidationError("Select a branch that you manage.")
        return value

    def validate_status(self, value):
        if value == TableModel.TableStatus.RESERVED:
            raise serializers.ValidationError("RESERVED is set automatically by reservations; use AVAILABLE or OCCUPIED.")
        if self.instance and value == TableModel.TableStatus.AVAILABLE and self.instance.status != value:
            from kitchen_management.services import unserved_ticket, unserved_ticket_message

            ticket = unserved_ticket(order__tables=self.instance)
            if ticket:
                raise serializers.ValidationError(unserved_ticket_message(ticket))
        return value

    def validate(self, attrs):
        branch = attrs.get("branch", getattr(self.instance, "branch", None))
        table_number = attrs.get("table_number", getattr(self.instance, "table_number", None))
        if branch and table_number:
            duplicate = TableModel.objects.filter(branch=branch, table_number__iexact=table_number)
            if self.instance:
                duplicate = duplicate.exclude(pk=self.instance.pk)
            if duplicate.exists():
                raise serializers.ValidationError(
                    {"table_number": "This table number already exists in this branch."}
                )
        return attrs

class TableLiteSerializer(TableStatusMixin, serializers.ModelSerializer):
    branch_id = serializers.UUIDField(source="branch.id", read_only=True)
    branch_name = serializers.CharField(source="branch.name", read_only=True)

    class Meta:
        model = TableModel
        fields = ("id", "table_number", "capacity", "status", "branch_id", "branch_name")
        read_only_fields = ("id", "table_number", "capacity", "status", "branch_id", "branch_name")

class WarehouseSerializer(serializers.ModelSerializer):
    name = serializers.CharField(max_length=255)
    branch = BranchSerializer(read_only=True)
    branch_id = serializers.PrimaryKeyRelatedField(source="branch", queryset=BranchModel.objects.all(), write_only=True)
    business_id = serializers.UUIDField(source="branch.business_id", read_only=True)
    warehouse_incharge = StaffSerializer(read_only=True)
    warehouse_incharge_id = serializers.PrimaryKeyRelatedField(
        source="warehouse_incharge", queryset=StaffModel.objects.all(),
        write_only=True, required=False, allow_null=True,
    )

    class Meta:
        model = WarehouseModel
        fields = (
            "id", "name", "branch", "branch_id", "business_id", "address", "phone_number",
            "warehouse_incharge", "warehouse_incharge_id", "map_url", "is_default_sale_warehouse",
            "status", "created_at", "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")
        # Validate the conditional default constraint using the effective branch on PATCH too.
        validators = []
    
    def to_internal_value(self, data):
        if "warehouse_incharge" in data and "warehouse_incharge_id" not in data:
            data = data.copy()
            data["warehouse_incharge_id"] = data["warehouse_incharge"]
        return super().to_internal_value(data)

    def validate(self, attrs):
        branch = attrs.get("branch", getattr(self.instance, "branch", None))
        user = self.context["request"].user
        if not branch or not can_use_branch(user, branch):
            raise serializers.ValidationError({"branch_id": "Select a branch that you manage."})
        business = branch.business
        incharge = attrs.get("warehouse_incharge", getattr(self.instance, "warehouse_incharge", None))
        if incharge and (
            incharge.business_id != business.pk or incharge.branch_id != branch.pk
            or incharge.role != StaffModel.Role.WAREHOUSE_INCHARGE or incharge.status != "active"
        ):
            raise serializers.ValidationError({
                "warehouse_incharge_id": "Select an active WAREHOUSE_INCHARGE staff member in this branch."
            })
        is_default = attrs.get("is_default_sale_warehouse", getattr(self.instance, "is_default_sale_warehouse", False))
        if is_default:
            defaults = WarehouseModel.objects.filter(branch=branch, is_default_sale_warehouse=True)
            if self.instance:
                defaults = defaults.exclude(pk=self.instance.pk)
            if defaults.exists():
                raise serializers.ValidationError({"is_default_sale_warehouse": "This branch already has a default sale warehouse."})
        return attrs
