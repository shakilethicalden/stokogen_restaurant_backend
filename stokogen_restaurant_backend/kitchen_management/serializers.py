from django.db import transaction
from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F
from django.utils import timezone
from rest_framework import serializers

from branches.models import BranchModel
from branches.serializers import BranchLiteSerializer
from kitchen_management.models import (
    KitchenItemStatusLogModel,
    KitchenTicketAssignmentModel,
    KitchenTicketItemAssignmentModel,
    KitchenTicketItemModel,
    KitchenTicketModel,
)
from kitchen_management.services import refresh_ticket_status, update_ticket_item_status, update_ticket_status
from order_management.models import OrderItemAddonModel, OrderItemModifierModel
from order_management.serializers import get_user_business, get_user_staff, user_can_access_branch
from staff_management.models import StaffModel
from staff_management.serializers import StaffSerializer
from users_auth.models import User


def validate_active_kitchen_staff(staff, branch, field="staff_id"):
    allowed_roles = (StaffModel.Role.KITCHEN, StaffModel.Role.MANAGER)
    if staff.branch_id != branch.id or staff.status != "active" or staff.role not in allowed_roles:
        raise serializers.ValidationError({field: "Select an active kitchen or manager staff member in this branch."})
    return staff


class KitchenTicketAssignmentSerializer(serializers.ModelSerializer):
    staff = StaffSerializer(read_only=True)
    assigned_by_id = serializers.UUIDField(source="assigned_by.id", read_only=True)

    class Meta:
        model = KitchenTicketAssignmentModel
        fields = ("id", "staff", "assigned_by_id", "assigned_at", "unassigned_at", "is_active", "note", "created_at", "updated_at")
        read_only_fields = fields


class KitchenTicketItemAssignmentSerializer(serializers.ModelSerializer):
    staff = StaffSerializer(read_only=True)
    assigned_by_id = serializers.UUIDField(source="assigned_by.id", read_only=True)

    class Meta:
        model = KitchenTicketItemAssignmentModel
        fields = ("id", "staff", "assigned_by_id", "assigned_at", "started_at", "completed_at", "is_active", "note", "created_at", "updated_at")
        read_only_fields = fields


class KitchenItemStatusLogSerializer(serializers.ModelSerializer):
    changed_by_id = serializers.UUIDField(source="changed_by.id", read_only=True)
    changed_by_email = serializers.EmailField(source="changed_by.email", read_only=True)

    class Meta:
        model = KitchenItemStatusLogModel
        fields = ("id", "previous_status", "new_status", "changed_by_id", "changed_by_email", "note", "created_at")
        read_only_fields = fields


class KitchenItemAddonSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderItemAddonModel
        fields = ("id", "name")
        read_only_fields = fields


class KitchenItemModifierSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderItemModifierModel
        fields = ("id", "group_name", "name")
        read_only_fields = fields


class KitchenTicketItemSerializer(serializers.ModelSerializer):
    order_item_id = serializers.UUIDField(source="order_item.id", read_only=True)
    addons = KitchenItemAddonSerializer(source="order_item.addons", many=True, read_only=True)
    modifiers = KitchenItemModifierSerializer(source="order_item.modifiers", many=True, read_only=True)
    assignments = KitchenTicketItemAssignmentSerializer(many=True, read_only=True)
    status_logs = KitchenItemStatusLogSerializer(many=True, read_only=True)

    class Meta:
        model = KitchenTicketItemModel
        fields = (
            "id", "order_item_id", "item_name", "quantity", "status", "addons", "modifiers",
            "started_at", "ready_at", "served_at", "note", "assignments", "status_logs", "created_at", "updated_at",
        )
        read_only_fields = (
            "id", "order_item_id", "item_name", "quantity", "addons", "modifiers", "started_at", "ready_at",
            "served_at", "assignments", "status_logs", "created_at", "updated_at",
        )

    def update(self, instance, validated_data):
        note = validated_data.get("note", instance.note)
        instance.note = note
        instance.save(update_fields=("note", "updated_at"))
        return instance


class KitchenTicketSerializer(serializers.ModelSerializer):
    branch = BranchLiteSerializer(read_only=True)
    order_id = serializers.UUIDField(source="order.id", read_only=True)
    order_number = serializers.CharField(source="order.order_number", read_only=True)
    # Kitchen staff cannot read orders, so the ticket carries what the kitchen needs from it.
    order_type = serializers.CharField(source="order.order_type", read_only=True)
    tables = serializers.SerializerMethodField()
    guest_count = serializers.IntegerField(source="order.guest_count", read_only=True, allow_null=True)
    waiter = serializers.SerializerMethodField()
    items = KitchenTicketItemSerializer(many=True, read_only=True)
    assignments = KitchenTicketAssignmentSerializer(many=True, read_only=True)

    class Meta:
        model = KitchenTicketModel
        fields = (
            "id", "order_id", "order_number", "order_type", "tables", "guest_count", "waiter", "business", "branch",
            "ticket_number", "status", "priority", "received_at", "accepted_at", "ready_at", "served_at", "notes", "items",
            "assignments", "created_at", "updated_at",
        )
        read_only_fields = ("id", "order_id", "order_number", "order_type", "tables", "guest_count", "waiter", "business", "branch",
                            "ticket_number", "status", "received_at", "accepted_at", "ready_at", "served_at", "items", "assignments",
                            "created_at", "updated_at")

    def get_tables(self, obj) -> list[dict]:
        return [{"id": str(table.pk), "table_number": table.table_number}
                for table in sorted(obj.order.tables.all(), key=lambda table: table.table_number)]

    def get_waiter(self, obj) -> dict | None:
        waiter = obj.order.waiter
        return {"id": str(waiter.pk), "full_name": waiter.full_name} if waiter else None


class KitchenActionSerializer(serializers.Serializer):
    note = serializers.CharField(required=False, allow_blank=True, allow_null=True)


class KitchenAssignStaffSerializer(serializers.Serializer):
    staff_id = serializers.PrimaryKeyRelatedField(queryset=StaffModel.objects.select_related("business", "branch"), source="staff")
    note = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    def validate_staff_id(self, staff):
        branch = self.context["branch"]
        return validate_active_kitchen_staff(staff, branch)


class KitchenDashboardSerializer(serializers.Serializer):
    branch_id = serializers.PrimaryKeyRelatedField(queryset=BranchModel.objects.select_related("business"), source="branch", required=False)

    def validate_branch_id(self, branch):
        request = self.context["request"]
        if not user_can_access_branch(request.user, branch):
            raise serializers.ValidationError("This branch is not available for your account.")
        return branch


def ticket_dashboard_payload(queryset):
    now = timezone.now()
    base = queryset.prefetch_related("items")
    delayed = base.filter(status__in=(KitchenTicketModel.Status.NEW, KitchenTicketModel.Status.ACCEPTED, KitchenTicketModel.Status.IN_PROGRESS), received_at__lt=now - timezone.timedelta(minutes=30)).count()
    avg_qs = base.exclude(ready_at__isnull=True).annotate(duration=ExpressionWrapper(F("ready_at") - F("received_at"), output_field=DurationField()))
    avg_duration = avg_qs.aggregate(avg=Avg("duration"))["avg"]
    return {
        "new_tickets": base.filter(status=KitchenTicketModel.Status.NEW).count(),
        "accepted_tickets": base.filter(status=KitchenTicketModel.Status.ACCEPTED).count(),
        "in_progress_tickets": base.filter(status=KitchenTicketModel.Status.IN_PROGRESS).count(),
        "ready_tickets": base.filter(status=KitchenTicketModel.Status.READY).count(),
        "served_tickets": base.filter(status=KitchenTicketModel.Status.SERVED).count(),
        "cancelled_tickets": base.filter(status=KitchenTicketModel.Status.CANCELLED).count(),
        "delayed_tickets": delayed,
        "average_prep_seconds": int(avg_duration.total_seconds()) if avg_duration else 0,
        "tickets_by_priority": list(base.values("priority").annotate(count=Count("id")).order_by("priority")),
    }


@transaction.atomic
def assign_ticket_staff(ticket, staff, user, note=None):
    KitchenTicketAssignmentModel.objects.filter(ticket=ticket, staff=staff, is_active=True).update(note=note)
    assignment, created = KitchenTicketAssignmentModel.objects.get_or_create(
        ticket=ticket,
        staff=staff,
        is_active=True,
        defaults={"assigned_by": user, "note": note},
    )
    if not created and note is not None:
        assignment.note = note
        assignment.save(update_fields=("note", "updated_at"))
    return assignment


@transaction.atomic
def unassign_ticket_staff(ticket, staff):
    return KitchenTicketAssignmentModel.objects.filter(ticket=ticket, staff=staff, is_active=True).update(
        is_active=False,
        unassigned_at=timezone.now(),
    )


@transaction.atomic
def assign_ticket_item_staff(ticket_item, staff, user, note=None):
    KitchenTicketItemAssignmentModel.objects.filter(ticket_item=ticket_item, staff=staff, is_active=True).update(note=note)
    assignment, created = KitchenTicketItemAssignmentModel.objects.get_or_create(
        ticket_item=ticket_item,
        staff=staff,
        is_active=True,
        defaults={"assigned_by": user, "note": note},
    )
    if not created and note is not None:
        assignment.note = note
        assignment.save(update_fields=("note", "updated_at"))
    return assignment


@transaction.atomic
def unassign_ticket_item_staff(ticket_item, staff):
    return KitchenTicketItemAssignmentModel.objects.filter(ticket_item=ticket_item, staff=staff, is_active=True).update(is_active=False)
