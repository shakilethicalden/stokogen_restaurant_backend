from django.db import transaction
from django.db.models import F, Q
from rest_framework.decorators import action
from rest_framework import filters, serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from branches.models import BranchModel
from core.utils.api_response import api_response
from core.utils.pagination import BasePagination
from core.utils.plan_limits import check_plan_limit
from core.utils.periods import LocalPeriod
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
    StockAdjustmentModel,
    StockMovementModel,
    SupplierModel,
    SupplierPaymentModel,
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
    StockAdjustmentSerializer,
    StockMovementSerializer,
    SupplierPaymentSerializer,
    SupplierPaymentVoidSerializer,
    SupplierSerializer,
    SupplierStatementQuerySerializer,
    UnitSerializer,
    get_user_business,
)
from inventory_purchasing_management.supplier_ledger import supplier_statement, sync_supplier_balance
from users_auth.models import User

ADJUSTMENT_ROLES = (User.Role.BUSINESS_ADMIN, User.Role.MANAGER, User.Role.INVENTORY_MANAGER, User.Role.WAREHOUSE_INCHARGE)
PAYMENT_ROLES = (User.Role.BUSINESS_ADMIN, User.Role.MANAGER, User.Role.INVENTORY_MANAGER)


def low_stock(queryset):
    return queryset.filter(ingredient__reorder_level__gt=0, quantity__lte=F("ingredient__reorder_level"))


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

    @transaction.atomic
    def perform_create(self, serializer):
        check_plan_limit(serializer.validated_data["business"], "suppliers")
        serializer.save()

    @action(detail=True, methods=("get",), url_path="statement")
    def statement(self, request, *args, **kwargs):
        if request.user.role not in PAYMENT_ROLES + (User.Role.SUPER_ADMIN,):
            return Response({"detail": "You do not have access to supplier statements."}, status=status.HTTP_403_FORBIDDEN)
        query = SupplierStatementQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        data = supplier_statement(self.get_object(), query.validated_data.get("date_from"), query.validated_data.get("date_to"))
        return api_response(success=True, message="Supplier statement retrieved successfully", data=data)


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
        ).filter(menu_item__is_deleted=False)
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
        if "low_stock" in self.request.query_params and serializers.BooleanField().run_validation(self.request.query_params["low_stock"]):
            queryset = low_stock(queryset)
        return self.scope_branch(queryset)

    @action(detail=False, methods=("get",), url_path="low-stock")
    def low_stock(self, request, *args, **kwargs):
        """Stock at or below the ingredient's reorder level, lowest first."""
        queryset = self.filter_queryset(low_stock(self.get_queryset())).order_by("quantity", "ingredient__name")
        page = self.paginate_queryset(queryset)
        return self.get_paginated_response(self.get_serializer(page, many=True).data)


class StockMovementViewSet(InventoryAccessMixin, BaseModelViewSet):
    """Every stock change: purchases, sales, returns, consumption, wastage, transfers and adjustments."""
    serializer_class = StockMovementSerializer
    http_method_names = ("get", "head", "options")
    search_fields = ("ingredient__name", "ingredient__sku", "note", "reference_type")
    ordering_fields = ("created_at", "quantity", "movement_type")
    ordering = ("-created_at", "id")

    def get_queryset(self):
        queryset = StockMovementModel.objects.select_related("branch", "warehouse", "ingredient", "ingredient__unit", "created_by")
        params = self.request.query_params
        for param in ("branch_id", "warehouse_id", "ingredient_id", "reference_id"):
            if params.get(param):
                queryset = queryset.filter(**{param: serializers.UUIDField().run_validation(params[param])})
        for param in ("movement_type", "reference_type"):
            if params.get(param):
                queryset = queryset.filter(**{param: params[param]})
        if params.get("date_from") or params.get("date_to"):
            date_from = serializers.DateField().run_validation(params.get("date_from"))
            date_to = serializers.DateField().run_validation(params.get("date_to"))
            if date_from > date_to:
                raise serializers.ValidationError({"date_from": "date_from cannot be after date_to."})
            branches = list(self.scope_branch(BranchModel.objects.select_related("business"), branch_path=""))
            queryset = queryset.filter(LocalPeriod(branches, date_from, date_to).q())
        return self.scope_branch(queryset)


class StockAdjustmentViewSet(InventoryAccessMixin, BaseModelViewSet):
    """Create and read only, so the adjustment history cannot be rewritten."""
    serializer_class = StockAdjustmentSerializer
    http_method_names = ("get", "post", "head", "options")
    search_fields = ("ingredient__name", "ingredient__sku", "note")
    ordering_fields = ("created_at", "difference")
    ordering = ("-created_at", "id")

    def get_queryset(self):
        queryset = StockAdjustmentModel.objects.select_related("branch", "warehouse", "ingredient", "ingredient__unit", "created_by")
        params = self.request.query_params
        for param in ("branch_id", "warehouse_id", "ingredient_id"):
            if params.get(param):
                queryset = queryset.filter(**{param: serializers.UUIDField().run_validation(params[param])})
        for param in ("adjustment_type", "reason"):
            if params.get(param):
                queryset = queryset.filter(**{param: params[param]})
        return self.scope_branch(queryset)

    def create(self, request, *args, **kwargs):
        if request.user.role not in ADJUSTMENT_ROLES:
            return Response(
                {"detail": "Only business admins, managers, inventory managers and warehouse incharges can adjust stock."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().create(request, *args, **kwargs)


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

    @transaction.atomic
    def perform_create(self, serializer):
        check_plan_limit(serializer.validated_data["business"], "purchase_orders")
        serializer.save()

    @transaction.atomic
    def perform_destroy(self, instance):
        # Orders with payments or received goods are protected and cannot be deleted.
        supplier = instance.supplier
        instance.delete()
        sync_supplier_balance(supplier)


class SupplierPaymentViewSet(InventoryAccessMixin, BaseModelViewSet):
    """Create and read only; a wrong payment is voided, never edited or deleted."""
    serializer_class = SupplierPaymentSerializer
    http_method_names = ("get", "post", "head", "options")
    search_fields = ("payment_number", "supplier__name", "purchase_order__purchase_number", "transaction_reference", "note")
    ordering_fields = ("payment_date", "amount", "created_at")
    ordering = ("-payment_date", "-created_at", "id")

    def get_queryset(self):
        queryset = SupplierPaymentModel.objects.select_related("supplier", "purchase_order", "created_by", "voided_by")
        params = self.request.query_params
        for param in ("supplier_id", "purchase_order_id"):
            if params.get(param):
                queryset = queryset.filter(**{param: serializers.UUIDField().run_validation(params[param])})
        for param in ("status", "payment_method"):
            if params.get(param):
                queryset = queryset.filter(**{param: params[param]})
        if params.get("date_from"):
            queryset = queryset.filter(payment_date__gte=serializers.DateField().run_validation(params["date_from"]))
        if params.get("date_to"):
            queryset = queryset.filter(payment_date__lte=serializers.DateField().run_validation(params["date_to"]))
        if self.request.user.role in (User.Role.SUPER_ADMIN, User.Role.BUSINESS_ADMIN):
            return self.scope_business(queryset)
        # Branch staff only see payments for their branch's purchase orders.
        return self.scope_branch(queryset, branch_path="purchase_order__branch__")

    def _check_role(self):
        if self.request.user.role not in PAYMENT_ROLES:
            return Response(
                {"detail": "Only business admins, managers and inventory managers can manage supplier payments."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return None

    def create(self, request, *args, **kwargs):
        return self._check_role() or super().create(request, *args, **kwargs)

    @action(detail=True, methods=("post",), url_path="void")
    def void(self, request, *args, **kwargs):
        denied = self._check_role()
        if denied:
            return denied
        payment = self.get_object()
        if not payment.purchase_order_id and request.user.role != User.Role.BUSINESS_ADMIN:
            return Response({"detail": "Only business admins can void on-account payments."}, status=status.HTTP_403_FORBIDDEN)
        serializer = SupplierPaymentVoidSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment = serializer.save(payment, request.user)
        return api_response(success=True, message="Supplier payment voided", data=self.get_serializer(payment).data)


class GoodsReceivedViewSet(InventoryAccessMixin, BaseModelViewSet):
    serializer_class = GoodsReceivedSerializer
    # Stock was already received; corrections go through stock adjustments.
    http_method_names = ("get", "post", "head", "options")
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
    http_method_names = ("get", "post", "head", "options")
    search_fields = ("ingredient__name", "note", "branch__name", "warehouse__name")
    ordering_fields = ("quantity", "created_at")
    ordering = ("-created_at",)

    def get_queryset(self):
        return self.scope_branch(InventoryConsumptionModel.objects.select_related("branch", "warehouse", "ingredient", "created_by"))


class KitchenWastageViewSet(InventoryAccessMixin, BaseModelViewSet):
    serializer_class = KitchenWastageSerializer
    http_method_names = ("get", "post", "head", "options")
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

    def perform_destroy(self, instance):
        if instance.status == BranchTransferModel.Status.COMPLETED:
            raise serializers.ValidationError({"detail": "Completed transfers cannot be deleted; their stock has already moved."})
        instance.delete()
