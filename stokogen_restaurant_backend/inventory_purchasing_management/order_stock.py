from collections import defaultdict
from decimal import Decimal

from django.db import transaction
from django.db.models import Q, Sum
from rest_framework import serializers

from branches.models import WarehouseModel
from inventory_purchasing_management.models import IngredientModel, RecipeIngredientModel, StockMovementModel
from inventory_purchasing_management.stock import decrease_stock, get_stock, increase_stock


ORDER_REFERENCE_TYPE = "OrderModel"


def _recipe_usage(menu_item_id, variant_id, multiplier, usage):
    variant_filter = Q(variant__isnull=True)
    if variant_id:
        variant_filter |= Q(variant_id=variant_id)
    for recipe in RecipeIngredientModel.objects.filter(variant_filter, menu_item_id=menu_item_id):
        usage[recipe.ingredient_id] += recipe.quantity * multiplier


def required_ingredients(order, release_all=False):
    """Ingredient quantities needed by the order's non-cancelled items."""
    usage = defaultdict(lambda: Decimal("0.000"))
    if release_all:
        return usage
    items = order.items.exclude(kitchen_status="CANCELLED").select_related("combo").prefetch_related("combo__items")
    for item in items:
        if item.combo_id:
            for combo_item in item.combo.items.filter(is_deleted=False):
                _recipe_usage(combo_item.menu_item_id, combo_item.variant_id, combo_item.quantity * item.quantity, usage)
        elif item.menu_item_id:
            _recipe_usage(item.menu_item_id, item.variant_id, item.quantity, usage)
    return usage


def consumed_ingredients(order):
    """Net quantity already taken out of stock for the order, per (warehouse, ingredient)."""
    rows = (
        StockMovementModel.objects.filter(reference_type=ORDER_REFERENCE_TYPE, reference_id=order.pk)
        .values("warehouse_id", "ingredient_id")
        .annotate(total=Sum("quantity"))
    )
    return {(row["warehouse_id"], row["ingredient_id"]): -row["total"] for row in rows if row["total"]}


def _return_stock(order, warehouse, ingredient, quantity, user):
    stock = get_stock(order.branch, warehouse, ingredient)
    increase_stock(
        branch=order.branch, warehouse=warehouse, ingredient=ingredient, quantity=quantity, unit_cost=stock.avg_cost,
        movement_type=StockMovementModel.MovementType.SALE_RETURN, reference=order,
        note=f"Stock returned from order {order.order_number}.", user=user, is_purchase=False,
    )


@transaction.atomic
def sync_order_stock(order, user=None, release_all=False):
    """Deduct recipe ingredients for an order, or return them, so stock matches the order's current items."""
    user = user if getattr(user, "is_authenticated", False) else None
    required = {ingredient_id: qty for ingredient_id, qty in required_ingredients(order, release_all).items() if qty}
    consumed = consumed_ingredients(order)
    if not required and not consumed:
        return

    warehouse = None
    if required:
        warehouse = WarehouseModel.objects.filter(branch=order.branch, is_default_sale_warehouse=True).first()
        if not warehouse:
            raise serializers.ValidationError(
                {"items": "This branch has no default sale warehouse to take recipe ingredients from."}
            )

    ingredient_ids = set(required) | {ingredient_id for _, ingredient_id in consumed}
    ingredients = IngredientModel.objects.in_bulk(ingredient_ids)
    warehouses = WarehouseModel.objects.in_bulk({warehouse_id for warehouse_id, _ in consumed})

    # Return everything taken from a warehouse that is no longer the sale warehouse.
    for (warehouse_id, ingredient_id), quantity in consumed.items():
        if warehouse is None or warehouse_id != warehouse.pk:
            if quantity > 0:
                _return_stock(order, warehouses[warehouse_id], ingredients[ingredient_id], quantity, user)

    if warehouse is None:
        return

    shortages = []
    deductions = []
    for ingredient_id in sorted(ingredient_ids, key=str):
        ingredient = ingredients[ingredient_id]
        delta = required.get(ingredient_id, Decimal("0.000")) - consumed.get((warehouse.pk, ingredient_id), Decimal("0.000"))
        if delta < 0:
            _return_stock(order, warehouse, ingredient, -delta, user)
        elif delta > 0:
            stock = get_stock(order.branch, warehouse, ingredient)
            if stock.quantity < delta:
                shortages.append(f"{ingredient.name} (needs {delta}, available {stock.quantity})")
            deductions.append((ingredient, delta))

    if shortages:
        raise serializers.ValidationError({"items": f"Insufficient stock for: {', '.join(shortages)}."})

    for ingredient, quantity in deductions:
        decrease_stock(
            branch=order.branch, warehouse=warehouse, ingredient=ingredient, quantity=quantity,
            movement_type=StockMovementModel.MovementType.SALE, reference=order,
            note=f"Used for order {order.order_number}.", user=user,
        )
