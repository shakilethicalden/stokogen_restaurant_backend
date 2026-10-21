"""Payment totals; callers hold an order row lock inside a transaction."""
from decimal import Decimal

from django.db.models import Sum
from rest_framework import serializers

from order_management.loyalty import sync_order_loyalty
from order_management.models import OrderModel, PaymentModel


def preserve_legacy_payment(order):
    # Older orders stored only a total. Preserve it before introducing a ledger.
    if order.paid_amount > 0 and not order.payments.exists():
        PaymentModel.objects.create(
            order=order, amount=order.paid_amount, payment_method=PaymentModel.Method.OTHER,
            notes="Opening payment imported from the order paid_amount.", received_by=order.order_by,
        )


def sync_payment_totals(order):
    payments = PaymentModel.objects.filter(order=order)
    order.paid_amount = payments.filter(status=PaymentModel.Status.COMPLETED).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    if order.paid_amount > order.payable_amount:
        raise serializers.ValidationError({"amount": "Completed payments cannot exceed the order payable amount."})
    if order.paid_amount > 0:
        order.payment_status = OrderModel.PaymentStatus.PAID if order.paid_amount == order.payable_amount else OrderModel.PaymentStatus.PARTIAL
    elif payments.filter(status=PaymentModel.Status.REFUNDED).exists():
        order.payment_status = OrderModel.PaymentStatus.REFUNDED
    else:
        order.payment_status = OrderModel.PaymentStatus.UNPAID
    order.save(update_fields=("paid_amount", "payment_status", "updated_at"))
    sync_order_loyalty(order)
