from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import filters, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from core.utils.api_response import api_response
from core.utils.pagination import BasePagination
from core.utils.viewsets import BaseModelViewSet
from kitchen_management.models import KitchenTicketItemModel, KitchenTicketModel
from kitchen_management.serializers import (
    KitchenActionSerializer,
    KitchenAssignStaffSerializer,
    KitchenDashboardSerializer,
    KitchenTicketItemSerializer,
    KitchenTicketSerializer,
    assign_ticket_item_staff,
    assign_ticket_staff,
    ticket_dashboard_payload,
    unassign_ticket_item_staff,
    unassign_ticket_staff,
)
from kitchen_management.services import refresh_ticket_status, update_ticket_item_status, update_ticket_status
from order_management.serializers import get_user_business, get_user_staff
from users_auth.models import User


class KitchenAccessMixin:
    permission_classes = (IsAuthenticated,)
    pagination_class = BasePagination
    filter_backends = (filters.SearchFilter, filters.OrderingFilter)

    def _user_can_write(self):
        user = self.request.user
        if user.role == User.Role.SUPER_ADMIN:
            return False
        if user.role == User.Role.BUSINESS_ADMIN:
            return get_user_business(user) is not None
        staff = get_user_staff(user)
        return bool(staff and staff.status == "active" and staff.branch_id)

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


class KitchenTicketViewSet(KitchenAccessMixin, BaseModelViewSet):
    serializer_class = KitchenTicketSerializer
    http_method_names = ("get", "patch", "head", "options", "post")
    search_fields = ("ticket_number", "order__order_number", "notes", "items__item_name")
    ordering_fields = ("ticket_number", "priority", "status", "received_at", "created_at")
    ordering = ("-created_at",)

    def create(self, request, *args, **kwargs):
        return Response({"detail": "Kitchen tickets are created automatically when orders are created."}, status=status.HTTP_405_METHOD_NOT_ALLOWED)

    def get_queryset(self):
        queryset = (
            KitchenTicketModel.objects.select_related("business", "branch", "branch__business", "order")
            .prefetch_related(
                "items", "items__order_item__addons", "items__order_item__modifiers", "items__assignments",
                "items__assignments__staff", "items__status_logs", "assignments", "assignments__staff",
            )
            .distinct()
        )
        for param in ("branch_id", "order_id"):
            value = self.request.query_params.get(param)
            if value:
                queryset = queryset.filter(**{param: serializers.UUIDField().run_validation(value)})
        for param in ("status", "priority"):
            value = self.request.query_params.get(param)
            if value:
                queryset = queryset.filter(**{param: value})
        date = self.request.query_params.get("date")
        if date:
            queryset = queryset.filter(received_at__date=date)
        return self.scope_queryset_to_user(queryset)

    def perform_update(self, serializer):
        serializer.save()

    def _status_action(self, request, status_value):
        if not self._user_can_write():
            return Response({"detail": "Only business admins and active branch staff can update kitchen tickets."}, status=status.HTTP_403_FORBIDDEN)
        serializer = KitchenActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ticket = self.get_object()
        update_ticket_status(ticket, status_value, user=request.user, note=serializer.validated_data.get("note"))
        ticket.refresh_from_db()
        return api_response(success=True, message="Kitchen ticket updated successfully", data=self.get_serializer(ticket).data)

    @action(detail=True, methods=("post",), url_path="accept")
    def accept(self, request, *args, **kwargs):
        return self._status_action(request, KitchenTicketModel.Status.ACCEPTED)

    @action(detail=True, methods=("post",), url_path="start")
    def start(self, request, *args, **kwargs):
        return self._status_action(request, KitchenTicketModel.Status.IN_PROGRESS)

    @action(detail=True, methods=("post",), url_path="mark-ready")
    def mark_ready(self, request, *args, **kwargs):
        return self._status_action(request, KitchenTicketModel.Status.READY)

    @action(detail=True, methods=("post",), url_path="mark-served")
    def mark_served(self, request, *args, **kwargs):
        return self._status_action(request, KitchenTicketModel.Status.SERVED)

    @action(detail=True, methods=("post",), url_path="cancel")
    def cancel(self, request, *args, **kwargs):
        return self._status_action(request, KitchenTicketModel.Status.CANCELLED)

    @action(detail=True, methods=("post",), url_path="assign-staff")
    def assign_staff(self, request, *args, **kwargs):
        if not self._user_can_write():
            return Response({"detail": "Only business admins and active branch staff can assign kitchen staff."}, status=status.HTTP_403_FORBIDDEN)
        ticket = self.get_object()
        serializer = KitchenAssignStaffSerializer(data=request.data, context={"branch": ticket.branch})
        serializer.is_valid(raise_exception=True)
        assign_ticket_staff(ticket, serializer.validated_data["staff"], request.user, serializer.validated_data.get("note"))
        ticket.refresh_from_db()
        return api_response(success=True, message="Kitchen staff assigned successfully", data=self.get_serializer(ticket).data)

    @action(detail=True, methods=("post",), url_path="unassign-staff")
    def unassign_staff(self, request, *args, **kwargs):
        if not self._user_can_write():
            return Response({"detail": "Only business admins and active branch staff can unassign kitchen staff."}, status=status.HTTP_403_FORBIDDEN)
        ticket = self.get_object()
        serializer = KitchenAssignStaffSerializer(data=request.data, context={"branch": ticket.branch})
        serializer.is_valid(raise_exception=True)
        unassign_ticket_staff(ticket, serializer.validated_data["staff"])
        ticket.refresh_from_db()
        return api_response(success=True, message="Kitchen staff unassigned successfully", data=self.get_serializer(ticket).data)


class KitchenTicketItemViewSet(KitchenAccessMixin, BaseModelViewSet):
    serializer_class = KitchenTicketItemSerializer
    http_method_names = ("get", "patch", "head", "options", "post")
    search_fields = ("item_name", "ticket__ticket_number", "ticket__order__order_number")
    ordering_fields = ("item_name", "quantity", "status", "created_at")
    ordering = ("created_at",)

    def create(self, request, *args, **kwargs):
        return Response({"detail": "Kitchen ticket items are created automatically from order items."}, status=status.HTTP_405_METHOD_NOT_ALLOWED)

    def get_queryset(self):
        queryset = (
            KitchenTicketItemModel.objects.select_related("ticket", "ticket__branch", "ticket__branch__business", "order_item")
            .prefetch_related("order_item__addons", "order_item__modifiers", "assignments", "assignments__staff", "status_logs")
        )
        for param, field in (("ticket_id", "ticket_id"), ("branch_id", "ticket__branch_id")):
            value = self.request.query_params.get(param)
            if value:
                queryset = queryset.filter(**{field: serializers.UUIDField().run_validation(value)})
        status_value = self.request.query_params.get("status")
        if status_value:
            queryset = queryset.filter(status=status_value)
        return self.scope_queryset_to_user(queryset, branch_path="ticket__branch__")

    def perform_update(self, serializer):
        item = serializer.save()
        refresh_ticket_status(item.ticket)

    def _status_action(self, request, status_value):
        if not self._user_can_write():
            return Response({"detail": "Only business admins and active branch staff can update kitchen items."}, status=status.HTTP_403_FORBIDDEN)
        serializer = KitchenActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = self.get_object()
        item = update_ticket_item_status(item, status_value, user=request.user, note=serializer.validated_data.get("note"))
        return api_response(success=True, message="Kitchen item updated successfully", data=self.get_serializer(item).data)

    @action(detail=True, methods=("post",), url_path="start")
    def start(self, request, *args, **kwargs):
        return self._status_action(request, KitchenTicketItemModel.Status.PREPARING)

    @action(detail=True, methods=("post",), url_path="mark-ready")
    def mark_ready(self, request, *args, **kwargs):
        return self._status_action(request, KitchenTicketItemModel.Status.READY)

    @action(detail=True, methods=("post",), url_path="mark-served")
    def mark_served(self, request, *args, **kwargs):
        return self._status_action(request, KitchenTicketItemModel.Status.SERVED)

    @action(detail=True, methods=("post",), url_path="cancel")
    def cancel(self, request, *args, **kwargs):
        return self._status_action(request, KitchenTicketItemModel.Status.CANCELLED)

    @action(detail=True, methods=("post",), url_path="assign-staff")
    def assign_staff(self, request, *args, **kwargs):
        if not self._user_can_write():
            return Response({"detail": "Only business admins and active branch staff can assign kitchen staff."}, status=status.HTTP_403_FORBIDDEN)
        item = self.get_object()
        serializer = KitchenAssignStaffSerializer(data=request.data, context={"branch": item.ticket.branch})
        serializer.is_valid(raise_exception=True)
        assign_ticket_item_staff(item, serializer.validated_data["staff"], request.user, serializer.validated_data.get("note"))
        item.refresh_from_db()
        return api_response(success=True, message="Kitchen staff assigned successfully", data=self.get_serializer(item).data)

    @action(detail=True, methods=("post",), url_path="unassign-staff")
    def unassign_staff(self, request, *args, **kwargs):
        if not self._user_can_write():
            return Response({"detail": "Only business admins and active branch staff can unassign kitchen staff."}, status=status.HTTP_403_FORBIDDEN)
        item = self.get_object()
        serializer = KitchenAssignStaffSerializer(data=request.data, context={"branch": item.ticket.branch})
        serializer.is_valid(raise_exception=True)
        unassign_ticket_item_staff(item, serializer.validated_data["staff"])
        item.refresh_from_db()
        return api_response(success=True, message="Kitchen staff unassigned successfully", data=self.get_serializer(item).data)


class KitchenDashboardViewSet(viewsets.ViewSet):
    """Read-only ticket counts; ticket scoping comes from KitchenTicketViewSet."""
    permission_classes = (IsAuthenticated,)

    @extend_schema(parameters=[KitchenDashboardSerializer], responses={200: OpenApiTypes.OBJECT})
    def list(self, request):
        queryset = KitchenTicketViewSet()
        queryset.request = request
        tickets = queryset.scope_queryset_to_user(KitchenTicketModel.objects.select_related("branch", "branch__business"))
        serializer = KitchenDashboardSerializer(data=request.query_params, context={"request": request})
        serializer.is_valid(raise_exception=True)
        branch = serializer.validated_data.get("branch")
        if branch:
            tickets = tickets.filter(branch=branch)
        return api_response(success=True, message="Kitchen dashboard retrieved successfully", data=ticket_dashboard_payload(tickets))
