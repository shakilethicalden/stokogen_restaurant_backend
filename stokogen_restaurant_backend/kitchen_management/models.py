import uuid

from django.db import models
from django.utils import timezone

from core.utils.timezones import branch_localdate


class TimeStampedModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class KitchenTicketModel(TimeStampedModel):
    class Status(models.TextChoices):
        NEW = "NEW", "New"
        ACCEPTED = "ACCEPTED", "Accepted"
        IN_PROGRESS = "IN_PROGRESS", "In Progress"
        READY = "READY", "Ready"
        SERVED = "SERVED", "Served"
        CANCELLED = "CANCELLED", "Cancelled"

    class Priority(models.TextChoices):
        NORMAL = "NORMAL", "Normal"
        HIGH = "HIGH", "High"
        URGENT = "URGENT", "Urgent"

    order = models.OneToOneField("order_management.OrderModel", on_delete=models.CASCADE, related_name="kitchen_ticket")
    business = models.ForeignKey("users_auth.BusinessModel", on_delete=models.CASCADE, related_name="kitchen_tickets")
    branch = models.ForeignKey("branches.BranchModel", on_delete=models.CASCADE, related_name="kitchen_tickets")
    ticket_number = models.CharField(max_length=30, editable=False)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.NEW)
    priority = models.CharField(max_length=20, choices=Priority.choices, default=Priority.NORMAL)
    received_at = models.DateTimeField(default=timezone.now)
    accepted_at = models.DateTimeField(null=True, blank=True)
    ready_at = models.DateTimeField(null=True, blank=True)
    served_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at", "id")
        unique_together = ("branch", "ticket_number")

    def __str__(self):
        return f"{self.ticket_number} - {self.order.order_number}"

    @classmethod
    def generate_ticket_number(cls, branch):
        date_part = branch_localdate(branch).strftime("%Y%m%d")
        prefix = f"KIT-{date_part}-"
        last_ticket = (
            cls.objects.select_for_update()
            .filter(branch=branch, ticket_number__startswith=prefix)
            .order_by("-ticket_number")
            .first()
        )
        next_number = int(last_ticket.ticket_number.rsplit("-", 1)[-1]) + 1 if last_ticket else 1
        return f"{prefix}{next_number:04d}"


class KitchenTicketItemModel(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PREPARING = "PREPARING", "Preparing"
        READY = "READY", "Ready"
        SERVED = "SERVED", "Served"
        CANCELLED = "CANCELLED", "Cancelled"

    ticket = models.ForeignKey(KitchenTicketModel, on_delete=models.CASCADE, related_name="items")
    order_item = models.OneToOneField("order_management.OrderItemModel", on_delete=models.CASCADE, related_name="kitchen_ticket_item")
    item_name = models.CharField(max_length=255)
    quantity = models.PositiveIntegerField(default=1)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    started_at = models.DateTimeField(null=True, blank=True)
    ready_at = models.DateTimeField(null=True, blank=True)
    served_at = models.DateTimeField(null=True, blank=True)
    note = models.TextField(null=True, blank=True)

    class Meta:
        ordering = ("created_at", "id")

    def __str__(self):
        return f"{self.item_name} - {self.status}"


class KitchenTicketAssignmentModel(TimeStampedModel):
    ticket = models.ForeignKey(KitchenTicketModel, on_delete=models.CASCADE, related_name="assignments")
    staff = models.ForeignKey("staff_management.StaffModel", on_delete=models.CASCADE, related_name="kitchen_ticket_assignments")
    assigned_by = models.ForeignKey("users_auth.User", on_delete=models.SET_NULL, related_name="kitchen_ticket_assignments_made", null=True, blank=True)
    assigned_at = models.DateTimeField(default=timezone.now)
    unassigned_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    note = models.TextField(null=True, blank=True)

    class Meta:
        ordering = ("-assigned_at", "id")


class KitchenTicketItemAssignmentModel(TimeStampedModel):
    ticket_item = models.ForeignKey(KitchenTicketItemModel, on_delete=models.CASCADE, related_name="assignments")
    staff = models.ForeignKey("staff_management.StaffModel", on_delete=models.CASCADE, related_name="kitchen_item_assignments")
    assigned_by = models.ForeignKey("users_auth.User", on_delete=models.SET_NULL, related_name="kitchen_item_assignments_made", null=True, blank=True)
    assigned_at = models.DateTimeField(default=timezone.now)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    note = models.TextField(null=True, blank=True)

    class Meta:
        ordering = ("-assigned_at", "id")


class KitchenItemStatusLogModel(TimeStampedModel):
    ticket_item = models.ForeignKey(KitchenTicketItemModel, on_delete=models.CASCADE, related_name="status_logs")
    previous_status = models.CharField(max_length=20, null=True, blank=True)
    new_status = models.CharField(max_length=20)
    changed_by = models.ForeignKey("users_auth.User", on_delete=models.SET_NULL, related_name="kitchen_status_logs", null=True, blank=True)
    note = models.TextField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at", "id")
