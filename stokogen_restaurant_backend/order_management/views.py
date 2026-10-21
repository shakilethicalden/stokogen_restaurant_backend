from django.db import transaction
from rest_framework.decorators import action
from rest_framework import filters, serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from branches.models import TableModel
from core.utils.pagination import BasePagination
from core.utils.plan_limits import get_plan_limit
from core.utils.viewsets import BaseModelViewSet
from inventory_purchasing_management.order_stock import sync_order_stock
from order_management.models import CustomerModel, OrderModel, PaymentModel, ReservationModel
from order_management.payments import sync_payment_totals
from order_management.serializers import (
    CustomerSerializer,
    OrderSerializer,
    PaymentSerializer,
    ReservationSerializer,
    get_user_business,
    get_user_staff,
)
from users_auth.models import User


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

    def perform_create(self, serializer):
        branch = serializer.validated_data["branch"]
        business = branch.business
        limit = get_plan_limit(business.plan, "customers")
        if limit is not None and CustomerModel.objects.filter(branch__business=business).count() >= limit:
            raise serializers.ValidationError({"customers": "Customer limit reached for the current plan."})
        serializer.save()


class ReservationViewSet(OrderManagementAccessMixin, BaseModelViewSet):
    serializer_class = ReservationSerializer
    filter_backends = (filters.SearchFilter, filters.OrderingFilter)
    search_fields = ("customer__full_name", "customer__email", "customer__phone", "note", "branch__name", "tables__table_number")
    ordering_fields = ("reservation_date", "reservation_time", "number_of_guests", "status", "source", "created_at", "updated_at")
    ordering = ("reservation_date", "reservation_time", "id")

    def get_queryset(self):
        queryset = (
            ReservationModel.objects.select_related(
                "branch", "branch__business", "branch__branch_manager", "customer", "customer__branch",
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

    def _sync_table_statuses(self, reservation, previous_table_ids=None):
        active_statuses = (ReservationModel.Status.PENDING, ReservationModel.Status.CONFIRMED)
        current_table_ids = set(reservation.tables.values_list("id", flat=True))
        touched_table_ids = set(previous_table_ids or set()) | current_table_ids
        if reservation.status in active_statuses:
            TableModel.objects.filter(id__in=current_table_ids).update(status=TableModel.TableStatus.RESERVED)

        release_ids = []
        for table_id in touched_table_ids - current_table_ids:
            if not ReservationModel.objects.filter(tables__id=table_id, status__in=active_statuses).exclude(pk=reservation.pk).exists():
                release_ids.append(table_id)

        if reservation.status not in active_statuses:
            for table_id in current_table_ids:
                if not ReservationModel.objects.filter(tables__id=table_id, status__in=active_statuses).exclude(pk=reservation.pk).exists():
                    release_ids.append(table_id)

        if release_ids:
            TableModel.objects.filter(id__in=release_ids).update(status=TableModel.TableStatus.AVAILABLE)

    @transaction.atomic
    def perform_create(self, serializer):
        reservation = serializer.save()
        self._sync_table_statuses(reservation)

    @transaction.atomic
    def perform_update(self, serializer):
        previous_table_ids = set(serializer.instance.tables.values_list("id", flat=True))
        reservation = serializer.save()
        self._sync_table_statuses(reservation, previous_table_ids)

    @transaction.atomic
    def perform_destroy(self, instance):
        previous_table_ids = set(instance.tables.values_list("id", flat=True))
        pk = instance.pk
        instance.delete()
        release_ids = []
        active_statuses = (ReservationModel.Status.PENDING, ReservationModel.Status.CONFIRMED)
        for table_id in previous_table_ids:
            if not ReservationModel.objects.filter(tables__id=table_id, status__in=active_statuses).exclude(pk=pk).exists():
                release_ids.append(table_id)
        if release_ids:
            TableModel.objects.filter(id__in=release_ids).update(status=TableModel.TableStatus.AVAILABLE)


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
        order = serializer.save()
        self._sync_table_status(order)

    @transaction.atomic
    def perform_update(self, serializer):
        previous_ids = self._table_ids(serializer.instance)
        order = serializer.save()
        self._sync_table_status(order, previous_ids)

    @transaction.atomic
    def perform_destroy(self, instance):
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
        instance.delete()
        sync_payment_totals(order)

