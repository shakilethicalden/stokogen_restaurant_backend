"""Supplier balances and purchase order payment totals, always recalculated from the records."""
from decimal import Decimal

from django.db.models import DecimalField, ExpressionWrapper, F, Sum
from django.db.models.functions import Coalesce

from inventory_purchasing_management.models import PurchaseOrderModel, SupplierModel, SupplierPaymentModel

ZERO = Decimal("0.00")
MONEY = DecimalField(max_digits=14, decimal_places=2)
# A purchase order is owed to the supplier once it is placed; drafts and cancelled orders are not.
CONFIRMED_STATUSES = (
    PurchaseOrderModel.Status.ORDERED,
    PurchaseOrderModel.Status.PARTIAL_RECEIVED,
    PurchaseOrderModel.Status.RECEIVED,
)
PO_PAYABLE = ExpressionWrapper(
    F("subtotal") - F("discount_amount") + F("tax_amount") + F("shipping_charge"), output_field=MONEY
)


def completed_payments(**filters):
    return SupplierPaymentModel.objects.filter(status=SupplierPaymentModel.Status.COMPLETED, **filters)


def sum_amount(queryset, expression="amount"):
    return queryset.aggregate(total=Coalesce(Sum(expression, output_field=MONEY), ZERO, output_field=MONEY))["total"]


def sync_purchase_order_payments(po):
    po.paid_amount = sum_amount(completed_payments(purchase_order=po))
    if po.paid_amount <= 0:
        po.payment_status = PurchaseOrderModel.PaymentStatus.UNPAID
    elif po.paid_amount < po.payable_amount:
        po.payment_status = PurchaseOrderModel.PaymentStatus.PARTIAL
    else:
        po.payment_status = PurchaseOrderModel.PaymentStatus.PAID
    po.save(update_fields=("paid_amount", "payment_status", "updated_at"))


def supplier_owed(supplier):
    """Opening balance plus confirmed purchase orders minus completed payments."""
    purchases = sum_amount(PurchaseOrderModel.objects.filter(supplier=supplier, status__in=CONFIRMED_STATUSES), PO_PAYABLE)
    return supplier.opening_balance + purchases - sum_amount(completed_payments(supplier=supplier))


def money(value):
    return str(Decimal(value).quantize(Decimal("0.01")))


def supplier_statement(supplier, date_from=None, date_to=None):
    """Purchases (owed) and payments (paid) in date order with a running balance."""
    entries = [
        {
            "date": po.purchase_date, "type": "PURCHASE", "reference": po.purchase_number, "purchase_order_id": str(po.pk),
            "debit": po.payable_amount, "credit": ZERO, "created_at": po.created_at,
        }
        for po in PurchaseOrderModel.objects.filter(supplier=supplier, status__in=CONFIRMED_STATUSES)
    ] + [
        {
            "date": payment.payment_date, "type": "PAYMENT", "reference": payment.payment_number,
            "purchase_order_id": str(payment.purchase_order_id) if payment.purchase_order_id else None,
            "debit": ZERO, "credit": payment.amount, "created_at": payment.created_at,
        }
        for payment in completed_payments(supplier=supplier)
    ]
    entries.sort(key=lambda entry: (entry["date"], entry["created_at"]))
    balance = supplier.opening_balance
    opening = None
    rows = []
    for entry in entries:
        if date_to and entry["date"] > date_to:
            break
        if date_from and entry["date"] < date_from:
            balance += entry["debit"] - entry["credit"]
            continue
        if opening is None:
            opening = balance
        balance += entry["debit"] - entry["credit"]
        rows.append({**{key: value for key, value in entry.items() if key != "created_at"}, "balance": balance})
    return {
        "supplier": {"id": str(supplier.pk), "name": supplier.name},
        "date_from": date_from,
        "date_to": date_to,
        "opening_balance": money(balance if opening is None else opening),
        "total_purchases": money(sum((row["debit"] for row in rows), ZERO)),
        "total_payments": money(sum((row["credit"] for row in rows), ZERO)),
        "closing_balance": money(balance),
        "entries": [{**row, "debit": money(row["debit"]), "credit": money(row["credit"]), "balance": money(row["balance"])} for row in rows],
    }


def sync_supplier_balance(supplier):
    supplier = SupplierModel.objects.select_for_update().get(pk=supplier.pk)
    supplier.current_balance = supplier_owed(supplier)
    supplier.save(update_fields=("current_balance", "updated_at"))
    return supplier
