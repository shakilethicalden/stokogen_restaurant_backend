from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import filters, generics, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from core.utils.api_response import api_response
from core.utils.pagination import BasePagination
from core.utils.plan_limits import PLAN_LIMIT_TYPES, plan_usage_summary
from core.utils.currencies import currency_list
from core.utils.timezones import time_zone_names
from users_auth.subscription_status import STATUSES as SUBSCRIPTION_STATUSES, business_for_user, subscription_status_q
from core.utils.viewsets import BaseModelViewSet, BaseReadOnlyViewSet
from users_auth.models import BusinessModel, CouponModel, PlanLimitModel, PlanModel, SubscriptionModel, User
from users_auth.permissions import IsSuperAdmin
from users_auth.serializers import *
from billing.models import AuditLog
from billing.services import log_action


def invoice_data(invoice, request):
    from billing.serializers import InvoiceSerializer

    return InvoiceSerializer(invoice, context={"request": request}).data if invoice else None


class AuditedViewSetMixin:
    """Logs create/update/delete of plans and coupons. Set audit_actions = (created, updated, deleted)."""
    audit_actions = ()
    audit_label = "name"

    def _audit(self, action_code, instance, verb, pk=None):
        label = getattr(instance, self.audit_label, None) or str(pk or instance.pk)
        log_action(self.request.user, action_code, f"{instance.__class__.__name__.replace('Model', '')} {label} {verb}",
                   target_type=instance.__class__.__name__, target_id=str(pk or instance.pk))

    def perform_create(self, serializer):
        self._audit(self.audit_actions[0], serializer.save(), "created")

    def perform_update(self, serializer):
        self._audit(self.audit_actions[1], serializer.save(), "updated")

    def perform_destroy(self, instance):
        pk = instance.pk
        # Logged only once the delete succeeded (a plan with invoices or businesses cannot be deleted).
        instance.delete()
        self._audit(self.audit_actions[2], instance, "deleted", pk=pk)


class SuperAdminRegisterView(generics.CreateAPIView):
    """Only an existing super admin can add another. Create the first one with createsuperuser or create_superuser.py."""
    serializer_class = SuperAdminRegisterSerializer
    permission_classes = (IsAuthenticated, IsSuperAdmin)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        log_action(request.user, AuditLog.Action.SUPER_ADMIN_CREATED, f"Super admin {user.email} created", target=user)
        return Response(
            {
                "message": "Super admin registered successfully.",
                "user": TokenUserSerializer(user).data,
            },
            status=status.HTTP_201_CREATED,
        )


class BusinessAdminRegisterView(generics.CreateAPIView):
    serializer_class = BusinessAdminRegisterSerializer
    permission_classes = (AllowAny,)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        business = serializer.save()
        return Response(
            {
                "message": "Business admin registered successfully.",
                "user": TokenUserSerializer(serializer.user).data,
                "business": BusinessSerializer(business, context={"request": request}).data,
            },
            status=status.HTTP_201_CREATED,
        )


class LoginView(generics.GenericAPIView):
    serializer_class = LoginSerializer
    permission_classes = (AllowAny,)

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        return Response(
            {
                "message": "Login successful.",
                "user": TokenUserSerializer(user).data,
                "tokens": get_tokens_for_user(user),
            }
        )



class LogoutView(generics.GenericAPIView):
    serializer_class = LogoutSerializer
    permission_classes = (IsAuthenticated,)

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({"message": "Logged out successfully."})


class OTPVerifyMixin:
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = "password_otp_verify"

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        token = serializer.save()
        return Response({
            "message": "OTP verified. Use the verification token to set a new password.",
            "verification_token": token,
        })


class ChangePasswordOTPRequestView(generics.GenericAPIView):
    serializer_class = ChangePasswordOTPRequestSerializer
    permission_classes = (IsAuthenticated,)
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = "password_otp"

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({"message": "An OTP has been sent to your email."})


class ChangePasswordOTPVerifyView(OTPVerifyMixin, generics.GenericAPIView):
    serializer_class = ChangePasswordOTPVerifySerializer
    permission_classes = (IsAuthenticated,)


class ChangePasswordView(generics.GenericAPIView):
    serializer_class = ChangePasswordSerializer
    permission_classes = (IsAuthenticated,)

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(
            {
                "message": "Password changed successfully. Other sessions have been signed out.",
                "user": TokenUserSerializer(user).data,
                "tokens": get_tokens_for_user(user),
            }
        )


class PasswordResetRequestView(generics.GenericAPIView):
    serializer_class = PasswordResetRequestSerializer
    permission_classes = (AllowAny,)
    authentication_classes = ()
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = "password_otp"

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        # Same reply whether or not the email exists, so accounts cannot be discovered.
        return Response({"message": "If an account exists for this email, an OTP has been sent."})


class PasswordResetOTPVerifyView(OTPVerifyMixin, generics.GenericAPIView):
    serializer_class = PasswordResetOTPVerifySerializer
    permission_classes = (AllowAny,)
    authentication_classes = ()


class PasswordResetConfirmView(generics.GenericAPIView):
    serializer_class = PasswordResetConfirmSerializer
    permission_classes = (AllowAny,)
    authentication_classes = ()

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({"message": "Password has been reset. Please log in with your new password."})


class TimeZoneListView(generics.GenericAPIView):
    """IANA time zone names for business and branch forms."""
    permission_classes = (AllowAny,)
    authentication_classes = ()

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request, *args, **kwargs):
        return api_response(success=True, message="Time zones retrieved successfully", data=time_zone_names())


class CurrencyListView(generics.GenericAPIView):
    """ISO 4217 currencies for business forms."""
    permission_classes = (AllowAny,)
    authentication_classes = ()

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request, *args, **kwargs):
        return api_response(success=True, message="Currencies retrieved successfully", data=currency_list())


class MeView(generics.RetrieveAPIView):
    serializer_class = TokenUserSerializer
    permission_classes = (IsAuthenticated,)

    def get_object(self):
        return self.request.user

    def retrieve(self, request, *args, **kwargs):
        return Response({"user": self.get_serializer(self.get_object()).data})


class PlanViewSet(AuditedViewSetMixin, BaseModelViewSet):
    audit_actions = (AuditLog.Action.PLAN_CREATED, AuditLog.Action.PLAN_UPDATED, AuditLog.Action.PLAN_DELETED)
    queryset = PlanModel.objects.prefetch_related("limits").order_by("plan_order_id")
    serializer_class = PlanSerializer
    pagination_class = BasePagination

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsAuthenticated()]
        return [IsAuthenticated(), IsSuperAdmin()]

    def get_queryset(self):
        queryset = super().get_queryset()
        # Only super admins see the Trail plan in the list; it can't be bought, only granted as a trial.
        # Retrieve stays open so a business on a trial can still load its own plan.
        if self.action == "list" and self.request.user.role != User.Role.SUPER_ADMIN:
            queryset = queryset.exclude(name=PlanModel.PlanType.FREE_TIER)
        return queryset

    @action(detail=False, methods=["get"], url_path="types")
    def types(self, request):
        return Response(
            [
                {"code": code, "label": label}
                for code, label in PlanModel.PlanType.choices
            ]
        )


class PlanLimitViewSet(BaseModelViewSet):
    queryset = PlanLimitModel.objects.select_related("plan").all()
    serializer_class = PlanLimitSerializer
    permission_classes = (IsAuthenticated, IsSuperAdmin)
    pagination_class = BasePagination
    filter_backends = (filters.SearchFilter, filters.OrderingFilter)
    search_fields = ("code", "label", "plan__name")
    ordering_fields = ("code", "label", "limit_value", "created_at", "updated_at")
    ordering = ("plan__plan_order_id", "code")

    def get_queryset(self):
        queryset = super().get_queryset()
        plan_id = self.request.query_params.get("plan_id")
        if plan_id:
            queryset = queryset.filter(plan_id=plan_id)
        return queryset

    @action(detail=False, methods=["get"], url_path="types")
    def types(self, request):
        return Response(
            [
                {"code": code, "label": label}
                for code, label in PLAN_LIMIT_TYPES
            ]
        )



class CouponViewSet(AuditedViewSetMixin, BaseModelViewSet):
    audit_actions = (AuditLog.Action.COUPON_CREATED, AuditLog.Action.COUPON_UPDATED, AuditLog.Action.COUPON_DELETED)
    audit_label = "code"
    queryset = CouponModel.objects.prefetch_related("plans").select_related("created_by")
    serializer_class = CouponSerializer
    permission_classes = (IsAuthenticated, IsSuperAdmin)
    pagination_class = BasePagination
    filter_backends = (filters.SearchFilter, filters.OrderingFilter)
    search_fields = ("code", "description", "plans__name")
    ordering_fields = ("code", "discount_type", "discount_value", "used_count", "created_at", "updated_at")
    ordering = ("-created_at",)

    @action(detail=False, methods=["post"], url_path="validate")
    def validate_coupon(self, request):
        serializer = CouponValidateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        coupon = serializer.validated_data["coupon"]
        plan = serializer.validated_data["plan"]
        return api_response(
            success=True,
            message="Coupon validated successfully",
            data={
                "coupon": CouponSerializer(coupon, context={"request": request}).data,
                "plan": PlanSerializer(plan).data,
                "discount_amount": str(serializer.validated_data["discount_amount"]),
                "final_price": str(serializer.validated_data["final_price"]),
            },
            status_code=status.HTTP_200_OK,
        )


class BusinessViewSet(BaseReadOnlyViewSet):
    serializer_class = BusinessSerializer
    permission_classes = (IsAuthenticated,)
    pagination_class = BasePagination

    def get_permissions(self):
        if self.action in ("change_subscription", "grant_trial"):
            return [IsAuthenticated(), IsSuperAdmin()]
        return super().get_permissions()

    def _can_edit(self):
        return self.request.user.role in (User.Role.SUPER_ADMIN, User.Role.BUSINESS_ADMIN)

    def _save_profile(self, request, business, partial):
        serializer = BusinessUpdateSerializer(business, data=request.data, partial=partial, context={"request": request})
        serializer.is_valid(raise_exception=True)
        was_active = business.is_active
        business = serializer.save()
        if business.is_active != was_active:
            # Suspending through the profile has no reason; POST /api/admin/businesses/{id}/suspend/ records one.
            business.suspended_at = None if business.is_active else timezone.now()
            business.suspension_reason = ""
            business.save(update_fields=("suspended_at", "suspension_reason"))
            code = AuditLog.Action.BUSINESS_REACTIVATED if business.is_active else AuditLog.Action.BUSINESS_SUSPENDED
            log_action(request.user, code, f"{business.name} {'reactivated' if business.is_active else 'suspended'}",
                       business=business, target=business)
        return api_response(
            success=True, message="Business updated successfully",
            data=BusinessSerializer(business, context={"request": request}).data,
        )

    @extend_schema(request=BusinessUpdateSerializer, responses={200: BusinessSerializer})
    def update(self, request, *args, **kwargs):
        if not self._can_edit():
            return Response({"detail": "Only business admins can edit the business."}, status=status.HTTP_403_FORBIDDEN)
        return self._save_profile(request, self.get_object(), partial=kwargs.get("partial", False))

    @extend_schema(request=BusinessUpdateSerializer, responses={200: BusinessSerializer})
    def partial_update(self, request, *args, **kwargs):
        return self.update(request, *args, partial=True, **kwargs)

    @extend_schema(methods=["GET"], responses={200: BusinessSerializer})
    @extend_schema(methods=["PUT", "PATCH"], request=BusinessUpdateSerializer, responses={200: BusinessSerializer})
    @action(detail=False, methods=["get", "put", "patch"], url_path="me")
    def me(self, request):
        """The signed-in user's business. Staff can read it; only its business admin can edit it."""
        business = business_for_user(request.user)
        if not business:
            return Response({"detail": "Your account is not linked to a business."}, status=status.HTTP_404_NOT_FOUND)
        if request.method == "GET":
            return api_response(success=True, message="Data retrieved successfully",
                                data=BusinessSerializer(business, context={"request": request}).data)
        if request.user.role != User.Role.BUSINESS_ADMIN:
            return Response({"detail": "Only business admins can edit the business."}, status=status.HTTP_403_FORBIDDEN)
        return self._save_profile(request, business, partial=request.method == "PATCH")

    def get_queryset(self):
        user = self.request.user
        queryset = BusinessModel.objects.select_related("owner", "created_by", "plan", "subscription", "subscription__plan").prefetch_related("plan__limits")
        if user.role == User.Role.SUPER_ADMIN:
            subscription_status = self.request.query_params.get("subscription_status")
            if subscription_status:
                if subscription_status not in SUBSCRIPTION_STATUSES:
                    raise serializers.ValidationError({"subscription_status": f"Choose one of: {', '.join(SUBSCRIPTION_STATUSES)}."})
                queryset = queryset.filter(subscription_status_q(subscription_status))
            return queryset.order_by("-created_at")
        return queryset.filter(owner=user).order_by("-created_at")

    @extend_schema(request=BusinessSubscriptionChangeSerializer, responses={200: OpenApiTypes.OBJECT})
    @action(detail=True, methods=["post"], url_path="change-subscription")
    def change_subscription(self, request, pk=None):
        business = self.get_object()
        serializer = BusinessSubscriptionChangeSerializer(
            data=request.data,
            context={"request": request, "business": business},
        )
        serializer.is_valid(raise_exception=True)
        business = serializer.save()
        return api_response(
            success=True,
            message="Business subscription changed successfully",
            data={
                "business": BusinessSerializer(business, context={"request": request}).data,
                "previous_subscription": SubscriptionSerializer(
                    serializer.previous_subscription,
                    context={"request": request},
                ).data
                if serializer.previous_subscription
                else None,
                "new_subscription": SubscriptionSerializer(
                    serializer.subscription,
                    context={"request": request},
                ).data,
                "over_limit_usages": serializer.over_limit_usages,
                "invoice": invoice_data(serializer.invoice, request),
            },
            status_code=status.HTTP_200_OK,
        )


    @extend_schema(request=BusinessTrialGrantSerializer, responses={200: OpenApiTypes.OBJECT})
    @action(detail=True, methods=["post"], url_path="grant-trial")
    def grant_trial(self, request, pk=None):
        business = self.get_object()
        serializer = BusinessTrialGrantSerializer(data=request.data, context={"request": request, "business": business})
        serializer.is_valid(raise_exception=True)
        business = serializer.save()
        return api_response(
            success=True,
            message=f"Free trial granted until {serializer.subscription.end_date:%Y-%m-%d}",
            data={
                "business": BusinessSerializer(business, context={"request": request}).data,
                "previous_subscription": SubscriptionSerializer(serializer.previous_subscription, context={"request": request}).data
                if serializer.previous_subscription else None,
                "trial": SubscriptionSerializer(serializer.subscription, context={"request": request}).data,
            },
        )

class SubscriptionViewSet(BaseReadOnlyViewSet):
    serializer_class = SubscriptionSerializer
    permission_classes = (IsAuthenticated,)
    pagination_class = BasePagination

    def get_queryset(self):
        user = self.request.user
        queryset = SubscriptionModel.objects.select_related("user", "plan", "coupon").prefetch_related("plan__limits")
        if user.role == User.Role.SUPER_ADMIN:
            return queryset.order_by("-start_date")
        return queryset.filter(user=user).order_by("-start_date")

    @action(detail=False, methods=["get"], url_path="current")
    def current(self, request):
        subscription = (
            self.get_queryset()
            .filter(is_active=True)
            .order_by("-start_date")
            .first()
        )
        if not subscription:
            return Response({"detail": "No active subscription found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(self.get_serializer(subscription).data)

    @action(detail=False, methods=["get"], url_path="usage")
    def usage(self, request):
        """Plan limits with current usage, so the client can warn before a limit is reached."""
        user = request.user
        if user.role == User.Role.SUPER_ADMIN:
            business_id = request.query_params.get("business_id")
            if not business_id:
                return Response({"business_id": ["This field is required for super admins."]}, status=status.HTTP_400_BAD_REQUEST)
            business = BusinessModel.objects.select_related("plan").filter(pk=serializers.UUIDField().run_validation(business_id)).first()
        elif user.role == User.Role.BUSINESS_ADMIN:
            business = BusinessModel.objects.select_related("plan").filter(owner=user).first()
        else:
            return Response({"detail": "Only business admins can view plan usage."}, status=status.HTTP_403_FORBIDDEN)
        if not business:
            return Response({"detail": "Business not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response({
            "business_id": str(business.pk),
            "plan": {"id": str(business.plan.pk), "name": business.plan.name} if business.plan else None,
            "limits": plan_usage_summary(business),
        })

    @action(detail=False, methods=["get"], url_path="billing-history")
    def billing_history(self, request):
        user = request.user
        if user.role not in (User.Role.SUPER_ADMIN, User.Role.BUSINESS_ADMIN):
            return Response({"detail": "You do not have permission to view billing history."}, status=status.HTTP_403_FORBIDDEN)

        queryset = BusinessModel.objects.select_related("owner", "plan").prefetch_related(
            "owner__subscriptions",
            "owner__subscriptions__plan",
            "owner__subscriptions__coupon",
        )

        if user.role == User.Role.SUPER_ADMIN:
            business_id = request.query_params.get("business_id")
            if business_id:
                queryset = queryset.filter(id=business_id)
            else:
                queryset = queryset.order_by("name")
        else:
            queryset = queryset.filter(owner=user)

        serializer = BusinessSubscriptionBillingHistorySerializer(
            queryset,
            many=True,
            context={"request": request},
        )
        return api_response(
            success=True,
            message="Subscription billing history retrieved successfully",
            data=serializer.data,
            status_code=status.HTTP_200_OK,
        )

