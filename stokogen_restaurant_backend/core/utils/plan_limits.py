from datetime import datetime, time

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

PLAN_LIMIT_TYPES = (
    ("products", "Products"),
    ("branches", "Branches"),
    ("tables", "Tables"),
    ("staffs", "Staffs"),
    ("customers", "Customers"),
    ("suppliers", "Suppliers"),
    ("purchase_orders", "Purchase Orders"),
    ("sales", "Sales"),
)


DEFAULT_PLAN_LIMITS = PLAN_LIMIT_TYPES
PLAN_LIMIT_LABELS = dict(PLAN_LIMIT_TYPES)

# These limits count records created in the current calendar month (business time zone); the rest count all records.
MONTHLY_LIMITS = ("purchase_orders", "sales")
LIMIT_NAMES = {
    "products": "Product",
    "branches": "Branch",
    "tables": "Table",
    "staffs": "Staff",
    "customers": "Customer",
    "suppliers": "Supplier",
    "purchase_orders": "Monthly purchase order",
    "sales": "Monthly sales",
}


def get_plan_limit(plan, code):
    if not plan:
        return None

    limit = plan.limits.filter(code=code).first()
    if limit:
        return limit.limit_value

    return None


def month_start(business):
    from core.utils.timezones import business_localdate, business_tz

    first_day = business_localdate(business).replace(day=1)
    return timezone.make_aware(datetime.combine(first_day, time.min), business_tz(business))


def plan_usage(business, code):
    """How much of a limit the business is using now."""
    from branches.models import BranchModel, TableModel
    from inventory_purchasing_management.models import PurchaseOrderModel, SupplierModel
    from menu_management.models import MenuItem
    from order_management.models import CustomerModel, OrderModel
    from staff_management.models import StaffModel

    querysets = {
        "products": lambda: MenuItem.objects.filter(category__branch__business=business, is_deleted=False),
        "branches": lambda: BranchModel.objects.filter(business=business),
        "tables": lambda: TableModel.objects.filter(branch__business=business),
        "staffs": lambda: StaffModel.objects.filter(business=business),
        "customers": lambda: CustomerModel.objects.filter(branch__business=business),
        "suppliers": lambda: SupplierModel.objects.filter(business=business),
        "purchase_orders": lambda: PurchaseOrderModel.objects.filter(business=business),
        "sales": lambda: OrderModel.objects.filter(branch__business=business),
    }
    queryset = querysets[code]()
    if code in MONTHLY_LIMITS:
        queryset = queryset.filter(created_at__gte=month_start(business))
    return queryset.count()


def check_plan_limit(business, code):
    """Raise a 400 error if creating one more record would go over the plan limit.

    Call inside a transaction: the business row is locked so concurrent creates cannot both pass.
    """
    if business is None:
        return
    from users_auth.models import BusinessModel

    if transaction.get_connection().in_atomic_block:
        # Lock only the business row: PostgreSQL cannot lock the nullable side of the plan outer join.
        business = BusinessModel.objects.select_for_update(of=("self",)).select_related("plan").get(pk=business.pk)
    limit = get_plan_limit(business.plan, code)
    if limit is not None and plan_usage(business, code) >= limit:
        raise serializers.ValidationError({code: f"{LIMIT_NAMES[code]} limit reached for the current plan."})


def plan_usage_summary(business):
    """Used, limit and remaining for every limit type; limit None means unlimited."""
    limits = {limit.code: limit.limit_value for limit in business.plan.limits.all()} if business.plan else {}
    rows = []
    for code, label in PLAN_LIMIT_TYPES:
        used = plan_usage(business, code)
        limit = limits.get(code)
        rows.append({
            "code": code,
            "label": label,
            "period": "month" if code in MONTHLY_LIMITS else "total",
            "used": used,
            "limit": limit,
            "remaining": None if limit is None else max(limit - used, 0),
            "reached": limit is not None and used >= limit,
        })
    return rows
