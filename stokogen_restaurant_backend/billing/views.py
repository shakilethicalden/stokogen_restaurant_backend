import base64
import csv
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.template.loader import render_to_string
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import filters, mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from billing import metrics
from billing.emails import send_account_notice, send_announcement_emails, send_invoice_email, send_plan_request_alert
from billing.models import Announcement, AuditLog, Invoice, InvoicePayment, PlatformSettings
from billing.platform import platform_currency, platform_settings, platform_tz, stored_settings
from billing.serializers import (AnnouncementSerializer, AuditLogSerializer, ExtendSerializer, InvoicePaymentSerializer,
                                 InvoiceSerializer, PaymentInputSerializer, PeriodQuerySerializer, PlanRequestSerializer,
                                 PlatformSettingsSerializer, PublicAnnouncementSerializer, ReasonSerializer,
                                 RefundInputSerializer, SuperAdminSerializer)
from billing.services import (activate_plan_request, create_invoice, log_action, record_payment, record_refund,
                              void_invoice)
from core.utils.api_response import api_response
from core.utils.mail import _logo_bytes, send_in_background
from core.utils.pagination import BasePagination
from core.utils.viewsets import BaseModelViewSet, BaseReadOnlyViewSet
from users_auth.account_emails import send_login_details, set_temporary_password
from users_auth.models import BusinessModel, User
from users_auth.permissions import IsBusinessAdmin, IsSuperAdmin
from users_auth.serializers import CouponValidateSerializer
from users_auth.subscription_status import business_for_user

SUPER_ADMIN = (IsAuthenticated, IsSuperAdmin)


def ok(data, message="Data retrieved successfully", status_code=status.HTTP_200_OK):
    return api_response(success=True, message=message, data=data, status_code=status_code)


def _after_commit(func, *args, **kwargs):
    transaction.on_commit(lambda: send_in_background(func, *args, **kwargs))


def _uuid_param(request, name):
    value = request.query_params.get(name)
    return serializers.UUIDField().run_validation(value) if value else None


def _date_bounds(request):
    query = PeriodQuerySerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    return metrics.bounds(query.validated_data["date_from"], query.validated_data["date_to"])


def render_invoice_html(invoice):
    settings_row = platform_settings()
    logo = "data:image/png;base64," + base64.b64encode(_logo_bytes()).decode()
    return render_to_string("billing/invoice.html", {
        "invoice": invoice, "business": invoice.business, "payments": invoice.payments.all().order_by("paid_at"),
        "company": settings_row, "currency": platform_currency(), "logo": logo, "tz": platform_tz(),
    })


def invoice_queryset():
    return Invoice.objects.select_related("business__owner", "plan", "coupon", "created_by").prefetch_related("payments")


# ---------------------------------------------------------------- Super admin: dashboards


class RevenueView(APIView):
    """Income dashboard: money received, MRR, outstanding invoices, renewals, discounts, by plan/method/month."""
    permission_classes = SUPER_ADMIN

    @extend_schema(parameters=[PeriodQuerySerializer], responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        query = PeriodQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        data = query.validated_data
        return ok(metrics.revenue_summary(data["date_from"], data["date_to"], data["months"], data["renewal_days"]))


class RevenueExportView(APIView):
    """Every payment and refund in the period as CSV, for accounting."""
    permission_classes = SUPER_ADMIN

    @extend_schema(parameters=[PeriodQuerySerializer], responses={(200, "text/csv"): OpenApiTypes.STR})
    def get(self, request):
        start, end = _date_bounds(request)
        rows = (InvoicePayment.objects.filter(paid_at__gte=start, paid_at__lt=end)
                .select_related("invoice__business", "invoice__plan", "recorded_by").order_by("paid_at"))
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="stokogen-payments-{start:%Y%m%d}-{end:%Y%m%d}.csv"'
        writer = csv.writer(response)
        writer.writerow(["Date", "Type", "Invoice", "Business", "Plan", "Method", "Reference", "Amount", "Signed amount",
                         "Currency", "Recorded by", "Note"])
        for p in rows:
            signed = -p.amount if p.kind == InvoicePayment.Kind.REFUND else p.amount
            writer.writerow([timezone.localtime(p.paid_at, platform_tz()).strftime("%Y-%m-%d %H:%M"), p.get_kind_display(),
                             p.invoice.number, p.invoice.business.name, p.invoice.plan.name, p.get_method_display(),
                             p.reference, f"{p.amount:.2f}", f"{signed:.2f}", p.invoice.currency,
                             p.recorded_by.email if p.recorded_by else "", p.note])
        return response


class OverviewView(APIView):
    """Customer health: status counts, signups, trial conversion, churn, upgrades/downgrades, at-risk and upsell lists."""
    permission_classes = SUPER_ADMIN

    @extend_schema(parameters=[PeriodQuerySerializer], responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        query = PeriodQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        data = query.validated_data
        return ok(metrics.overview(data["date_from"], data["date_to"], data["months"]))


# ---------------------------------------------------------------- Super admin: invoices and payments


class AdminInvoiceViewSet(BaseReadOnlyViewSet):
    permission_classes = SUPER_ADMIN
    serializer_class = InvoiceSerializer
    pagination_class = BasePagination
    filter_backends = (filters.SearchFilter, filters.OrderingFilter)
    search_fields = ("number", "business__name", "business__owner__email")
    ordering_fields = ("issued_at", "due_date", "total_amount", "number")
    ordering = ("-issued_at",)

    def get_queryset(self):
        queryset = invoice_queryset()
        params = self.request.query_params
        if params.get("status"):
            statuses = [s.strip().upper() for s in params["status"].split(",")]
            invalid = set(statuses) - set(Invoice.Status.values)
            if invalid:
                raise serializers.ValidationError({"status": f"Choose from: {', '.join(Invoice.Status.values)}."})
            queryset = queryset.filter(status__in=statuses)
        if params.get("kind"):
            queryset = queryset.filter(kind=params["kind"].upper())
        business_id = _uuid_param(self.request, "business_id")
        if business_id:
            queryset = queryset.filter(business_id=business_id)
        if params.get("overdue") in ("true", "1"):
            queryset = queryset.filter(status__in=Invoice.OPEN_STATUSES, due_date__lt=timezone.localdate(timezone=platform_tz()))
        if params.get("date_from") or params.get("date_to"):
            start, end = _date_bounds(self.request)
            queryset = queryset.filter(issued_at__gte=start, issued_at__lt=end)
        return queryset

    def _invoice_response(self, invoice, message):
        return ok(InvoiceSerializer(invoice_queryset().get(pk=invoice.pk), context={"request": self.request}).data, message)

    @extend_schema(request=PaymentInputSerializer, responses={201: InvoiceSerializer})
    @action(detail=True, methods=["post"], url_path="payments")
    def record_payment(self, request, pk=None):
        invoice = self.get_object()
        data = PaymentInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        record_payment(invoice, user=request.user, **data.validated_data)
        response = self._invoice_response(invoice, "Payment recorded")
        response.status_code = status.HTTP_201_CREATED
        return response

    @extend_schema(request=RefundInputSerializer, responses={201: InvoiceSerializer})
    @action(detail=True, methods=["post"], url_path="refunds")
    def record_refund(self, request, pk=None):
        invoice = self.get_object()
        data = RefundInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        record_refund(invoice, user=request.user, **data.validated_data)
        response = self._invoice_response(invoice, "Refund recorded")
        response.status_code = status.HTTP_201_CREATED
        return response

    @extend_schema(request=ReasonSerializer, responses={200: InvoiceSerializer})
    @action(detail=True, methods=["post"], url_path="void")
    def void(self, request, pk=None):
        invoice = self.get_object()
        data = ReasonSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        void_invoice(invoice, reason=data.validated_data["reason"], user=request.user)
        return self._invoice_response(invoice, "Invoice voided")

    @extend_schema(request=None, responses={200: OpenApiTypes.OBJECT})
    @action(detail=True, methods=["post"], url_path="send")
    def send(self, request, pk=None):
        invoice = self.get_object()
        if invoice.status not in Invoice.OPEN_STATUSES:
            raise serializers.ValidationError({"invoice": "Only unpaid invoices can be sent."})
        if not (invoice.business.owner and invoice.business.owner.email):
            raise serializers.ValidationError({"invoice": "The business owner has no email address."})
        send_in_background(send_invoice_email, invoice.pk)
        return ok({"sent_to": invoice.business.owner.email}, "Invoice emailed")

    @extend_schema(responses={(200, "text/html"): OpenApiTypes.STR})
    @action(detail=True, methods=["get"], url_path="print")
    def print(self, request, pk=None):
        return HttpResponse(render_invoice_html(self.get_object()), content_type="text/html; charset=utf-8")


class PaymentLedgerViewSet(BaseReadOnlyViewSet):
    """Every payment and refund across the platform."""
    permission_classes = SUPER_ADMIN
    serializer_class = InvoicePaymentSerializer
    pagination_class = BasePagination
    filter_backends = (filters.SearchFilter, filters.OrderingFilter)
    search_fields = ("reference", "invoice__number", "invoice__business__name")
    ordering_fields = ("paid_at", "amount")
    ordering = ("-paid_at",)

    def get_queryset(self):
        queryset = InvoicePayment.objects.select_related("invoice__business__owner", "recorded_by")
        params = self.request.query_params
        for name, field, choices in (("kind", "kind", InvoicePayment.Kind.values), ("method", "method", InvoicePayment.Method.values)):
            if params.get(name):
                value = params[name].upper()
                if value not in choices:
                    raise serializers.ValidationError({name: f"Choose from: {', '.join(choices)}."})
                queryset = queryset.filter(**{field: value})
        business_id = _uuid_param(self.request, "business_id")
        if business_id:
            queryset = queryset.filter(invoice__business_id=business_id)
        if params.get("date_from") or params.get("date_to"):
            start, end = _date_bounds(self.request)
            queryset = queryset.filter(paid_at__gte=start, paid_at__lt=end)
        return queryset


# ---------------------------------------------------------------- Super admin: business control


class AdminBusinessViewSet(viewsets.GenericViewSet):
    permission_classes = SUPER_ADMIN
    queryset = BusinessModel.objects.select_related("owner", "plan", "subscription__plan")

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    @action(detail=True, methods=["get"], url_path="insights")
    def insights(self, request, pk=None):
        return ok(metrics.business_insights(self.get_object()))

    @extend_schema(request=ExtendSerializer, responses={200: OpenApiTypes.OBJECT})
    @action(detail=True, methods=["post"], url_path="extend")
    @transaction.atomic
    def extend(self, request, pk=None):
        """Add free days to the current subscription or trial (e.g. to make up for an outage). No invoice."""
        business = self.get_object()
        data = ExtendSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        days, reason = data.validated_data["days"], data.validated_data["reason"]
        subscription = business.subscription
        if not subscription or not subscription.is_active:
            raise serializers.ValidationError({"business": "This business has no current subscription to extend. Use change-subscription or grant-trial."})
        now = timezone.now()
        old_end = subscription.end_date
        # An ended subscription is extended from now, not from its old end date.
        subscription.end_date = max(old_end or now, now) + timedelta(days=days)
        subscription.save(update_fields=("end_date",))
        BusinessModel.objects.filter(pk=business.pk).update(reminder_sent_on=None)
        log_action(request.user, AuditLog.Action.SUBSCRIPTION_EXTENDED, f"{business.name}: +{days} days ({subscription.plan.name})",
                   business=business, target=subscription, days=days, reason=reason,
                   old_end_date=old_end.isoformat() if old_end else None, new_end_date=subscription.end_date.isoformat())
        _after_commit(send_account_notice, business.pk, "extended", days=days, reason=reason)
        return ok({"subscription_id": str(subscription.pk), "old_end_date": old_end, "end_date": subscription.end_date,
                   "days_added": days}, f"Added {days} days")

    @extend_schema(request=ReasonSerializer, responses={200: OpenApiTypes.OBJECT})
    @action(detail=True, methods=["post"], url_path="suspend")
    @transaction.atomic
    def suspend(self, request, pk=None):
        business = self.get_object()
        data = ReasonSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        if not business.is_active:
            raise serializers.ValidationError({"business": "This business is already suspended."})
        business.is_active = False
        business.suspension_reason = data.validated_data["reason"]
        business.suspended_at = timezone.now()
        business.save(update_fields=("is_active", "suspension_reason", "suspended_at", "updated_at"))
        log_action(request.user, AuditLog.Action.BUSINESS_SUSPENDED, f"{business.name} suspended: {business.suspension_reason}",
                   business=business, target=business, reason=business.suspension_reason)
        _after_commit(send_account_notice, business.pk, "suspended")
        return ok({"id": str(business.pk), "is_active": False, "suspension_reason": business.suspension_reason,
                   "suspended_at": business.suspended_at}, "Business suspended")

    @extend_schema(request=None, responses={200: OpenApiTypes.OBJECT})
    @action(detail=True, methods=["post"], url_path="reactivate")
    @transaction.atomic
    def reactivate(self, request, pk=None):
        business = self.get_object()
        if business.is_active:
            raise serializers.ValidationError({"business": "This business is not suspended."})
        business.is_active = True
        business.suspension_reason = ""
        business.suspended_at = None
        business.save(update_fields=("is_active", "suspension_reason", "suspended_at", "updated_at"))
        log_action(request.user, AuditLog.Action.BUSINESS_REACTIVATED, f"{business.name} reactivated", business=business, target=business)
        _after_commit(send_account_notice, business.pk, "reactivated")
        return ok({"id": str(business.pk), "is_active": True}, "Business reactivated")

    @extend_schema(request=None, responses={200: OpenApiTypes.OBJECT})
    @action(detail=True, methods=["post"], url_path="resend-login")
    @transaction.atomic
    def resend_login(self, request, pk=None):
        """New temporary password for the owner, emailed. Their old password and sessions stop working."""
        business = self.get_object()
        owner = business.owner
        if not owner or not owner.email:
            raise serializers.ValidationError({"business": "This business has no owner with an email address."})
        password = set_temporary_password(owner)
        owner.save(update_fields=("password", "must_change_password", "password_changed_at"))
        send_login_details(owner, password, business.name, "business admin")
        log_action(request.user, AuditLog.Action.LOGIN_DETAILS_RESENT, f"New login details sent to {owner.email}",
                   business=business, target=owner)
        return ok({"sent_to": owner.email}, "Login details sent")


# ---------------------------------------------------------------- Super admin: platform


class PlatformSettingsView(APIView):
    permission_classes = SUPER_ADMIN

    @extend_schema(responses={200: PlatformSettingsSerializer})
    def get(self, request):
        return ok(PlatformSettingsSerializer(stored_settings()).data)

    @extend_schema(request=PlatformSettingsSerializer, responses={200: PlatformSettingsSerializer})
    @transaction.atomic
    def patch(self, request):
        row = PlatformSettings.objects.select_for_update().filter(pk=1).first() or PlatformSettings(pk=1)
        serializer = PlatformSettingsSerializer(row, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        changed = {key: value for key, value in serializer.validated_data.items() if getattr(row, key) != value}
        row = serializer.save(updated_by=request.user)
        if changed:
            log_action(request.user, AuditLog.Action.SETTINGS_UPDATED, f"Platform settings changed: {', '.join(sorted(changed))}",
                       target=row, changes={key: value for key, value in changed.items()})
        return ok(PlatformSettingsSerializer(row).data, "Settings updated")


class AnnouncementViewSet(BaseModelViewSet):
    permission_classes = SUPER_ADMIN
    serializer_class = AnnouncementSerializer
    pagination_class = BasePagination
    filter_backends = (filters.SearchFilter, filters.OrderingFilter)
    search_fields = ("title", "message")
    ordering_fields = ("starts_at", "created_at")
    ordering = ("-starts_at",)
    queryset = Announcement.objects.select_related("created_by").prefetch_related("businesses")

    def perform_create(self, serializer):
        announcement = serializer.save()
        log_action(self.request.user, AuditLog.Action.ANNOUNCEMENT_CREATED, f"Announcement: {announcement.title}", target=announcement)
        if announcement.send_email:
            _after_commit(send_announcement_emails, announcement.pk)

    def perform_update(self, serializer):
        announcement = serializer.save()
        log_action(self.request.user, AuditLog.Action.ANNOUNCEMENT_UPDATED, f"Announcement updated: {announcement.title}",
                   target=announcement)
        # Turning email on later sends it once.
        if announcement.send_email and not announcement.emailed_at:
            _after_commit(send_announcement_emails, announcement.pk)

    def perform_destroy(self, instance):
        log_action(self.request.user, AuditLog.Action.ANNOUNCEMENT_DELETED, f"Announcement deleted: {instance.title}", target=instance)
        instance.delete()


class AuditLogViewSet(BaseReadOnlyViewSet):
    permission_classes = SUPER_ADMIN
    serializer_class = AuditLogSerializer
    pagination_class = BasePagination
    filter_backends = (filters.SearchFilter, filters.OrderingFilter)
    search_fields = ("summary", "actor_email", "business__name")
    ordering_fields = ("created_at",)
    ordering = ("-created_at",)

    def get_queryset(self):
        queryset = AuditLog.objects.select_related("business__owner")
        params = self.request.query_params
        if params.get("action"):
            queryset = queryset.filter(action__in=[a.strip().upper() for a in params["action"].split(",")])
        business_id = _uuid_param(self.request, "business_id")
        if business_id:
            queryset = queryset.filter(business_id=business_id)
        if params.get("date_from") or params.get("date_to"):
            start, end = _date_bounds(self.request)
            queryset = queryset.filter(created_at__gte=start, created_at__lt=end)
        return queryset

    @action(detail=False, methods=["get"], url_path="actions")
    def actions(self, request):
        return ok([{"code": code, "label": label} for code, label in AuditLog.Action.choices])


class SuperAdminViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    permission_classes = SUPER_ADMIN
    serializer_class = SuperAdminSerializer
    pagination_class = BasePagination
    queryset = User.objects.filter(role=User.Role.SUPER_ADMIN).order_by("email")

    def _set_active(self, request, active):
        user = self.get_object()
        if user.is_active == active:
            raise serializers.ValidationError({"detail": f"This super admin is already {'active' if active else 'deactivated'}."})
        if not active:
            if user.pk == request.user.pk:
                raise serializers.ValidationError({"detail": "You cannot deactivate your own account."})
            if not self.get_queryset().filter(is_active=True).exclude(pk=user.pk).exists():
                raise serializers.ValidationError({"detail": "At least one super admin must stay active."})
        user.is_active = active
        user.save(update_fields=("is_active",))
        action_code = AuditLog.Action.SUPER_ADMIN_REACTIVATED if active else AuditLog.Action.SUPER_ADMIN_DEACTIVATED
        log_action(request.user, action_code, f"Super admin {user.email} {'reactivated' if active else 'deactivated'}", target=user)
        return ok(SuperAdminSerializer(user).data, "Super admin reactivated" if active else "Super admin deactivated")

    @extend_schema(request=None, responses={200: SuperAdminSerializer})
    @action(detail=True, methods=["post"], url_path="deactivate")
    def deactivate(self, request, pk=None):
        return self._set_active(request, False)

    @extend_schema(request=None, responses={200: SuperAdminSerializer})
    @action(detail=True, methods=["post"], url_path="reactivate")
    def reactivate(self, request, pk=None):
        return self._set_active(request, True)


# ---------------------------------------------------------------- Business side


class BusinessBillingMixin:
    permission_classes = (IsAuthenticated, IsBusinessAdmin)

    def business(self):
        business = business_for_user(self.request.user)
        if not business:
            raise serializers.ValidationError({"detail": "Your account is not linked to a business."})
        return business


class MyInvoiceViewSet(BusinessBillingMixin, BaseReadOnlyViewSet):
    """The business admin's own invoices."""
    serializer_class = InvoiceSerializer
    pagination_class = BasePagination
    filter_backends = (filters.OrderingFilter,)
    ordering = ("-issued_at",)

    def get_queryset(self):
        queryset = invoice_queryset().filter(business=self.business())
        if self.request.query_params.get("status"):
            queryset = queryset.filter(status__in=[s.strip().upper() for s in self.request.query_params["status"].split(",")])
        return queryset

    @extend_schema(request=None, responses={200: InvoiceSerializer})
    @action(detail=True, methods=["post"], url_path="cancel")
    def cancel(self, request, pk=None):
        """Cancel an unpaid plan request. Subscription invoices can only be voided by a super admin."""
        invoice = self.get_object()
        if invoice.kind != Invoice.Kind.PLAN_REQUEST:
            raise serializers.ValidationError({"invoice": "Only plan requests can be cancelled. Contact support about this invoice."})
        void_invoice(invoice, reason="Cancelled by the business.", user=request.user, action=AuditLog.Action.PLAN_REQUEST_CANCELLED)
        return ok(InvoiceSerializer(invoice_queryset().get(pk=invoice.pk)).data, "Plan request cancelled")

    @extend_schema(responses={(200, "text/html"): OpenApiTypes.STR})
    @action(detail=True, methods=["get"], url_path="print")
    def print(self, request, pk=None):
        return HttpResponse(render_invoice_html(self.get_object()), content_type="text/html; charset=utf-8")


class PlanRequestView(BusinessBillingMixin, APIView):
    """A business asks for a plan (new, renewal, upgrade or downgrade). It starts once the invoice is paid."""

    @extend_schema(request=PlanRequestSerializer, responses={201: InvoiceSerializer})
    @transaction.atomic
    def post(self, request):
        business = BusinessModel.objects.select_for_update().get(pk=self.business().pk)
        serializer = PlanRequestSerializer(data=request.data, context={"business": business})
        serializer.is_valid(raise_exception=True)
        plan, coupon = serializer.validated_data["plan"], serializer.validated_data["coupon"]
        invoice = create_invoice(business=business, plan=plan, coupon=coupon, kind=Invoice.Kind.PLAN_REQUEST, created_by=request.user)
        log_action(request.user, AuditLog.Action.PLAN_REQUESTED, f"{business.name} requested {plan.name} ({invoice.number})",
                   business=business, target=invoice, plan=plan.name, total=invoice.total_amount)
        if invoice.status == Invoice.Status.PAID:
            # Nothing to pay (100% coupon): start it now.
            activate_plan_request(invoice)
        else:
            _after_commit(send_invoice_email, invoice.pk)
            _after_commit(send_plan_request_alert, invoice.pk)
        return ok(InvoiceSerializer(invoice_queryset().get(pk=invoice.pk)).data, "Plan requested", status.HTTP_201_CREATED)


class CouponCheckView(BusinessBillingMixin, APIView):
    """Preview a coupon's discount before requesting a plan. Shows only what the business needs to see."""

    @extend_schema(request=CouponValidateSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request):
        from users_auth.serializers import reject_trial_plan

        self.business()
        serializer = CouponValidateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        coupon, plan = serializer.validated_data["coupon"], serializer.validated_data["plan"]
        reject_trial_plan(plan)
        return ok({
            "coupon": {"code": coupon.code, "description": coupon.description, "discount_type": coupon.discount_type,
                       "discount_value": f"{coupon.discount_value:.2f}", "valid_until": coupon.valid_until},
            "plan": {"id": str(plan.pk), "name": plan.name, "billing_cycle": plan.billing_cycle, "price": f"{plan.price:.2f}"},
            "currency": platform_currency(),
            "discount_amount": f"{serializer.validated_data['discount_amount']:.2f}",
            "final_price": f"{serializer.validated_data['final_price']:.2f}",
        }, "Coupon is valid for this plan")


class PaymentInfoView(BusinessBillingMixin, APIView):
    """How to pay Stokogen: company details, payment instructions and currency."""

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        row = platform_settings()
        return ok({"currency": platform_currency(), "company_name": row.company_name, "company_address": row.company_address,
                   "company_email": row.company_email, "company_phone": row.company_phone, "tax_id": row.tax_id,
                   "payment_instructions": row.payment_instructions, "invoice_due_days": row.invoice_due_days})


class LiveAnnouncementView(APIView):
    """Announcements live now for the signed-in user's business. Super admins see every live one."""
    permission_classes = (IsAuthenticated,)

    @extend_schema(responses={200: PublicAnnouncementSerializer(many=True)})
    def get(self, request):
        now = timezone.now()
        queryset = Announcement.objects.filter(starts_at__lte=now).filter(Q(ends_at__isnull=True) | Q(ends_at__gt=now))
        if request.user.role != User.Role.SUPER_ADMIN:
            business = business_for_user(request.user)
            audience = Q(audience=Announcement.Audience.ALL)
            if business:
                audience |= Q(audience=Announcement.Audience.SELECTED, businesses=business)
            queryset = queryset.filter(audience).distinct() if business else queryset.none()
        return ok(PublicAnnouncementSerializer(queryset.order_by("-starts_at"), many=True).data)
