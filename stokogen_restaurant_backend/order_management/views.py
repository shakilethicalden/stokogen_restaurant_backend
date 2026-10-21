import logging

from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.decorators import action
from rest_framework import filters, generics, serializers, status
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from branches.models import TableModel
from core.utils.api_response import api_response
from core.utils.pagination import BasePagination
from core.utils.plan_limits import check_plan_limit
from core.utils.viewsets import BaseModelViewSet
from inventory_purchasing_management.order_stock import sync_order_stock
from order_management.loyalty import change_points, release_order_loyalty, return_redeemed
from order_management.models import (
    CustomerModel,
    LoyaltySettingsModel,
    LoyaltyTransactionModel,
    OrderModel,
    PaymentModel,
    ReservationModel,
)
from order_management.payments import sync_payment_totals
from order_management.receipts import build_receipt, email_receipt, render_receipt_html
from order_management.serializers import (
    CustomerSerializer,
    LoyaltyAdjustmentSerializer,
    LoyaltySettingsSerializer,
    LoyaltyTransactionSerializer,
    OrderSerializer,
    PaymentSerializer,
    ReservationAvailabilitySerializer,
    ReceiptEmailSerializer,
    ReservationSerializer,
    get_user_business,
    get_user_staff,
)
from users_auth.models import BusinessModel, User
from users_auth.subscription_status import business_for_user

logger = logging.getLogger(__name__)


class OrderManagementAccessMixin:
    permission_classes = (IsAuthenticated,)
    pagination_class = BasePagination

    def _user_can_write(self):
        user = self.request.user
        if user.role == User.Role.BUSINESS_ADMIN:
            return get_user_business(user) is not None
        staff = get_user_staff(user)
        return bool(staff and staff.status == "active" and staff.branch_id)

    def create(self, request, *args, **kwargs):
        if not self._user_can_write():
            return Response(
                {"detail": "Only business admins and active branch staff can create this resource."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        if not self._user_can_write():
            return Response(
                {"detail": "Only business admins and active branch staff can update this resource."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        if not self._user_can_write():
            return Response(
                {"detail": "Only business admins and active branch staff can delete this resource."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().destroy(request, *args, **kwargs)

    def scope_queryset_to_user(self, queryset, branch_path="branch__"):
        user = self.request.user
        if user.role == User.Role.SUPER_ADMIN:
            return queryset
        if user.role == User.Role.BUSINESS_ADMIN:
            business = get_user_business(user)
            if not business:
                return queryset.none()
            return queryset.filter(**{f"{branch_path}business": business})
        staff = get_user_staff(user)
        if staff and staff.status == "active" and staff.branch_id:
            return queryset.filter(**{f"{branch_path}id": staff.branch_id})
        return queryset.none()


class CustomerViewSet(OrderManagementAccessMixin, BaseModelViewSet):
    serializer_class = CustomerSerializer
    filter_backends = (filters.SearchFilter, filters.OrderingFilter)
    search_fields = ("full_name", "email", "phone", "address", "branch__name")
    ordering_fields = ("full_name", "loyalty_points", "created_at", "updated_at")
    ordering = ("full_name", "id")

    def get_queryset(self):
        queryset = CustomerModel.objects.select_related("branch", "branch__business", "branch__branch_manager")
        branch_id = self.request.query_params.get("branch_id")
        if branch_id:
            queryset = queryset.filter(branch_id=serializers.UUIDField().run_validation(branch_id))
        return self.scope_queryset_to_user(queryset)

    @transaction.atomic
    def perform_create(self, serializer):
        check_plan_limit(serializer.validated_data["branch"].business, "customers")
        serializer.save()

    @action(detail=True, methods=("get",), url_path="loyalty-transactions")
    def loyalty_transactions(self, request, *args, **kwargs):
        customer = self.get_object()
        queryset = customer.loyalty_transactions.select_related("created_by")
        page = self.paginate_queryset(queryset)
        return self.get_paginated_response(LoyaltyTransactionSerializer(page, many=True).data)

    @action(detail=True, methods=("post",), url_path="loyalty-adjustment")
    @transaction.atomic
    def loyalty_adjustment(self, request, *args, **kwargs):
        if request.user.role not in (User.Role.BUSINESS_ADMIN, User.Role.MANAGER):
            return Response({"detail": "Only business admins and managers can adjust points."}, status=status.HTTP_403_FORBIDDEN)
        customer = self.get_object()
        serializer = LoyaltyAdjustmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        entry = change_points(customer, serializer.validated_data["points"], LoyaltyTransactionModel.Type.ADJUSTMENT,
                              note=serializer.validated_data["note"], user=request.user)
        return api_response(success=True, message="Loyalty points adjusted", data=LoyaltyTransactionSerializer(entry).data,
                            status_code=status.HTTP_201_CREATED)


class ReservationViewSet(OrderManagementAccessMixin, BaseModelViewSet):
    serializer_class = ReservationSerializer
    filter_backends = (filters.SearchFilter, filters.OrderingFilter)
    search_fields = ("customer__full_name", "customer__email", "customer__phone", "note", "branch__name", "tables__table_number")
    ordering_fields = ("reservation_date", "reservation_time", "number_of_guests", "status", "source", "created_at", "updated_at")
    ordering = ("reservation_date", "reservation_time", "id")

    def get_queryset(self):
        queryset = (
            ReservationModel.objects.select_related(
                "branch", "branch__business", "branch__branch_manager", "customer", "customer__branch", "order",
            )
            .prefetch_related("tables", "tables__branch", "tables__branch__business")
            .distinct()
        )
        for param in ("branch_id", "customer_id"):
            value = self.request.query_params.get(param)
            if value:
                queryset = queryset.filter(**{param: serializers.UUIDField().run_validation(value)})
        for param in ("status", "source", "reservation_date"):
            value = self.request.query_params.get(param)
            if value:
                queryset = queryset.filter(**{param: value})
        return self.scope_queryset_to_user(queryset)

    # Table RESERVED status is derived from reservation times when tables are shown,
    # so creating, editing or cancelling a reservation never writes table status.

    @action(detail=True, methods=("post",), url_path="no-show")
    def no_show(self, request, *args, **kwargs):
        if not self._user_can_write():
            return Response(
                {"detail": "Only business admins and active branch staff can update reservations."},
                status=status.HTTP_403_FORBIDDEN,
            )
        reservation = self.get_object()
        if reservation.status not in ReservationModel.ACTIVE_STATUSES:
            raise serializers.ValidationError({"status": f"A {reservation.status} reservation cannot be marked NO_SHOW."})
        if reservation.starts_at > timezone.now():
            raise serializers.ValidationError({"status": "A reservation can be marked NO_SHOW only after its start time."})
        reservation.status = ReservationModel.Status.NO_SHOW
        reservation.save(update_fields=("status", "updated_at"))
        return api_response(
            success=True, message="Reservation marked as no-show", data=self.get_serializer(reservation).data
        )

    @action(detail=False, methods=("get",), url_path="availability")
    def availability(self, request, *args, **kwargs):
        query = ReservationAvailabilitySerializer(data=request.query_params, context=self.get_serializer_context())
        query.is_valid(raise_exception=True)
        return api_response(success=True, message="Availability retrieved successfully", data=query.availability())


class OrderViewSet(OrderManagementAccessMixin, BaseModelViewSet):
    serializer_class = OrderSerializer
    filter_backends = (filters.SearchFilter, filters.OrderingFilter)
    search_fields = (
        "order_number",
        "customer__full_name",
        "customer__phone",
        "tables__table_number",
        "waiter__full_name",
        "order_by__email",
        "order_by__username",
        "notes",
        "items__item_name",
    )
    ordering_fields = ("order_number", "created_at", "updated_at", "subtotal", "paid_amount", "payment_status", "order_type")
    ordering = ("-created_at", "id")

    def get_queryset(self):
        queryset = (
            OrderModel.objects.select_related(
                "branch",
                "branch__business",
                "customer",
                "customer__branch",
                "waiter",
                "order_by",
                "offer",
                "reservation__branch__business",
            )
            .prefetch_related("items", "items__addons", "items__modifiers", "payments", "tables__branch")
            .distinct()
        )
        for param in ("branch_id", "customer_id", "waiter_id", "order_by_id"):
            value = self.request.query_params.get(param)
            if value:
                queryset = queryset.filter(**{param: serializers.UUIDField().run_validation(value)})
        table_id = self.request.query_params.get("table_id")
        if table_id:
            table_id = serializers.UUIDField().run_validation(table_id)
            queryset = queryset.filter(tables__id=table_id)
        for param in ("order_type", "payment_status"):
            value = self.request.query_params.get(param)
            if value:
                queryset = queryset.filter(**{param: value})
        return self.scope_queryset_to_user(queryset)

    def _table_ids(self, order):
        return set(order.tables.values_list("pk", flat=True))

    def _has_other_open_order(self, table_id, order_id):
        return OrderModel.objects.filter(
            tables__id=table_id,
            order_type=OrderModel.OrderType.DINE_IN,
            payment_status__in=(OrderModel.PaymentStatus.UNPAID, OrderModel.PaymentStatus.PARTIAL),
        ).exclude(pk=order_id).exists()

    def _sync_table_status(self, order, previous_ids=()):
        current_ids = self._table_ids(order)
        TableModel.objects.filter(pk__in=current_ids - set(previous_ids)).update(status=TableModel.TableStatus.OCCUPIED)
        for table_id in set(previous_ids) - current_ids:
            if not self._has_other_open_order(table_id, order.pk):
                TableModel.objects.filter(pk=table_id).update(status=TableModel.TableStatus.AVAILABLE)
        if hasattr(order, "_prefetched_objects_cache"):
            order._prefetched_objects_cache.pop("tables", None)

    @transaction.atomic
    def perform_create(self, serializer):
        check_plan_limit(serializer.validated_data["branch"].business, "sales")
        order = serializer.save()
        self._sync_table_status(order)

    @transaction.atomic
    def perform_update(self, serializer):
        previous_ids = self._table_ids(serializer.instance)
        order = serializer.save()
        self._sync_table_status(order, previous_ids)

    @transaction.atomic
    def perform_destroy(self, instance):
        release_order_loyalty(instance, self.request.user)
        table_ids = self._table_ids(instance)
        sync_order_stock(instance, user=self.request.user, release_all=True)
        pk = instance.pk
        instance.delete()
        for table_id in table_ids:
            if not self._has_other_open_order(table_id, pk):
                TableModel.objects.filter(pk=table_id).update(status=TableModel.TableStatus.AVAILABLE)

    @action(detail=True, methods=("post",), url_path="release-table")
    @transaction.atomic
    def release_table(self, request, *args, **kwargs):
        if not self._user_can_write():
            return Response(
                {"detail": "Only business admins and active branch staff can release tables."},
                status=status.HTTP_403_FORBIDDEN,
            )
        order = self.get_object()
        table_ids = self._table_ids(order)
        if not table_ids:
            return Response({"detail": "This order has no table to release."}, status=status.HTTP_400_BAD_REQUEST)
        if any(self._has_other_open_order(table_id, order.pk) for table_id in table_ids):
            return Response(
                {"detail": "A selected table has another open dine-in order and cannot be released."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        TableModel.objects.filter(pk__in=table_ids).update(status=TableModel.TableStatus.AVAILABLE)
        return Response({
            "success": True,
            "message": "Tables released successfully",
            "data": {
                "order_id": str(order.id),
                "table_ids": sorted(str(pk) for pk in table_ids),
                "table_status": TableModel.TableStatus.AVAILABLE,
            },
        })


    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    @action(detail=True, methods=("get",), url_path="receipt")
    def receipt(self, request, *args, **kwargs):
        return api_response(success=True, message="Receipt retrieved successfully", data=build_receipt(self.get_object(), request))

    @extend_schema(responses={(200, "text/html"): OpenApiResponse(OpenApiTypes.STR, description="Printable receipt page")})
    @action(detail=True, methods=("get",), url_path="receipt/print")
    def receipt_print(self, request, *args, **kwargs):
        return HttpResponse(render_receipt_html(build_receipt(self.get_object(), request)), content_type="text/html; charset=utf-8")

    @extend_schema(request=ReceiptEmailSerializer, responses={200: OpenApiTypes.OBJECT})
    @action(detail=True, methods=("post",), url_path="receipt/email")
    def receipt_email(self, request, *args, **kwargs):
        if not self._user_can_write():
            return Response(
                {"detail": "Only business admins and active branch staff can email receipts."},
                status=status.HTTP_403_FORBIDDEN,
            )
        order = self.get_object()
        serializer = ReceiptEmailSerializer(data=request.data, context={"order": order})
        serializer.is_valid(raise_exception=True)
        recipient = serializer.validated_data["email"]
        try:
            email_receipt(build_receipt(order, request), recipient)
        except Exception:
            logger.exception("Could not email receipt for order %s", order.pk)
            return api_response(success=False, message="The receipt email could not be sent. Try again later.",
                                status_code=status.HTTP_503_SERVICE_UNAVAILABLE)
        return api_response(success=True, message=f"Receipt sent to {recipient}", data={"email": recipient})


class PaymentViewSet(OrderManagementAccessMixin, BaseModelViewSet):
    serializer_class = PaymentSerializer
    filter_backends = (filters.SearchFilter, filters.OrderingFilter)
    search_fields = ("order__order_number", "transaction_reference", "notes")
    ordering_fields = ("amount", "status", "payment_method", "created_at", "updated_at")
    ordering = ("-created_at", "id")

    def get_queryset(self):
        queryset = PaymentModel.objects.select_related("order", "order__branch", "received_by")
        for param, field in (("order_id", "order_id"), ("branch_id", "order__branch_id")):
            value = self.request.query_params.get(param)
            if value:
                queryset = queryset.filter(**{field: serializers.UUIDField().run_validation(value)})
        for param in ("status", "payment_method"):
            value = self.request.query_params.get(param)
            if value:
                queryset = queryset.filter(**{param: value})
        return self.scope_queryset_to_user(queryset, branch_path="order__branch__")

    @transaction.atomic
    def perform_destroy(self, instance):
        order = OrderModel.objects.select_for_update().get(pk=instance.order_id)
        if instance.payment_method == PaymentModel.Method.LOYALTY_POINTS and instance.status == PaymentModel.Status.COMPLETED:
            return_redeemed(instance, self.request.user, note=f"Payment on order {order.order_number} deleted.")
        instance.delete()
        sync_payment_totals(order)


class LoyaltySettingsView(generics.GenericAPIView):
    """The business's loyalty settings. Staff can read them; business admins (and super admins) can change them."""
    permission_classes = (IsAuthenticated,)
    serializer_class = LoyaltySettingsSerializer

    def get_settings(self, request):
        user = request.user
        if user.role == User.Role.SUPER_ADMIN:
            business_id = request.query_params.get("business_id")
            if not business_id:
                raise serializers.ValidationError({"business_id": "Super admins must choose a business_id."})
            business = BusinessModel.objects.filter(pk=serializers.UUIDField().run_validation(business_id)).first()
        else:
            business = business_for_user(user)
        if not business:
            raise NotFound("Your account is not linked to a business.")
        settings, _ = LoyaltySettingsModel.objects.get_or_create(business=business)
        return settings

    def get(self, request, *args, **kwargs):
        return api_response(success=True, message="Data retrieved successfully", data=self.get_serializer(self.get_settings(request)).data)

    def put(self, request, *args, **kwargs):
        return self._save(request, partial=False)

    def patch(self, request, *args, **kwargs):
        return self._save(request, partial=True)

    def _save(self, request, partial):
        if request.user.role not in (User.Role.BUSINESS_ADMIN, User.Role.SUPER_ADMIN):
            return Response({"detail": "Only business admins can change loyalty settings."}, status=status.HTTP_403_FORBIDDEN)
        serializer = self.get_serializer(self.get_settings(request), data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return api_response(success=True, message="Loyalty settings updated", data=serializer.data)

