import uuid
from datetime import datetime, timedelta

from django.db import models
from django.utils import timezone

from core.utils.timezones import branch_tz

class StaffModel(models.Model):
    class Role(models.TextChoices):
            BUSINESS_ADMIN = "BUSINESS_ADMIN", "Business Admin"
            MANAGER = "MANAGER", "Manager"
            CASHIER = "CASHIER", "Cashier"
            WAITER = "WAITER", "Waiter"
            KITCHEN = "KITCHEN", "Kitchen"
            INVENTORY_MANAGER = "INVENTORY_MANAGER", "Inventory Manager"
            WAREHOUSE_INCHARGE = "WAREHOUSE_INCHARGE", "Warehouse Incharge"
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField("users_auth.User", on_delete=models.CASCADE, related_name="staff_profile", null=True, blank=True)
    full_name = models.CharField(max_length=255)
    business = models.ForeignKey("users_auth.BusinessModel", on_delete=models.CASCADE, related_name="staff")
    branch = models.ForeignKey("branches.BranchModel", on_delete=models.SET_NULL, related_name="staff", null=True)
    email = models.EmailField()
    phone = models.CharField(max_length=20, null=True, blank=True)
    join_date = models.DateField()
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.WAITER)
    status = models.CharField(max_length=20, choices=[("active", "Active"), ("inactive", "Inactive")], default="active")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("full_name",)
        unique_together = ("business", "email")

    def __str__(self):
        return f"{self.full_name} - {self.business.name}"


class ShiftModel(models.Model):
    """A scheduled work shift. date and times are the branch's local time; an end before the start ends next day."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    staff = models.ForeignKey("StaffModel", on_delete=models.CASCADE, related_name="shifts")
    branch = models.ForeignKey("branches.BranchModel", on_delete=models.CASCADE, related_name="shifts")
    date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    break_minutes = models.PositiveIntegerField(default=0)
    note = models.TextField(blank=True, default="")
    created_by = models.ForeignKey("users_auth.User", on_delete=models.SET_NULL, related_name="shifts_created", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("date", "start_time", "id")
        indexes = [models.Index(fields=("branch", "date")), models.Index(fields=("staff", "date"))]

    def __str__(self):
        return f"{self.staff.full_name} {self.date} {self.start_time}-{self.end_time}"

    @property
    def starts_at(self):
        return timezone.make_aware(datetime.combine(self.date, self.start_time), branch_tz(self.branch))

    @property
    def ends_at(self):
        end_date = self.date + timedelta(days=1) if self.end_time <= self.start_time else self.date
        return timezone.make_aware(datetime.combine(end_date, self.end_time), branch_tz(self.branch))

    @property
    def scheduled_minutes(self):
        return max(int((self.ends_at - self.starts_at).total_seconds() // 60) - self.break_minutes, 0)


class AttendanceModel(models.Model):
    """One clock-in/clock-out record. clock_out is empty while the staff member is on duty."""

    class Source(models.TextChoices):
        SELF = "SELF", "Clocked by staff"
        MANUAL = "MANUAL", "Entered by admin or manager"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    staff = models.ForeignKey("StaffModel", on_delete=models.CASCADE, related_name="attendance")
    branch = models.ForeignKey("branches.BranchModel", on_delete=models.CASCADE, related_name="attendance")
    shift = models.ForeignKey("ShiftModel", on_delete=models.SET_NULL, related_name="attendance", null=True, blank=True)
    clock_in = models.DateTimeField()
    clock_out = models.DateTimeField(null=True, blank=True)
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.SELF)
    note = models.TextField(blank=True, default="")
    created_by = models.ForeignKey("users_auth.User", on_delete=models.SET_NULL, related_name="attendance_created", null=True, blank=True)
    updated_by = models.ForeignKey("users_auth.User", on_delete=models.SET_NULL, related_name="attendance_updated", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-clock_in", "id")
        constraints = [
            models.UniqueConstraint(fields=("staff",), condition=models.Q(clock_out__isnull=True), name="one_open_attendance_per_staff"),
            models.CheckConstraint(condition=models.Q(clock_out__isnull=True) | models.Q(clock_out__gte=models.F("clock_in")),
                                   name="attendance_clock_out_after_clock_in"),
        ]
        indexes = [models.Index(fields=("branch", "clock_in"))]

    def __str__(self):
        return f"{self.staff.full_name} {self.clock_in:%Y-%m-%d %H:%M}"

    @property
    def worked_minutes(self):
        end = self.clock_out or timezone.now()
        return max(int((end - self.clock_in).total_seconds() // 60), 0)

    @property
    def late_minutes(self):
        if not self.shift:
            return 0
        return max(int((self.clock_in - self.shift.starts_at).total_seconds() // 60), 0)

    @property
    def left_early_minutes(self):
        if not self.shift or not self.clock_out:
            return 0
        return max(int((self.shift.ends_at - self.clock_out).total_seconds() // 60), 0)
