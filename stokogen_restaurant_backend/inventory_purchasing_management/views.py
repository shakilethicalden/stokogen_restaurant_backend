from django.db.models import Q
from rest_framework import filters, serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from core.utils.pagination import BasePagination
from core.utils.viewsets import BaseModelViewSet
from inventory_purchasing_management.models import (
    BranchTransferModel,
    GoodsReceivedModel,
    IngredientCategoryModel,
    IngredientModel,
    IngredientStockModel,
    InventoryConsumptionModel,
    KitchenWastageModel,
    PurchaseOrderModel,
    RecipeIngredientModel,
    SupplierModel,
    UnitModel,
)
from inventory_purchasing_management.serializers import (
    BranchTransferSerializer,
    GoodsReceivedSerializer,
    IngredientCategorySerializer,
    IngredientSerializer,
    IngredientStockSerializer,
    InventoryConsumptionSerializer,
    KitchenWastageSerializer,
    PurchaseOrderSerializer,
    RecipeIngredientSerializer,
    SupplierSerializer,
    UnitSerializer,
    get_user_business,
)
from users_auth.models import User


class InventoryAccessMixin:
    permission_classes = (IsAuthenticated,)
    pagination_class = BasePagination
    filter_backends = (filters.SearchFilter, filters.OrderingFilter)

    def _user_can_write(self):
        user = self.request.user
        if user.role == User.Role.SUPER_ADMIN:
            return False
        return get_user_business(user) is not None

    def create(self, request, *args, **kwargs):
        if not self._user_can_write():
            return Response({"detail": "Only business admins and active branch staff can create this resource."}, status=status.HTTP_403_FORBIDDEN)
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        if not self._user_can_write():
            return Response({"detail": "Only business admins and active branch staff can update this resource."}, status=status.HTTP_403_FORBIDDEN)
        return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        if not self._user_can_write():
            return Response({"detail": "Only business admins and active branch staff can delete this resource."}, status=status.HTTP_403_FORBIDDEN)
        return super().destroy(request, *args, **kwargs)

    def scope_business(self, queryset, field="business"):
        user = self.request.user
        if user.role == User.Role.SUPER_ADMIN:
            return queryset
        business = get_user_business(user)
        if not business:
            return queryset.none()
        return queryset.filter(**{field: business})

    def scope_branch(self, queryset, branch_path="branch__"):
        user = self.request.user
        if user.role == User.Role.SUPER_ADMIN:
            return queryset
        business = get_user_business(user)
        if not business:
            return queryset.none()
        if user.role == User.Role.BUSINESS_ADMIN:
            return queryset.filter(**{f"{branch_path}business": business})
        staff = getattr(user, "staff_profile", None)
        if staff and staff.status == "active" and staff.branch_id:
            return queryset.filter(**{f"{branch_path}id": staff.branch_id})
        return queryset.none()


class UnitViewSet(InventoryAccessMixin, BaseModelViewSet):
    serializer_class = UnitSerializer
    search_fields = ("name", "short_name")
    ordering_fields = ("name", "short_name", "status", "created_at")
    ordering = ("name",)

    def get_queryset(self):
        return self.scope_business(UnitModel.objects.all())


class SupplierViewSet(InventoryAccessMixin, BaseModelViewSet):
    serializer_class = SupplierSerializer
    search_fields = ("name", "contact_person", "email", "phone", "tax_number")
    ordering_fields = ("name", "status", "current_balance", "created_at")
    ordering = ("name",)

    def get_queryset(self):
        return self.scope_business(SupplierModel.objects.all())


class IngredientCategoryViewSet(InventoryAccessMixin, BaseModelViewSet):
    serializer_class = IngredientCategorySerializer
    search_fields = ("name", "description")
    ordering_fields = ("name", "status", "created_at")
    ordering = ("name",)

    def get_queryset(self):
        return self.scope_business(IngredientCategoryModel.objects.all())


class IngredientViewSet(InventoryAccessMixin, BaseModelViewSet):
    serializer_class = IngredientSerializer
    search_fields = ("name", "sku", "category__name", "unit__name")
    ordering_fields = ("name", "sku", "cost_per_unit", "reorder_level", "status", "created_at")
    ordering = ("name",)

    def get_queryset(self):
        queryset = IngredientModel.objects.select_related("business", "category", "unit")
        for param in ("category_id", "unit_id", "status"):
            value = self.request.query_params.get(param)
            if value:
                queryset = queryset.filter(**{param: value})
        return self.scope_business(queryset)


class RecipeIngredientViewSet(InventoryAccessMixin, BaseModelViewSet):
    serializer_class = RecipeIngredientSerializer
    search_fields = ("menu_item__name", "variant__name", "ingredient__name", "ingredient__sku")
    ordering_fields = ("quantity", "created_at", "menu_item__name", "ingredient__name")
    ordering = ("menu_item__name", "ingredient__name")

    def get_queryset(self):
        queryset = RecipeIngredientModel.objects.select_related(
            "business", "menu_item", "menu_item__category", "variant", "ingredient", "ingredient__unit",
        )
        for param in ("menu_item_id", "variant_id", "ingredient_id"):
            value = self.request.query_params.get(param)
            if value:
                queryset = queryset.filter(**{param: serializers.UUIDField().run_validation(value)})
        branch_id = self.request.query_params.get("branch_id")
        if branch_id:
            queryset = queryset.filter(menu_item__category__branch_id=serializers.UUIDField().run_validation(branch_id))
        return self.scope_branch(queryset, branch_path="menu_item__category__branch__")


class IngredientStockViewSet(InventoryAccessMixin, BaseModelViewSet):
    serializer_class = IngredientStockSerializer
    http_method_names = ("get", "head", "options")
    search_fields = ("ingredient__name", "ingredient__sku", "branch__name", "warehouse__name")
    ordering_fields = ("quantity", "avg_cost", "last_purchase_price", "created_at")
    ordering = ("ingredient__name",)

    def get_queryset(self):
        queryset = IngredientStockModel.objects.select_related("branch", "branch__business", "warehouse", "ingredient", "ingredient__business", "ingredient__unit")
        for param in ("branch_id", "warehouse_id", "ingredient_id"):
            value = self.request.query_params.get(param)
            if value:
                queryset = queryset.filter(**{param: serializers.UUIDField().run_validation(value)})
        return self.scope_branch(queryset)


class PurchaseOrderViewSet(InventoryAccessMixin, BaseModelViewSet):
    serializer_class = PurchaseOrderSerializer
    search_fields = ("purchase_number", "supplier__name", "notes", "branch__name", "warehouse__name")
    ordering_fields = ("purchase_date", "created_at", "subtotal", "status", "payment_status")
    ordering = ("-created_at",)

    def get_queryset(self):
        queryset = PurchaseOrderModel.objects.select_related("business", "branch", "warehouse", "supplier", "created_by").prefetch_related("items", "items__ingredient")
        for param in ("branch_id", "warehouse_id", "supplier_id"):
            value = self.request.query_params.get(param)
            if value:
                queryset = queryset.filter(**{param: serializers.UUIDField().run_validation(value)})
        for param in ("status", "payment_status"):
            value = self.request.query_params.get(param)
            if value:
                queryset = queryset.filter(**{param: value})
        return self.scope_branch(queryset)


class GoodsReceivedViewSet(InventoryAccessMixin, BaseModelViewSet):
    serializer_class = GoodsReceivedSerializer
    search_fields = ("grn_no", "purchase_ref__purchase_number", "notes", "branch__name", "warehouse__name")
    ordering_fields = ("received_date", "created_at")
    ordering = ("-created_at",)

    def get_queryset(self):
        queryset = GoodsReceivedModel.objects.select_related("business", "purchase_ref", "branch", "warehouse", "created_by").prefetch_related("items", "items__product")
        for param in ("branch_id", "warehouse_id", "purchase_ref_id"):
            value = self.request.query_params.get(param)
            if value:
                queryset = queryset.filter(**{param: serializers.UUIDField().run_validation(value)})
        return self.scope_branch(queryset)


class InventoryConsumptionViewSet(InventoryAccessMixin, BaseModelViewSet):
    serializer_class = InventoryConsumptionSerializer
    search_fields = ("ingredient__name", "note", "branch__name", "warehouse__name")
    ordering_fields = ("quantity", "created_at")
    ordering = ("-created_at",)

    def get_queryset(self):
        return self.scope_branch(InventoryConsumptionModel.objects.select_related("branch", "warehouse", "ingredient", "created_by"))


class KitchenWastageViewSet(InventoryAccessMixin, BaseModelViewSet):
    serializer_class = KitchenWastageSerializer
    search_fields = ("ingredient__name", "reason", "note", "branch__name", "warehouse__name")
    ordering_fields = ("quantity", "created_at")
    ordering = ("-created_at",)

    def get_queryset(self):
        return self.scope_branch(KitchenWastageModel.objects.select_related("branch", "warehouse", "ingredient", "created_by"))


class BranchTransferViewSet(InventoryAccessMixin, BaseModelViewSet):
    serializer_class = BranchTransferSerializer
    search_fields = ("transfer_no", "notes", "from_branch__name", "to_branch__name")
    ordering_fields = ("transfer_date", "status", "created_at")
    ordering = ("-created_at",)

    def get_queryset(self):
        queryset = BranchTransferModel.objects.select_related("business", "from_branch", "from_warehouse", "to_branch", "to_warehouse", "created_by").prefetch_related("items")
        queryset = self.scope_business(queryset)
        user = self.request.user
        staff = getattr(user, "staff_profile", None)
        if user.role != User.Role.SUPER_ADMIN and staff and staff.status == "active" and staff.branch_id:
            queryset = queryset.filter(Q(from_branch_id=staff.branch_id) | Q(to_branch_id=staff.branch_id))
        return queryset
