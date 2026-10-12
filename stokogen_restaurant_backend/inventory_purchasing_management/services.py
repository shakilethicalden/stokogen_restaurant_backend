"""Mutations run inside a transaction; lock purchase, then warehouse, in that order."""
from decimal import Decimal

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from branches.models import WarehouseModel
from .models import (
    GoodsReceiptModel, IngredientStockModel, PurchaseModel, PurchasePaymentModel,
    StockLotModel, StockMovementModel,
)


def receive_purchase(purchase, data, user):
    if purchase.status not in (PurchaseModel.Status.ORDERED, PurchaseModel.Status.PARTIALLY_RECEIVED):
        raise ValidationError({"status": "Only ordered or partially received purchases can receive goods."})
    warehouse = WarehouseModel.objects.select_for_update().get(pk=purchase.warehouse_id)
    if warehouse.status != "active" or warehouse.branch_id != purchase.branch_id:
        raise ValidationError({"warehouse": "The purchase warehouse must be active and in the purchase branch."})
    if purchase.order_date > timezone.localdate():
        raise ValidationError({"order_date": "Cannot receive goods before the order date."})
    if purchase.receipts.filter(reference=data["reference"]).exists():
        raise ValidationError({"reference": "This delivery reference has already been received."})
    receipt = GoodsReceiptModel.objects.create(
        purchase=purchase, reference=data["reference"], notes=data["notes"], received_by=user,
    )
    items = {item.pk: item for item in purchase.items.select_related("ingredient")}
    for row in data["items"]:
        item = items.get(row["purchase_item"])
        if not item:
            raise ValidationError({"items": "Every purchase_item must belong to this purchase."})
        quantity = row["quantity"]
        if item.received_quantity + quantity > item.quantity:
            raise ValidationError({"quantity": "Delivery exceeds the outstanding purchase quantity."})
        if item.base_unit == "PIECE" and quantity % 1:
            raise ValidationError({"quantity": "PIECE quantities must be whole numbers."})
        expiry = row.get("expiry_date")
        if item.ingredient.is_perishable and not expiry:
            raise ValidationError({"expiry_date": "Expiry date is required for perishable ingredients."})
        if expiry and expiry < timezone.localdate():
            raise ValidationError({"expiry_date": "Cannot receive expired ingredients."})
        base_quantity = quantity * item.conversion_factor
        stock, _ = IngredientStockModel.objects.get_or_create(warehouse=warehouse, ingredient=item.ingredient)
        if stock.quantity_on_hand + base_quantity >= Decimal("100000000000"):
            raise ValidationError({"quantity": "Stock quantity exceeds the supported range."})
        lot = StockLotModel.objects.create(
            receipt=receipt, purchase_item=item, warehouse=warehouse, ingredient=item.ingredient,
            batch_number=row["batch_number"], expiry_date=expiry,
            received_quantity=base_quantity, quantity_remaining=base_quantity,
        )
        StockMovementModel.objects.create(
            lot=lot, quantity=base_quantity, reason=StockMovementModel.Reason.RECEIPT,
            reference=data["reference"], notes=data["notes"], created_by=user,
        )
        stock.quantity_on_hand += base_quantity
        stock.save(update_fields=("quantity_on_hand", "updated_at"))
        item.received_quantity += quantity
        item.save(update_fields=("received_quantity", "updated_at"))
    purchase.status = PurchaseModel.Status.RECEIVED if all(i.received_quantity == i.quantity for i in items.values()) else PurchaseModel.Status.PARTIALLY_RECEIVED
    purchase.save(update_fields=("status", "updated_at"))
    return receipt


def pay_supplier(purchase, data, user):
    if purchase.status in (PurchaseModel.Status.DRAFT, PurchaseModel.Status.CANCELLED):
        raise ValidationError({"status": "Payments require a confirmed, non-cancelled purchase."})
    if purchase.payments.filter(reference=data["reference"]).exists():
        raise ValidationError({"reference": "This payment reference has already been recorded."})
    if data["amount"] > purchase.balance_due:
        raise ValidationError({"amount": "Payment cannot exceed the purchase balance due."})
    payment = PurchasePaymentModel.objects.create(purchase=purchase, paid_by=user, **data)
    purchase.paid_amount += payment.amount
    purchase.save(update_fields=("paid_amount", "updated_at"))
    return payment


def adjust_lot(lot, data, user):
    # Lock the warehouse before re-reading balances so receipts and adjustments serialize.
    WarehouseModel.objects.select_for_update().get(pk=lot.warehouse_id)
    lot = StockLotModel.objects.select_related("purchase_item").get(pk=lot.pk)
    if lot.movements.filter(reference=data["reference"]).exists():
        raise ValidationError({"reference": "This movement reference already exists for this lot."})
    if lot.purchase_item.base_unit == "PIECE" and data["quantity"] % 1:
        raise ValidationError({"quantity": "PIECE quantities must be whole numbers."})
    if data["reason"] == "USAGE" and lot.expiry_date and lot.expiry_date < timezone.localdate():
        raise ValidationError({"lot": "Expired stock cannot be used; record wastage instead."})
    remaining = lot.quantity_remaining + data["quantity"]
    if remaining < 0:
        raise ValidationError({"quantity": "Insufficient stock in this lot."})
    stock = IngredientStockModel.objects.get(warehouse_id=lot.warehouse_id, ingredient_id=lot.ingredient_id)
    on_hand = stock.quantity_on_hand + data["quantity"]
    if remaining >= Decimal("100000000000") or on_hand >= Decimal("100000000000"):
        raise ValidationError({"quantity": "Stock quantity exceeds the supported range."})
    movement = StockMovementModel.objects.create(lot=lot, created_by=user, **data)
    lot.quantity_remaining = remaining
    lot.save(update_fields=("quantity_remaining", "updated_at"))
    stock.quantity_on_hand = on_hand
    stock.save(update_fields=("quantity_on_hand", "updated_at"))
    return movement
