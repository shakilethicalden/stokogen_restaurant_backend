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
    RecipeIngredientModel,
    StockAdjustmentModel,
    StockMovementModel,
    SupplierModel,
    SupplierPaymentModel,
    UnitModel,
)


for model in (
    UnitModel,
    SupplierModel,
    IngredientCategoryModel,
    IngredientModel,
    RecipeIngredientModel,
    IngredientStockModel,
    PurchaseOrderModel,
    PurchaseOrderItemModel,
    SupplierPaymentModel,
    GoodsReceivedModel,
    GoodsReceivedItemModel,
    StockMovementModel,
    StockAdjustmentModel,
    InventoryConsumptionModel,
    KitchenWastageModel,
    BranchTransferModel,
    BranchTransferItemModel,
):
    admin.site.register(model)
