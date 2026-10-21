import uuid

from django.db import models

class BranchModel(models.Model):
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255, null=True)
    business = models.ForeignKey("users_auth.BusinessModel", on_delete=models.CASCADE, related_name="branches", null=True)
    address = models.TextField(null=True, blank=True)
    phone_number = models.CharField(max_length=20, null=True, blank=True)
    branch_manager = models.ForeignKey(
        "staff_management.StaffModel",
        on_delete=models.SET_NULL,
        related_name="managed_branches",
        null=True,
        blank=True,
    )
    opening_time = models.TimeField(null=True, blank=True)
    closing_time = models.TimeField(null=True, blank=True)
    vat_tax_percentage = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    # IANA name; empty means the business time zone is used.
    time_zone = models.CharField(max_length=64, blank=True, default="", db_default="")
    map_url = models.URLField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=[("active", "Active"), ("inactive", "Inactive")], default="active")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        business_name = self.business.name if self.business else "No Business"
        return f'{self.name} - {business_name}'
    
class TableModel(models.Model):
    class TableStatus(models.TextChoices):
        AVAILABLE = "AVAILABLE", "Available"
        OCCUPIED = "OCCUPIED", "Occupied"
        RESERVED = "RESERVED", "Reserved"

    class TableLocation(models.TextChoices):
        INDOOR = "Indoor", "Indoor"
        OUTDOOR = "outdoor", "Outdoor"
        VIP = "VIP", "VIP"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey("BranchModel", on_delete=models.CASCADE, related_name="tables")
    table_number = models.CharField(max_length=10)
    capacity = models.PositiveIntegerField()
    status = models.CharField(max_length=20, choices=TableStatus.choices, default=TableStatus.AVAILABLE)
    table_location = models.CharField(max_length=20, choices=TableLocation.choices, default=TableLocation.INDOOR)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("branch", "table_number")

    def __str__(self):
        return f'Table {self.table_number} - {self.branch.name}'

class WarehouseModel(models.Model):
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255, null=True)
    branch = models.ForeignKey('BranchModel', on_delete=models.CASCADE, related_name="warehouses", null=True)
    address = models.TextField(null=True, blank=True)
    phone_number = models.CharField(max_length=20, null=True, blank=True)
    warehouse_incharge = models.ForeignKey(
        'staff_management.StaffModel',
        on_delete=models.SET_NULL,
        related_name="managed_warehouses",
        null=True,
        blank=True,
    )
    map_url = models.URLField(null=True, blank=True)
    is_default_sale_warehouse = models.BooleanField(default=False)
    status = models.CharField(max_length=20, choices=[("active", "Active"), ("inactive", "Inactive")], default="active")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("branch",),
                condition=models.Q(is_default_sale_warehouse=True),
                name="unique_default_sale_warehouse_per_branch",
            )
        ]

    def __str__(self):
        return f'{self.name} - {self.branch.name if self.branch else "No Branch"}'