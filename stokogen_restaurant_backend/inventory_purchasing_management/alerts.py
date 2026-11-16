"""Low-stock email alerts, sent when stock first drops to the ingredient's reorder level."""
import logging

from django.conf import settings
from django.db import transaction

from core.utils.mail import login_button, send_branded_email, send_in_background

logger = logging.getLogger(__name__)


def check_low_stock(stock, ingredient, previous_quantity):
    """Queue an alert when this change takes stock from above the reorder level to at or below it."""
    level = ingredient.reorder_level
    if not settings.LOW_STOCK_EMAIL_ALERTS or not level:
        return
    if previous_quantity > level >= stock.quantity:
        # Sent only if the surrounding transaction commits.
        transaction.on_commit(lambda: send_in_background(send_low_stock_alert, stock.pk))


def alert_recipients(stock):
    branch, warehouse = stock.branch, stock.warehouse
    owner = getattr(branch.business, "owner", None) if branch.business_id else None
    candidates = [
        owner.email if owner else None,
        branch.branch_manager.email if branch.branch_manager_id else None,
        warehouse.warehouse_incharge.email if warehouse.warehouse_incharge_id else None,
    ]
    return sorted({email for email in candidates if email})


def send_low_stock_alert(stock_pk):
    from inventory_purchasing_management.models import IngredientStockModel

    stock = (
        IngredientStockModel.objects.select_related(
            "branch__business__owner", "branch__branch_manager", "warehouse__warehouse_incharge", "ingredient__unit",
        )
        .filter(pk=stock_pk)
        .first()
    )
    if not stock:
        return
    recipients = alert_recipients(stock)
    if not recipients:
        return
    ingredient, unit = stock.ingredient, stock.ingredient.unit.short_name
    try:
        send_branded_email(
            f"Low stock: {ingredient.name} at {stock.branch.name}",
            (
                f"{ingredient.name} ({ingredient.sku}) is low in {stock.warehouse.name}, {stock.branch.name}.\n\n"
                f"Current stock: {stock.quantity} {unit}\n"
                f"Reorder level: {ingredient.reorder_level} {unit}\n\n"
                "Please create a purchase order or transfer stock."
            ),
            recipients,
            tone="warning", eyebrow="Low stock alert", heading=f"{ingredient.name} is running low",
            preheader=f"{stock.quantity} {unit} left at {stock.branch.name}.",
            paragraphs=[f"Stock of {ingredient.name} has reached its reorder level in {stock.warehouse.name}, {stock.branch.name}."],
            details=[
                {"label": "Ingredient", "value": f"{ingredient.name} ({ingredient.sku})"},
                {"label": "Branch", "value": stock.branch.name},
                {"label": "Warehouse", "value": stock.warehouse.name},
                {"label": "Current stock", "value": f"{stock.quantity} {unit}", "highlight": True},
                {"label": "Reorder level", "value": f"{ingredient.reorder_level} {unit}"},
            ],
            button=login_button("Open inventory"),
            note="Create a purchase order or transfer stock from another warehouse to refill it.",
        )
    except Exception:
        # A mail failure must never break the stock change that triggered it.
        logger.exception("Could not send low stock alert for stock %s", stock_pk)
