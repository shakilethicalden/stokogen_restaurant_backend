from django.contrib import admin

from inventory_purchasing_management.models import (
    BranchTransferItemModel,
    BranchTransferModel,
    GoodsReceivedItemModel,
    GoodsReceivedModel,
    IngredientCategoryModel,
    IngredientModel,
    IngredientStockModel,
    InventoryConsumptionModel,
    KitchenWastageModel,
    PurchaseOrderItemModel,
    PurchaseOrderModel,
    StockMovementModel,
    SupplierModel,
    UnitModel,
)


for model in (
    UnitModel,
    SupplierModel,
    IngredientCategoryModel,
    IngredientModel,
    IngredientStockModel,
    PurchaseOrderModel,
    PurchaseOrderItemModel,
    GoodsReceivedModel,
    GoodsReceivedItemModel,
    StockMovementModel,
    InventoryConsumptionModel,
    KitchenWastageModel,
    BranchTransferModel,
    BranchTransferItemModel,
):
    admin.site.register(model)
