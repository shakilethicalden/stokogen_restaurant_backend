"""Customer loyalty points: earned on paid orders, redeemed as a LOYALTY_POINTS payment.

Callers hold an order row lock inside a transaction, like order_management.payments.
"""
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Sum
from rest_framework import serializers

from order_management.models import (
    CustomerModel,
    LoyaltySettingsModel,
    LoyaltyTransactionModel,
    OrderModel,
    PaymentModel,
)

EARN_TYPES = (LoyaltyTransactionModel.Type.EARN, LoyaltyTransactionModel.Type.EARN_REVERSAL)


def loyalty_settings(business):
    """The business's settings, or None when it has never configured loyalty."""
    if not business:
        return None
    return LoyaltySettingsModel.objects.filter(business=business).first()


def enabled_settings(business):
    settings = loyalty_settings(business)
    return settings if settings and settings.is_enabled else None


def points_value(settings, points):
    return (settings.point_value * points).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def change_points(customer, points, transaction_type, order=None, payment=None, note="", user=None):
    """Add (or remove, with negative points) points and record the change."""
    customer = CustomerModel.objects.select_for_update().get(pk=customer.pk)
    balance = customer.loyalty_points + points
    if balance < 0:
        raise serializers.ValidationError(
            {"loyalty_points": f"The customer has only {customer.loyalty_points} points."}
        )
    customer.loyalty_points = balance
    customer.save(update_fields=("loyalty_points", "updated_at"))
    return LoyaltyTransactionModel.objects.create(
        customer=customer, order=order, payment=payment, order_number=order.order_number if order else "",
        transaction_type=transaction_type, points=points, balance_after=balance, note=note,
        created_by=user if getattr(user, "is_authenticated", False) else None,
    )


def points_to_earn(order, settings):
    """Points for a fully paid order, based on money paid (points spent do not earn more points)."""
    if not order.customer_id or order.payment_status != OrderModel.PaymentStatus.PAID:
        return 0
    paid = (
        PaymentModel.objects.filter(order=order, status=PaymentModel.Status.COMPLETED)
        .exclude(payment_method=PaymentModel.Method.LOYALTY_POINTS)
        .aggregate(total=Sum("amount"))["total"]
        or Decimal("0")
    )
    return int(paid // settings.earn_per_amount) * settings.earn_points


def sync_order_loyalty(order, user=None):
    """Make the points earned on this order match its payments. Does nothing while loyalty is off."""
    settings = enabled_settings(order.branch.business)
    if not settings:
        return
    target = defaultdict(int)
    earn = points_to_earn(order, settings)
    if earn:
        target[order.customer_id] = earn
    current = defaultdict(int)
    for row in (
        LoyaltyTransactionModel.objects.filter(order=order, transaction_type__in=EARN_TYPES)
        .values("customer_id").annotate(points=Sum("points"))
    ):
        current[row["customer_id"]] = row["points"]
    for customer_id in set(target) | set(current):
        difference = target[customer_id] - current[customer_id]
        if difference > 0:
            change_points(CustomerModel(pk=customer_id), difference, LoyaltyTransactionModel.Type.EARN, order=order,
                          note=f"Earned on order {order.order_number}.", user=user)
        elif difference < 0:
            # Points already spent cannot be taken back; reverse what the customer still has.
            available = CustomerModel.objects.get(pk=customer_id).loyalty_points
            reverse = min(-difference, available)
            if reverse:
                change_points(CustomerModel(pk=customer_id), -reverse, LoyaltyTransactionModel.Type.EARN_REVERSAL,
                              order=order, note=f"Order {order.order_number} is no longer fully paid.", user=user)


def redeem_for_payment(payment, user=None):
    change_points(payment.order.customer, -payment.loyalty_points, LoyaltyTransactionModel.Type.REDEEM,
                  order=payment.order, payment=payment, note=f"Paid order {payment.order.order_number}.", user=user)


def return_redeemed(payment, user=None, note=""):
    change_points(payment.order.customer, payment.loyalty_points, LoyaltyTransactionModel.Type.REDEEM_RETURN,
                  order=payment.order, payment=payment, note=note or f"Payment on order {payment.order.order_number} reversed.",
                  user=user)


def release_order_loyalty(order, user=None):
    """Before an order is deleted: return redeemed points and reverse earned points."""
    for payment in order.payments.filter(payment_method=PaymentModel.Method.LOYALTY_POINTS, status=PaymentModel.Status.COMPLETED):
        return_redeemed(payment, user, note=f"Order {order.order_number} deleted.")
    earned = (
        LoyaltyTransactionModel.objects.filter(order=order, transaction_type__in=EARN_TYPES)
        .values("customer_id").annotate(points=Sum("points"))
    )
    for row in earned:
        available = CustomerModel.objects.get(pk=row["customer_id"]).loyalty_points
        reverse = min(row["points"], available)
        if reverse > 0:
            change_points(CustomerModel(pk=row["customer_id"]), -reverse, LoyaltyTransactionModel.Type.EARN_REVERSAL,
                          order=order, note=f"Order {order.order_number} deleted.", user=user)
