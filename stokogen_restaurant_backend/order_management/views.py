from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.decorators import action
from rest_framework import filters, generics, serializers, status
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework.response import Response

from branches.models import TableModel
from core.access import ORDERS, RoleAccess, has_role_access, scope_to_user
from core.utils.api_response import api_response
from core.utils.pagination import BasePagination
from core.utils.plan_limits import check_plan_limit
from core.utils.viewsets import BaseModelViewSet
from inventory_purchasing_management.order_stock import sync_order_stock
from kitchen_management.services import unserved_ticket, unserved_ticket_message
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
from order_management.receipts import build_receipt, email_receipt, public_invoice, render_receipt_html, share_url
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
    SplitPaymentSerializer,
)
from users_auth.models import BusinessModel, User
from users_auth.subscription_status import business_for_user


class OrderManagementAccessMixin:
    """Customers, reservations, orders and payments: business admins, managers and cashiers of the branch."""
    permission_classes = (IsAuthenticated, RoleAccess)
    pagination_class = BasePagination
    read_roles = ORDERS
    write_roles = ORDERS

    def _user_can_write(self):
        return has_role_access(self.request.user, self.write_roles)

    def scope_queryset_to_user(self, queryset, branch_path="branch__"):
        return scope_to_user(queryset, self.request.user, branch_path)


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
        ticket = unserved_ticket(order=order)
        if ticket:
            return Response({"detail": unserved_ticket_message(ticket)}, status=status.HTTP_400_BAD_REQUEST)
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

    @extend_schema(request=None, responses={200: OpenApiTypes.OBJECT})
    @action(detail=True, methods=("post",), url_path="share-token/rotate")
    def rotate_share_token(self, request, *args, **kwargs):
        """New public invoice link; the old one stops working at once (e.g. it was sent to the wrong number)."""
        if not self._user_can_write():
            return Response({"detail": "Only business admins and active branch staff can change invoice links."},
                            status=status.HTTP_403_FORBIDDEN)
        order = self.get_object()
        order.new_share_token()
        order.save(update_fields=("share_token", "share_token_created_at", "updated_at"))
        return api_response(success=True, message="Invoice link replaced",
                            data={"share_token": order.share_token, "share_url": share_url(order)})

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
        # Sent in the background; SMTP failures are logged rather than returned.
        email_receipt(build_receipt(order, request), recipient)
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

    @extend_schema(request=SplitPaymentSerializer, responses={201: OpenApiTypes.OBJECT})
    @action(detail=False, methods=("post",), url_path="split")
    @transaction.atomic
    def split(self, request, *args, **kwargs):
        """Pay one order with points and money at once; an error in either part saves neither."""
        split = SplitPaymentSerializer(data=request.data)
        split.is_valid(raise_exception=True)
        data = split.validated_data
        context = self.get_serializer_context()
        points = PaymentSerializer(data={
            "order_id": data["order_id"], "payment_method": PaymentModel.Method.LOYALTY_POINTS,
            "loyalty_points": data["loyalty_points"],
        }, context=context)
        points.is_valid(raise_exception=True)
        order = points.save().order
        amount = data.get("amount") or order.payable_amount - order.paid_amount
        if amount <= 0:
            raise serializers.ValidationError({"amount": "The points already pay the whole order; use a points payment alone."})
        money = PaymentSerializer(data={
            "order_id": data["order_id"], "payment_method": data["payment_method"], "amount": amount,
            "transaction_reference": data["transaction_reference"], "notes": data["notes"],
        }, context=context)
        money.is_valid(raise_exception=True)
        order = money.save().order
        return api_response(success=True, message="Payment completed", status_code=status.HTTP_201_CREATED, data={
            "payments": [points.data, money.data],
            "order": {"id": str(order.pk), "order_number": order.order_number, "payable_amount": str(order.payable_amount),
                      "paid_amount": str(order.paid_amount), "payment_status": order.payment_status},
        })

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
        if request.user.role != User.Role.SUPER_ADMIN and not has_role_access(request.user, ORDERS):
            return Response({"detail": "Your role does not have access to this."}, status=status.HTTP_403_FORBIDDEN)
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



class PublicOrderInvoiceView(APIView):
    """An order's invoice for the guest, by its share token. No login; only invoice data, never staff details."""
    authentication_classes = ()
    permission_classes = (AllowAny,)
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = "public_invoice"

    @extend_schema(auth=[], responses={200: OpenApiTypes.OBJECT, 404: OpenApiTypes.OBJECT})
    def get(self, request, share_token):
        order = (
            OrderModel.objects.select_related("branch__business", "customer", "offer")
            .prefetch_related("tables", "items__addons", "items__modifiers", "payments")
            .filter(share_token=share_token).first()
        )
        days = settings.PUBLIC_INVOICE_LINK_DAYS
        expired = bool(order and days and order.share_token_created_at
                       and order.share_token_created_at + timedelta(days=days) < timezone.now())
        if not order or expired:
            # The same answer for unknown, rotated and expired links, so tokens cannot be probed.
            raise NotFound("This invoice link is not valid.")
        return api_response(success=True, message="Invoice retrieved successfully", data=public_invoice(order, request))
