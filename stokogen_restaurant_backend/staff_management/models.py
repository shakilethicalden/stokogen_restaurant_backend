import uuid
from django.db import models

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
    # branch = models.ForeignKey("branches.BranchModel", on_delete=models.SET_NULL, related_name="staff", null=True)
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
