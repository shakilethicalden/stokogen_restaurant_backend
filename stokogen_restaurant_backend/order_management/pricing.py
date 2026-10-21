"""Server-side discount and tax; callers hold an order row lock inside a transaction."""
from decimal import ROUND_HALF_UP, Decimal

from django.utils import timezone
from rest_framework import serializers

CENT = Decimal("0.01")


def validate_offer_is_usable(offer, branch):
    now = timezone.now()
    if offer.branch_id != branch.id:
        raise serializers.ValidationError({"offer_id": "Offer must belong to the selected branch."})
    if offer.is_deleted or not offer.is_active:
        raise serializers.ValidationError({"offer_id": "This offer is not active."})
    if offer.start_at > now or offer.end_at < now:
        raise serializers.ValidationError({"offer_id": "This offer is not valid at this time."})


def eligible_amount(order, offer):
    """Order amount the offer applies to; restricted offers only count matching menu items."""
    item_ids = set(offer.applies_to_items.values_list("pk", flat=True))
    category_ids = set(offer.applies_to_categories.values_list("pk", flat=True))
    if not item_ids and not category_ids:
        return order.subtotal
    total = Decimal("0.00")
    for item in order.items.select_related("menu_item"):
        if item.menu_item and (item.menu_item_id in item_ids or item.menu_item.category_id in category_ids):
            total += item.total_price
    return total


def offer_discount(order, offer):
    if order.subtotal < offer.min_order_amount:
        raise serializers.ValidationError(
            {"offer_id": f"This offer needs a minimum order amount of {offer.min_order_amount}."}
        )
    base = eligible_amount(order, offer)
    if not base:
        raise serializers.ValidationError({"offer_id": "No item in this order is eligible for the offer."})
    if offer.discount_type == "percent":
        discount = base * offer.discount_value / Decimal("100")
        if offer.max_discount is not None:
            discount = min(discount, offer.max_discount)
    else:
        discount = offer.discount_value
    return min(discount, base).quantize(CENT, rounding=ROUND_HALF_UP)


def apply_order_pricing(order):
    """Set discount_amount from the offer and tax_amount from the branch VAT, when configured."""
    if order.offer_id:
        order.discount_amount = offer_discount(order, order.offer)
    elif order.discount_amount > order.subtotal:
        raise serializers.ValidationError({"discount_amount": "Discount cannot be more than the order subtotal."})
    vat_percentage = order.branch.vat_tax_percentage
    if vat_percentage is not None:
        taxable = order.subtotal - order.discount_amount
        order.tax_amount = (taxable * vat_percentage / Decimal("100")).quantize(CENT, rounding=ROUND_HALF_UP)
    order.save(update_fields=("discount_amount", "tax_amount", "updated_at"))
