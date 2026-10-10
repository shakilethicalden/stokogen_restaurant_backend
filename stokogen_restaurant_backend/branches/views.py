from rest_framework import filters, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from branches.models import BranchModel, TableModel
from branches.serializers import BranchSerializer, TableSerializer
from core.utils.pagination import BasePagination
from core.utils.plan_limits import get_plan_limit
from core.utils.viewsets import BaseModelViewSet
from users_auth.models import BusinessModel, User


class BusinessOwnedWriteMixin:
    permission_classes = (IsAuthenticated,)
    pagination_class = BasePagination

    def _get_user_business(self):
        try:
            return self.request.user.business_owner
        except BusinessModel.DoesNotExist:
            return None

    def _user_can_write(self):
        return self.request.user.role == User.Role.BUSINESS_ADMIN and self._get_user_business() is not None

    def create(self, request, *args, **kwargs):
        if not self._user_can_write():
            return Response(
                {"detail": "Only business admins can create this resource."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        if not self._user_can_write():
            return Response(
                {"detail": "Only business admins can update this resource."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        if not self._user_can_write():
            return Response(
                {"detail": "Only business admins can delete this resource."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().destroy(request, *args, **kwargs)


class BranchViewSet(BusinessOwnedWriteMixin, BaseModelViewSet):
    serializer_class = BranchSerializer
    filter_backends = (filters.SearchFilter, filters.OrderingFilter)
    search_fields = ("name", "address", "phone_number", "business__name")
    ordering_fields = ("name", "status", "created_at", "updated_at")
    ordering = ("-created_at",)

    def get_queryset(self):
        user = self.request.user
        queryset = BranchModel.objects.select_related("business", "branch_manager").all()
        if user.role == User.Role.SUPER_ADMIN:
            return queryset.order_by("-created_at")
        if user.role == User.Role.BUSINESS_ADMIN:
            business = self._get_user_business()
            if not business:
                return queryset.none()
            return queryset.filter(business=business).order_by("-created_at")
        return queryset.none()

    def perform_create(self, serializer):
        business = self._get_user_business()
        limit = get_plan_limit(business.plan, "branches")
        if limit is not None and BranchModel.objects.filter(business=business).count() >= limit:
            from rest_framework import serializers

            raise serializers.ValidationError({"branches": "Branch limit reached for the current plan."})
        serializer.save(business=business)


class TableViewSet(BusinessOwnedWriteMixin, BaseModelViewSet):
    serializer_class = TableSerializer
    filter_backends = (filters.SearchFilter, filters.OrderingFilter)
    search_fields = ("table_number", "branch__name", "branch__business__name")
    ordering_fields = ("table_number", "capacity", "status", "created_at", "updated_at")
    ordering = ("-created_at",)

    def get_queryset(self):
        user = self.request.user
        queryset = TableModel.objects.select_related("branch", "branch__business", "branch__branch_manager").all()
        branch_id = self.request.query_params.get("branch_id")
        if branch_id:
            queryset = queryset.filter(branch_id=branch_id)

        if user.role == User.Role.SUPER_ADMIN:
            return queryset.order_by("-created_at")
        if user.role == User.Role.BUSINESS_ADMIN:
            business = self._get_user_business()
            if not business:
                return queryset.none()
            return queryset.filter(branch__business=business).order_by("-created_at")
        return queryset.none()

    def perform_create(self, serializer):
        branch = serializer.validated_data["branch"]
        business = branch.business
        limit = get_plan_limit(business.plan, "tables")
        if limit is not None and TableModel.objects.filter(branch__business=business).count() >= limit:
            from rest_framework import serializers

            raise serializers.ValidationError({"tables": "Table limit reached for the current plan."})
        serializer.save()
