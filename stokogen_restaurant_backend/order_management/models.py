import uuid

from django.db import models


class CustomerModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey("branches.BranchModel", on_delete=models.CASCADE, related_name="customers")
    full_name = models.CharField(max_length=255)
    email = models.EmailField(null=True, blank=True)
    phone = models.CharField(max_length=20, null=True, blank=True)
    address = models.TextField(null=True, blank=True)
    loyalty_points = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("full_name",)
        constraints = [
            models.UniqueConstraint(
                fields=("branch", "email"),
                name="unique_customer_email_per_branch",
            ),
            models.UniqueConstraint(
                fields=("branch", "phone"),
                name="unique_customer_phone_per_branch",
            ),
        ]

    def __str__(self):
        return f"{self.full_name} - {self.branch.name}"


class ReservationModel(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        CONFIRMED = "CONFIRMED", "Confirmed"
        CANCELLED = "CANCELLED", "Cancelled"
        COMPLETED = "COMPLETED", "Completed"

    class Source(models.TextChoices):
        PHONE = "phone", "Phone"
        WEB = "web", "Web"
        APP = "app", "App"
        WALK_IN = "walk_in", "Walk In"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey("branches.BranchModel", on_delete=models.CASCADE, related_name="reservations")
    customer = models.ForeignKey(
        "CustomerModel",
        on_delete=models.SET_NULL,
        related_name="reservations",
        null=True,
        blank=True,
    )
    tables = models.ManyToManyField("branches.TableModel", related_name="reservations", blank=True)
    guest_name = models.CharField(max_length=255, null=True, blank=True)
    guest_phone = models.CharField(max_length=20, null=True, blank=True)
    reservation_date = models.DateField()
    reservation_time = models.TimeField()
    number_of_guests = models.PositiveIntegerField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    source = models.CharField(max_length=20, choices=Source.choices, default=Source.PHONE)
    note = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("reservation_date", "reservation_time", "id")

    def __str__(self):
        guest = self.customer.full_name if self.customer else self.guest_name or "Guest"
        return f"{guest} - {self.reservation_date} {self.reservation_time}"
