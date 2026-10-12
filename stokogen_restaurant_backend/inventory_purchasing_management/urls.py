from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (GoodsReceiptViewSet, IngredientViewSet, PurchasePaymentViewSet, PurchaseViewSet,
                    StockLotViewSet, StockMovementViewSet, StockViewSet, SupplierViewSet)

router = DefaultRouter()
router.register("suppliers", SupplierViewSet, basename="suppliers")
router.register("ingredients", IngredientViewSet, basename="ingredients")
router.register("purchases", PurchaseViewSet, basename="purchases")
router.register("goods-receipts", GoodsReceiptViewSet, basename="goods-receipts")
router.register("purchase-payments", PurchasePaymentViewSet, basename="purchase-payments")
router.register("ingredient-stock", StockViewSet, basename="ingredient-stock")
router.register("stock-lots", StockLotViewSet, basename="stock-lots")
router.register("stock-movements", StockMovementViewSet, basename="stock-movements")

urlpatterns = [path("", include(router.urls))]
