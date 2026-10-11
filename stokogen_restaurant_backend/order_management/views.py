from django.db import transaction
from rest_framework import filters, serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from branches.models import TableModel
from core.utils.pagination import BasePagination
from core.utils.plan_limits import get_plan_limit
from core.utils.viewsets import BaseModelViewSet
from order_management.models import CustomerModel, ReservationModel
from order_management.serializers import CustomerSerializer, ReservationSerializer, get_user_business, get_user_staff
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
