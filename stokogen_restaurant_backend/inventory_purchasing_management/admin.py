from django.contrib import admin

from .models import (GoodsReceiptModel, IngredientModel, IngredientStockModel, PurchaseItemModel,
                     PurchaseModel, PurchasePaymentModel, StockLotModel, StockMovementModel, SupplierModel)


class InventoryReadOnlyAdmin(admin.ModelAdmin):
    """Mutate through the API so stock, totals, and audit records stay synchronized."""
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


for model in (SupplierModel, IngredientModel, PurchaseModel, PurchaseItemModel, GoodsReceiptModel,
              PurchasePaymentModel, IngredientStockModel, StockLotModel, StockMovementModel):
    admin.site.register(model, InventoryReadOnlyAdmin)
