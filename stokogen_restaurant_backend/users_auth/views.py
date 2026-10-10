from rest_framework import filters, generics, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from core.utils.api_response import api_response
from core.utils.pagination import BasePagination
from core.utils.plan_limits import PLAN_LIMIT_TYPES
from core.utils.viewsets import BaseModelViewSet, BaseReadOnlyViewSet
from users_auth.models import BusinessModel, CouponModel, PlanLimitModel, PlanModel, SubscriptionModel, User
from users_auth.permissions import IsSuperAdmin
from users_auth.serializers import *


class SuperAdminRegisterView(generics.CreateAPIView):
    serializer_class = SuperAdminRegisterSerializer
    permission_classes = (AllowAny,)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(
            {
                "message": "Super admin registered successfully.",
                "user": TokenUserSerializer(user).data,
                "tokens": get_tokens_for_user(user),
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
                "subscription": SubscriptionSerializer(
                    serializer.subscription,
                    context={"request": request},
                ).data
                if serializer.subscription
                else None,
                "tokens": get_tokens_for_user(serializer.user),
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



class MeView(generics.RetrieveAPIView):
    serializer_class = TokenUserSerializer
    permission_classes = (IsAuthenticated,)

    def get_object(self):
        return self.request.user

    def retrieve(self, request, *args, **kwargs):
        return Response({"user": self.get_serializer(self.get_object()).data})


class PlanViewSet(BaseModelViewSet):
    queryset = PlanModel.objects.prefetch_related("limits").order_by("plan_order_id")
    serializer_class = PlanSerializer
    pagination_class = BasePagination

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsAuthenticated()]
        return [IsAuthenticated(), IsSuperAdmin()]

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



class CouponViewSet(BaseModelViewSet):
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
        if self.action == "change_subscription":
            return [IsAuthenticated(), IsSuperAdmin()]
        return super().get_permissions()

    def get_queryset(self):
        user = self.request.user
        queryset = BusinessModel.objects.select_related("owner", "created_by", "plan", "subscription").prefetch_related("plan__limits")
        if user.role == User.Role.SUPER_ADMIN:
            return queryset.order_by("-created_at")
        return queryset.filter(owner=user).order_by("-created_at")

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
            },
            status_code=status.HTTP_200_OK,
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

