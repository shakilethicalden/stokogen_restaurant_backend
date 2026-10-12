import uuid
from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import DecimalField, F, OuterRef, Q, Subquery, Sum, Value
from django.db.models.deletion import ProtectedError
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework import filters, serializers
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated

from core.utils.api_response import api_response
from core.utils.pagination import BasePagination
from core.utils.plan_limits import get_plan_limit
from core.utils.viewsets import BaseModelViewSet, BaseReadOnlyViewSet
from order_management.views import OrderManagementAccessMixin
from order_management.serializers import get_user_business, get_user_staff
from users_auth.models import BusinessModel, User
from .models import (
    GoodsReceiptModel, IngredientModel, IngredientStockModel, PurchaseModel,
    PurchasePaymentModel, StockLotModel, StockMovementModel, SupplierModel,
)
from .serializers import (
    AdjustmentInputSerializer, GoodsReceiptSerializer, IngredientSerializer, PaymentInputSerializer,
    PurchasePaymentSerializer, PurchaseSerializer, ReceiptInputSerializer, StockLotSerializer,
    StockMovementSerializer, StockSerializer, SupplierSerializer,
)
from .services import adjust_lot, pay_supplier, receive_purchase


class InventoryAccessMixin:
    permission_classes = (IsAuthenticated,)
    pagination_class = BasePagination
    filter_backends = (filters.SearchFilter, filters.OrderingFilter)
    branch_path = "branch__"
    uuid_filters = {"branch_id": "branch_id"}
    value_filters = {}
    ordering = ("-created_at", "id")

    def can_write(self):
        user = self.request.user
        if user.role == User.Role.SUPER_ADMIN:
            return False
        if user.role == User.Role.BUSINESS_ADMIN:
            return get_user_business(user) is not None
        staff = get_user_staff(user)
        return bool(staff and staff.status == "active" and staff.branch_id and staff.role in (
            "MANAGER", "INVENTORY_MANAGER", "WAREHOUSE_INCHARGE",
        ))

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.method not in ("GET", "HEAD", "OPTIONS") and not self.can_write():
            raise PermissionDenied("Only business admins, managers, inventory managers, and warehouse incharges can write inventory records.")

    def get_queryset(self):
        queryset = super().get_queryset()
        queryset = OrderManagementAccessMixin.scope_queryset_to_user(self, queryset, self.branch_path)
        for param, field in self.uuid_filters.items():
            if self.request.query_params.get(param):
                queryset = queryset.filter(**{field: serializers.UUIDField().run_validation(self.request.query_params[param])})
        for param, field in self.value_filters.items():
            if param in self.request.query_params:
                value = self.request.query_params[param]
                if param == "is_active":
                    value = serializers.BooleanField().run_validation(value)
                queryset = queryset.filter(**{field: value})
        return queryset

    def handle_exception(self, exc):
        if isinstance(exc, ProtectedError):
            exc = ValidationError({"detail": "This record has purchasing or stock history. Deactivate it instead of deleting it."})
        elif isinstance(exc, IntegrityError):
            exc = ValidationError({"detail": "A duplicate reference or conflicting record already exists."})
        return super().handle_exception(exc)


class LockedCRUDMixin:
    @transaction.atomic
    def create(self, request, *args, **kwargs):
        return super().create(request, *args, **kwargs)

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        return super().update(request, *args, **kwargs)

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        return super().destroy(request, *args, **kwargs)

    def get_object(self):
        obj = super().get_object()
        if self.request.method not in ("GET", "HEAD", "OPTIONS"):
            obj = type(obj).objects.select_for_update().get(pk=obj.pk)
        return obj


def enforce_plan_limit(branch, code, model):
    business = BusinessModel.objects.select_for_update().get(pk=branch.business_id)
    limit = get_plan_limit(business.plan, code)
    if limit is not None and model.objects.filter(branch__business=business).count() >= limit:
        raise ValidationError({code: "Limit reached for the current business plan."})


class SupplierViewSet(InventoryAccessMixin, LockedCRUDMixin, BaseModelViewSet):
    queryset = SupplierModel.objects.select_related("branch")
    serializer_class = SupplierSerializer
    search_fields = ("name", "contact_person", "email", "phone", "tax_number")
    ordering_fields = ("name", "created_at", "updated_at")
    value_filters = {"is_active": "is_active"}

    def perform_create(self, serializer):
        enforce_plan_limit(serializer.validated_data["branch"], "suppliers", SupplierModel)
        serializer.save()

    @action(detail=True, methods=("get",))
    def balance(self, request, pk=None):
        supplier = self.get_object()
        purchases = supplier.purchases.exclude(status__in=("DRAFT", "CANCELLED"))
        totals = purchases.aggregate(total=Sum("total_amount"), paid=Sum("paid_amount"))
        total, paid = totals["total"] or Decimal(0), totals["paid"] or Decimal(0)
        overdue = purchases.filter(due_date__lt=timezone.localdate()).aggregate(total=Sum(F("total_amount") - F("paid_amount")))["total"] or Decimal(0)
        return api_response(message="Data retrieved successfully", data={
            "supplier": str(supplier.pk), "total_amount": f"{total:.2f}", "paid_amount": f"{paid:.2f}",
            "balance_due": f"{total - paid:.2f}", "overdue_amount": f"{overdue:.2f}",
        })


class IngredientViewSet(InventoryAccessMixin, LockedCRUDMixin, BaseModelViewSet):
    queryset = IngredientModel.objects.select_related("branch")
    serializer_class = IngredientSerializer
    search_fields = ("name", "sku", "category")
    ordering_fields = ("name", "sku", "reorder_level", "created_at", "updated_at")
    value_filters = {"is_active": "is_active", "category": "category", "base_unit": "base_unit"}


class PurchaseViewSet(InventoryAccessMixin, LockedCRUDMixin, BaseModelViewSet):
    queryset = PurchaseModel.objects.select_related("branch", "supplier", "warehouse").prefetch_related("items", "payments")
    serializer_class = PurchaseSerializer
    search_fields = ("purchase_number", "supplier__name", "supplier_invoice_number", "notes")
    ordering_fields = ("order_date", "due_date", "total_amount", "paid_amount", "created_at", "updated_at")
    uuid_filters = {"branch_id": "branch_id", "supplier_id": "supplier_id", "warehouse_id": "warehouse_id"}
    value_filters = {"status": "status"}

    def get_queryset(self):
        queryset = super().get_queryset()
        for param, lookup in (("date_from", "order_date__gte"), ("date_to", "order_date__lte")):
            if param in self.request.query_params:
                queryset = queryset.filter(**{lookup: serializers.DateField().run_validation(self.request.query_params[param])})
        if "outstanding" in self.request.query_params:
            outstanding = serializers.BooleanField().run_validation(self.request.query_params["outstanding"])
            condition = Q(total_amount__gt=F("paid_amount")) & ~Q(status__in=("DRAFT", "CANCELLED"))
            queryset = queryset.filter(condition if outstanding else ~condition)
        return queryset

    def perform_create(self, serializer):
        enforce_plan_limit(serializer.validated_data["branch"], "purchase_orders", PurchaseModel)
        serializer.save(created_by=self.request.user, purchase_number=f"PO-{uuid.uuid4().hex.upper()}")

    def perform_destroy(self, instance):
        if instance.status != "DRAFT":
            raise ValidationError({"status": "Only draft purchases can be deleted. Cancel an unreceived purchase instead."})
        instance.delete()

    @action(detail=True, methods=("post",))
    @transaction.atomic
    def confirm(self, request, pk=None):
        purchase = self.get_object()
        if purchase.status != "DRAFT":
            raise ValidationError({"status": "Only draft purchases can be confirmed."})
        if not purchase.supplier.is_active or purchase.warehouse.status != "active" or purchase.warehouse.branch_id != purchase.branch_id:
            raise ValidationError("Supplier and warehouse must be active and in the purchase branch.")
        if purchase.items.filter(ingredient__is_active=False).exists():
            raise ValidationError("All purchased ingredients must be active.")
        purchase.status = "ORDERED"
        if purchase.due_date is None:
            purchase.due_date = purchase.order_date + timedelta(days=purchase.supplier.payment_terms_days)
        purchase.save(update_fields=("status", "due_date", "updated_at"))
        # Make empty stock visible to low-stock reports even before delivery.
        from branches.models import WarehouseModel
        WarehouseModel.objects.select_for_update().get(pk=purchase.warehouse_id)
        for item in purchase.items.all():
            IngredientStockModel.objects.get_or_create(warehouse_id=purchase.warehouse_id, ingredient_id=item.ingredient_id)
        return api_response(message="Purchase confirmed", data=self.get_serializer(purchase).data)

    @action(detail=True, methods=("post",))
    @transaction.atomic
    def cancel(self, request, pk=None):
        purchase = self.get_object()
        if purchase.status not in ("DRAFT", "ORDERED") or purchase.receipts.exists() or purchase.payments.exists():
            raise ValidationError({"status": "Only unreceived, unpaid draft or ordered purchases can be cancelled."})
        purchase.status = "CANCELLED"
        purchase.save(update_fields=("status", "updated_at"))
        return api_response(message="Purchase cancelled", data=self.get_serializer(purchase).data)

    @action(detail=True, methods=("post",))
    @transaction.atomic
    def receive(self, request, pk=None):
        purchase = self.get_object()
        serializer = ReceiptInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        receipt = receive_purchase(purchase, serializer.validated_data, request.user)
        return api_response(message="Goods received", data=GoodsReceiptSerializer(receipt).data, status_code=201)

    @action(detail=True, methods=("post",), url_path="payments")
    @transaction.atomic
    def record_payment(self, request, pk=None):
        purchase = self.get_object()
        serializer = PaymentInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment = pay_supplier(purchase, serializer.validated_data, request.user)
        return api_response(message="Supplier payment recorded", data=PurchasePaymentSerializer(payment).data, status_code=201)


class GoodsReceiptViewSet(InventoryAccessMixin, BaseReadOnlyViewSet):
    queryset = GoodsReceiptModel.objects.select_related("purchase").prefetch_related("lots__purchase_item")
    serializer_class = GoodsReceiptSerializer
    branch_path = "purchase__branch__"
    uuid_filters = {"branch_id": "purchase__branch_id", "purchase_id": "purchase_id"}
    search_fields = ("reference", "purchase__purchase_number")
    ordering_fields = ("created_at",)


class PurchasePaymentViewSet(InventoryAccessMixin, BaseReadOnlyViewSet):
    queryset = PurchasePaymentModel.objects.select_related("purchase")
    serializer_class = PurchasePaymentSerializer
    branch_path = "purchase__branch__"
    uuid_filters = {"branch_id": "purchase__branch_id", "purchase_id": "purchase_id", "supplier_id": "purchase__supplier_id"}
    search_fields = ("reference", "purchase__purchase_number")
    ordering_fields = ("created_at", "amount")


class StockLotViewSet(InventoryAccessMixin, BaseReadOnlyViewSet):
    queryset = StockLotModel.objects.select_related("purchase_item")
    serializer_class = StockLotSerializer
    branch_path = "ingredient__branch__"
    uuid_filters = {"branch_id": "ingredient__branch_id", "warehouse_id": "warehouse_id", "ingredient_id": "ingredient_id", "receipt_id": "receipt_id"}
    search_fields = ("batch_number", "ingredient__name", "ingredient__sku")
    ordering_fields = ("expiry_date", "created_at", "quantity_remaining")
    ordering = (F("expiry_date").asc(nulls_last=True), "created_at", "id")

    def get_queryset(self):
        queryset = super().get_queryset()
        if "expired" in self.request.query_params:
            expired = serializers.BooleanField().run_validation(self.request.query_params["expired"])
            condition = Q(expiry_date__lt=timezone.localdate())
            queryset = queryset.filter(condition if expired else ~condition)
        if "in_stock" in self.request.query_params:
            in_stock = serializers.BooleanField().run_validation(self.request.query_params["in_stock"])
            queryset = queryset.filter(quantity_remaining__gt=0) if in_stock else queryset.filter(quantity_remaining=0)
        if "expiry_before" in self.request.query_params:
            queryset = queryset.filter(expiry_date__lte=serializers.DateField().run_validation(self.request.query_params["expiry_before"]))
        return queryset

    @action(detail=True, methods=("post",))
    @transaction.atomic
    def adjust(self, request, pk=None):
        lot = self.get_object()
        serializer = AdjustmentInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        movement = adjust_lot(lot, serializer.validated_data, request.user)
        return api_response(message="Stock movement recorded", data=StockMovementSerializer(movement).data, status_code=201)


class StockViewSet(InventoryAccessMixin, BaseReadOnlyViewSet):
    queryset = IngredientStockModel.objects.select_related("ingredient", "warehouse")
    serializer_class = StockSerializer
    branch_path = "ingredient__branch__"
    uuid_filters = {"branch_id": "ingredient__branch_id", "warehouse_id": "warehouse_id", "ingredient_id": "ingredient_id"}
    search_fields = ("ingredient__name", "ingredient__sku", "warehouse__name")
    ordering_fields = ("quantity_on_hand", "usable_quantity", "updated_at")

    def get_queryset(self):
        usable = StockLotModel.objects.filter(warehouse_id=OuterRef("warehouse_id"), ingredient_id=OuterRef("ingredient_id")).filter(
            Q(expiry_date__isnull=True) | Q(expiry_date__gte=timezone.localdate())
        ).order_by().values("warehouse_id", "ingredient_id").annotate(total=Sum("quantity_remaining")).values("total")
        queryset = super().get_queryset().annotate(usable_quantity=Coalesce(Subquery(usable), Value(Decimal(0)), output_field=DecimalField(max_digits=14, decimal_places=3)))
        if "low_stock" in self.request.query_params:
            low = serializers.BooleanField().run_validation(self.request.query_params["low_stock"])
            condition = Q(usable_quantity__lte=F("ingredient__reorder_level"))
            queryset = queryset.filter(condition if low else ~condition)
        return queryset


class StockMovementViewSet(InventoryAccessMixin, BaseReadOnlyViewSet):
    queryset = StockMovementModel.objects.select_related("lot")
    serializer_class = StockMovementSerializer
    branch_path = "lot__ingredient__branch__"
    uuid_filters = {"branch_id": "lot__ingredient__branch_id", "warehouse_id": "lot__warehouse_id", "ingredient_id": "lot__ingredient_id", "lot_id": "lot_id"}
    value_filters = {"reason": "reason"}
    search_fields = ("reference", "notes")
    ordering_fields = ("created_at", "quantity")
