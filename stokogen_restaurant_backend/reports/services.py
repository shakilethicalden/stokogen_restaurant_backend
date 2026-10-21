"""Report calculations. Money values are returned as strings with 2 decimals, like the rest of the API."""
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Count, DecimalField, ExpressionWrapper, F, Sum, Value
from django.db.models.functions import Coalesce, TruncDate, TruncMonth, TruncWeek

from branches.models import TableModel
from core.utils.periods import LocalPeriod
from core.utils.timezones import branch_tz
from inventory_purchasing_management.models import (
    IngredientStockModel,
    PurchaseOrderModel,
    StockMovementModel,
)
from kitchen_management.models import KitchenTicketModel
from order_management.models import OrderItemModel, OrderModel, PaymentModel, ReservationModel
from order_management.reservations import held_table_ids

ZERO = Decimal("0")
CENT = Decimal("0.01")
MONEY = DecimalField(max_digits=16, decimal_places=2)
QUANTITY = DecimalField(max_digits=16, decimal_places=3)
PAYABLE = ExpressionWrapper(
    F("subtotal") - F("discount_amount") + F("tax_amount") + F("service_charge") + F("delivery_charge"),
    output_field=MONEY,
)
DUE = ExpressionWrapper(
    F("subtotal") - F("discount_amount") + F("tax_amount") + F("service_charge") + F("delivery_charge") - F("paid_amount"),
    output_field=MONEY,
)
OPEN_PAYMENT_STATUSES = (OrderModel.PaymentStatus.UNPAID, OrderModel.PaymentStatus.PARTIAL)
ACTIVE_KITCHEN_STATUSES = (
    KitchenTicketModel.Status.NEW,
    KitchenTicketModel.Status.ACCEPTED,
    KitchenTicketModel.Status.IN_PROGRESS,
    KitchenTicketModel.Status.READY,
)
TRUNC = {"day": TruncDate, "week": TruncWeek, "month": TruncMonth}


def total(expression, output_field=MONEY):
    return Coalesce(Sum(expression, output_field=output_field), Value(ZERO), output_field=output_field)


def money(value):
    return str(Decimal(value or 0).quantize(CENT, rounding=ROUND_HALF_UP))


def qty(value):
    return str(Decimal(value or 0).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP))


def branch_ids(branches):
    return [branch.pk for branch in branches]


# Sales

def sales_totals(orders):
    # Aliases are prefixed so they never clash with OrderModel field names.
    data = orders.aggregate(
        sum_orders=Count("id"),
        sum_gross_sales=total("subtotal"),
        sum_discount=total("discount_amount"),
        sum_tax=total("tax_amount"),
        sum_service_charge=total("service_charge"),
        sum_delivery_charge=total("delivery_charge"),
        sum_net_sales=total(PAYABLE),
        sum_paid=total("paid_amount"),
    )
    data = {key.removeprefix("sum_"): value for key, value in data.items()}
    outstanding = orders.filter(payment_status__in=OPEN_PAYMENT_STATUSES).aggregate(due=total(DUE))["due"]
    count = data["orders"]
    return {
        "orders": count,
        "gross_sales": money(data["gross_sales"]),
        "discount": money(data["discount"]),
        "tax": money(data["tax"]),
        "service_charge": money(data["service_charge"]),
        "delivery_charge": money(data["delivery_charge"]),
        "net_sales": money(data["net_sales"]),
        "paid": money(data["paid"]),
        "outstanding": money(outstanding),
        "average_order_value": money(data["net_sales"] / count if count else 0),
    }


def sales_series(period, group_by):
    """Net sales per local day/week/month, each branch bucketed in its own time zone."""
    buckets = defaultdict(lambda: {"orders": 0, "net_sales": ZERO})
    trunc = TRUNC[group_by]
    for branch in period.branches:
        start, end = period.bounds(branch)
        rows = (
            OrderModel.objects.filter(branch=branch, created_at__gte=start, created_at__lt=end)
            .annotate(bucket=trunc("created_at", tzinfo=branch_tz(branch)))
            .values("bucket")
            .annotate(orders=Count("id"), net_sales=total(PAYABLE))
        )
        for row in rows:
            key = row["bucket"].date() if hasattr(row["bucket"], "date") else row["bucket"]
            buckets[key]["orders"] += row["orders"]
            buckets[key]["net_sales"] += Decimal(row["net_sales"])
    return [
        {"period": key, "orders": value["orders"], "net_sales": money(value["net_sales"])}
        for key, value in sorted(buckets.items())
    ]


def sales_report(period, group_by):
    orders = OrderModel.objects.filter(period.q())
    by_type = orders.values("order_type").annotate(orders=Count("id"), net_sales=total(PAYABLE)).order_by("order_type")
    by_status = orders.values("payment_status").annotate(orders=Count("id")).order_by("payment_status")
    by_branch = orders.values("branch_id", "branch__name").annotate(orders=Count("id"), net_sales=total(PAYABLE)).order_by("branch__name")
    return {
        **period.describe(),
        "summary": sales_totals(orders),
        "series": sales_series(period, group_by),
        "by_order_type": [{"order_type": r["order_type"], "orders": r["orders"], "net_sales": money(r["net_sales"])} for r in by_type],
        "by_payment_status": [{"payment_status": r["payment_status"], "orders": r["orders"]} for r in by_status],
        "by_branch": [
            {"branch_id": str(r["branch_id"]), "branch_name": r["branch__name"], "orders": r["orders"], "net_sales": money(r["net_sales"])}
            for r in by_branch
        ],
    }


# Payments

def payments_report(period):
    payments = PaymentModel.objects.filter(period.q(branch_field="order__branch"))
    rows = payments.values("payment_method", "status").annotate(count=Count("id"), amount=total("amount"))
    methods = defaultdict(lambda: {"count": 0, "completed": ZERO, "pending": ZERO, "refunded": ZERO, "failed": ZERO})
    for row in rows:
        method = methods[row["payment_method"]]
        method["count"] += row["count"]
        method[row["status"].lower()] += Decimal(row["amount"])
    by_method = [
        {"payment_method": name, "count": value["count"], **{key: money(value[key]) for key in ("completed", "pending", "refunded", "failed")}}
        for name, value in sorted(methods.items())
    ]
    totals = {key: money(sum((value[key] for value in methods.values()), ZERO)) for key in ("completed", "pending", "refunded", "failed")}
    return {**period.describe(), "totals": {"payments": sum(v["count"] for v in methods.values()), **totals}, "by_method": by_method}


# Items

def top_items(period, limit=10, sort="quantity"):
    items = (
        OrderItemModel.objects.filter(period.q(branch_field="order__branch", time_field="order__created_at"))
        .exclude(kitchen_status=OrderItemModel.KitchenStatus.CANCELLED)
        .values("item_name", "menu_item_id", "combo_id")
        .annotate(quantity=Sum("quantity"), revenue=total("total_price"), orders=Count("order", distinct=True))
        .order_by("-quantity" if sort == "quantity" else "-revenue", "item_name")[:limit]
    )
    return [
        {
            "item_name": row["item_name"],
            "menu_item_id": str(row["menu_item_id"]) if row["menu_item_id"] else None,
            "combo_id": str(row["combo_id"]) if row["combo_id"] else None,
            "quantity": row["quantity"],
            "revenue": money(row["revenue"]),
            "orders": row["orders"],
        }
        for row in items
    ]


# Inventory

def stock_status(branches):
    stocks = IngredientStockModel.objects.filter(branch_id__in=branch_ids(branches)).select_related(
        "branch", "warehouse", "ingredient", "ingredient__unit"
    )
    warehouses = {}
    low_stock = []
    for stock in stocks:
        value = stock.quantity * stock.avg_cost
        entry = warehouses.setdefault(stock.warehouse_id, {
            "warehouse_id": str(stock.warehouse_id), "warehouse_name": stock.warehouse.name,
            "branch_id": str(stock.branch_id), "branch_name": stock.branch.name, "items": 0, "stock_value": ZERO,
        })
        entry["items"] += 1
        entry["stock_value"] += value
        reorder_level = stock.ingredient.reorder_level
        if reorder_level and stock.quantity <= reorder_level:
            low_stock.append({
                "ingredient_id": str(stock.ingredient_id), "ingredient_name": stock.ingredient.name,
                "unit": stock.ingredient.unit.short_name, "warehouse_id": str(stock.warehouse_id),
                "warehouse_name": stock.warehouse.name, "branch_name": stock.branch.name,
                "quantity": qty(stock.quantity), "reorder_level": qty(reorder_level),
            })
    rows = sorted(warehouses.values(), key=lambda row: (row["branch_name"], row["warehouse_name"]))
    stock_value = sum((row["stock_value"] for row in rows), ZERO)
    for row in rows:
        row["stock_value"] = money(row["stock_value"])
    low_stock.sort(key=lambda row: (row["branch_name"], row["ingredient_name"]))
    return {"stock_value": money(stock_value), "by_warehouse": rows, "low_stock": low_stock}


def inventory_report(period, limit=10):
    movements = StockMovementModel.objects.filter(period.q())
    movement_value = ExpressionWrapper(F("quantity") * F("unit_cost"), output_field=MONEY)
    by_type = movements.values("movement_type").annotate(count=Count("id"), value=total(movement_value)).order_by("movement_type")
    wastage = (
        movements.filter(movement_type=StockMovementModel.MovementType.WASTAGE)
        .values("ingredient_id", "ingredient__name", "ingredient__unit__short_name")
        .annotate(wasted_quantity=total(F("quantity"), QUANTITY), wasted_value=total(movement_value))
        .order_by("wasted_value")[:limit]
    )
    return {
        **period.describe(),
        **stock_status(period.branches),
        # Stock leaving (sales, wastage, consumption, transfer out) has negative quantity and value.
        "movements": [{"movement_type": r["movement_type"], "count": r["count"], "value": money(r["value"])} for r in by_type],
        "top_wastage": [
            {
                "ingredient_id": str(r["ingredient_id"]), "ingredient_name": r["ingredient__name"],
                "unit": r["ingredient__unit__short_name"], "quantity": qty(-r["wasted_quantity"]), "value": money(-r["wasted_value"]),
            }
            for r in wastage
        ],
    }


# Purchases

def purchases_report(period, limit=10):
    purchases = PurchaseOrderModel.objects.filter(period.date_q()).exclude(status=PurchaseOrderModel.Status.CANCELLED)
    payable = ExpressionWrapper(
        F("subtotal") - F("discount_amount") + F("tax_amount") + F("shipping_charge"), output_field=MONEY
    )
    summary = purchases.aggregate(purchase_orders=Count("id"), total=total(payable), paid=total("paid_amount"))
    by_supplier = (
        purchases.values("supplier_id", "supplier__name")
        .annotate(purchase_orders=Count("id"), total=total(payable), paid=total("paid_amount"))
        .order_by("-total")[:limit]
    )
    by_status = purchases.values("status").annotate(purchase_orders=Count("id"), total=total(payable)).order_by("status")
    return {
        **period.describe(),
        "summary": {
            "purchase_orders": summary["purchase_orders"],
            "total": money(summary["total"]),
            "paid": money(summary["paid"]),
            "due": money(summary["total"] - summary["paid"]),
        },
        "by_supplier": [
            {
                "supplier_id": str(r["supplier_id"]), "supplier_name": r["supplier__name"], "purchase_orders": r["purchase_orders"],
                "total": money(r["total"]), "paid": money(r["paid"]), "due": money(r["total"] - r["paid"]),
            }
            for r in by_supplier
        ],
        "by_status": [{"status": r["status"], "purchase_orders": r["purchase_orders"], "total": money(r["total"])} for r in by_status],
    }


# Dashboard

def dashboard(branches):
    today = LocalPeriod(branches, default_days=1)
    yesterday = LocalPeriod(branches, default_days=1, days_back=1)
    ids = branch_ids(branches)
    today_sales = sales_totals(OrderModel.objects.filter(today.q()))
    yesterday_sales = sales_totals(OrderModel.objects.filter(yesterday.q()))
    collected = PaymentModel.objects.filter(today.q(branch_field="order__branch"), status=PaymentModel.Status.COMPLETED)
    open_orders = OrderModel.objects.filter(branch_id__in=ids, payment_status__in=OPEN_PAYMENT_STATUSES)

    tables = TableModel.objects.filter(branch_id__in=ids)
    occupied = tables.filter(status=TableModel.TableStatus.OCCUPIED).count()
    held = set()
    for branch in branches:
        held |= held_table_ids(branch.pk)
    reserved = tables.exclude(status=TableModel.TableStatus.OCCUPIED).filter(pk__in=held).count()
    table_count = tables.count()

    reservations_today = ReservationModel.objects.filter(today.date_q(date_field="reservation_date"))
    kitchen = KitchenTicketModel.objects.filter(branch_id__in=ids, status__in=ACTIVE_KITCHEN_STATUSES)
    kitchen_counts = dict(kitchen.values_list("status").annotate(count=Count("id")))

    return {
        **today.describe(),
        "branches": [{"id": str(branch.pk), "name": branch.name, "time_zone": str(branch_tz(branch))} for branch in branches],
        "sales_today": {
            **today_sales,
            "collected": money(collected.aggregate(amount=total("amount"))["amount"]),
        },
        "sales_yesterday": {key: yesterday_sales[key] for key in ("orders", "net_sales")},
        "open_orders": {
            "count": open_orders.count(),
            "due": money(open_orders.aggregate(due=total(DUE))["due"]),
        },
        "tables": {"total": table_count, "occupied": occupied, "reserved": reserved, "available": table_count - occupied - reserved},
        "reservations_today": {
            "total": reservations_today.count(),
            "upcoming": reservations_today.filter(status__in=ReservationModel.ACTIVE_STATUSES).count(),
            "seated": reservations_today.filter(status=ReservationModel.Status.COMPLETED).count(),
            "no_show": reservations_today.filter(status=ReservationModel.Status.NO_SHOW).count(),
        },
        "kitchen": {status.lower(): kitchen_counts.get(status, 0) for status in ACTIVE_KITCHEN_STATUSES},
        "low_stock_count": len(stock_status(branches)["low_stock"]),
        "top_items_today": top_items(today, limit=5),
    }
