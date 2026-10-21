from decimal import Decimal

from rest_framework import serializers

from inventory_purchasing_management.alerts import check_low_stock
from inventory_purchasing_management.models import IngredientStockModel, StockMovementModel


def get_stock(branch, warehouse, ingredient):
    stock, _ = IngredientStockModel.objects.select_for_update().get_or_create(
        branch=branch,
        warehouse=warehouse,
        ingredient=ingredient,
        defaults={"quantity": Decimal("0.000"), "avg_cost": Decimal("0.00"), "last_purchase_price": Decimal("0.00")},
    )
    return stock


def increase_stock(*, branch, warehouse, ingredient, quantity, unit_cost, movement_type, reference=None, note=None, user=None,
                   is_purchase=True):
    stock = get_stock(branch, warehouse, ingredient)
    old_value = stock.quantity * stock.avg_cost
    added_value = quantity * unit_cost
    new_quantity = stock.quantity + quantity
    stock.quantity = new_quantity
    if is_purchase:
        stock.last_purchase_price = unit_cost
    stock.avg_cost = (old_value + added_value) / new_quantity if new_quantity else Decimal("0.00")
    stock.save(update_fields=("quantity", "avg_cost", "last_purchase_price", "updated_at"))
    create_movement(branch, warehouse, ingredient, movement_type, quantity, unit_cost, reference, note, user)
    return stock


def decrease_stock(*, branch, warehouse, ingredient, quantity, movement_type, reference=None, note=None, user=None):
    stock = get_stock(branch, warehouse, ingredient)
    if stock.quantity < quantity:
        raise serializers.ValidationError({"quantity": "Insufficient stock."})
    previous_quantity = stock.quantity
    stock.quantity -= quantity
    stock.save(update_fields=("quantity", "updated_at"))
    check_low_stock(stock, ingredient, previous_quantity)
    create_movement(branch, warehouse, ingredient, movement_type, -quantity, stock.avg_cost, reference, note, user)
    return stock


def create_movement(branch, warehouse, ingredient, movement_type, quantity, unit_cost, reference, note, user):
    StockMovementModel.objects.create(
        branch=branch,
        warehouse=warehouse,
        ingredient=ingredient,
        movement_type=movement_type,
        quantity=quantity,
        unit_cost=unit_cost,
        reference_type=reference.__class__.__name__ if reference else None,
        reference_id=reference.pk if reference else None,
        note=note,
        created_by=user,
    )
