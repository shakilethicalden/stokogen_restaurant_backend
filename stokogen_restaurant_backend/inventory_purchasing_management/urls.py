from django.urls import include, path
from rest_framework.routers import DefaultRouter

from inventory_purchasing_management.views import (
    BranchTransferViewSet,
    GoodsReceivedViewSet,
    IngredientCategoryViewSet,
    IngredientStockViewSet,
    IngredientViewSet,
    InventoryConsumptionViewSet,
    KitchenWastageViewSet,
    PurchaseOrderViewSet,
    RecipeIngredientViewSet,
    StockAdjustmentViewSet,
    StockMovementViewSet,
    SupplierPaymentViewSet,
    SupplierViewSet,
    UnitViewSet,
)

router = DefaultRouter()
router.register("ingredient-units", UnitViewSet, basename="ingredient-units")
router.register("suppliers", SupplierViewSet, basename="suppliers")
router.register("ingredient-categories", IngredientCategoryViewSet, basename="ingredient-categories")
router.register("ingredients", IngredientViewSet, basename="ingredients")
router.register("recipe-ingredients", RecipeIngredientViewSet, basename="recipe-ingredients")
router.register("ingredient-stocks", IngredientStockViewSet, basename="ingredient-stocks")
router.register("stock-movements", StockMovementViewSet, basename="stock-movements")
router.register("stock-adjustments", StockAdjustmentViewSet, basename="stock-adjustments")
router.register("purchase-orders", PurchaseOrderViewSet, basename="purchase-orders")
router.register("supplier-payments", SupplierPaymentViewSet, basename="supplier-payments")
router.register("goods-received", GoodsReceivedViewSet, basename="goods-received")
router.register("inventory-consumptions", InventoryConsumptionViewSet, basename="inventory-consumptions")
router.register("kitchen-wastages", KitchenWastageViewSet, basename="kitchen-wastages")
router.register("branch-transfers", BranchTransferViewSet, basename="branch-transfers")

urlpatterns = [
    path("", include(router.urls)),
]
