from django.db import transaction
from rest_framework import filters, serializers
from rest_framework.permissions import IsAuthenticated

from core.utils.pagination import BasePagination
from core.utils.plan_limits import get_plan_limit
from core.utils.viewsets import BaseModelViewSet
from employee_management.models import StaffModel
from employee_management.permissions import StaffPermission
from employee_management.serializers import StaffSerializer
from users_auth.models import BusinessModel, User


class StaffViewSet(BaseModelViewSet):
    serializer_class = StaffSerializer
    permission_classes = (IsAuthenticated, StaffPermission)
    pagination_class = BasePagination
    filter_backends = (filters.SearchFilter, filters.OrderingFilter)
    search_fields = ("full_name", "email", "phone", "branch__name")
    ordering_fields = ("full_name", "join_date", "role", "status", "created_at", "updated_at")
    ordering = ("full_name", "id")

    def get_queryset(self):
        user = self.request.user
        queryset = StaffModel.objects.select_related("business", "branch", "user")
        if user.role == User.Role.BUSINESS_ADMIN:
            queryset = queryset.filter(business__owner=user)
        elif user.role == User.Role.MANAGER:
            queryset = queryset.filter(
                branch__branch_manager__user=user, branch__branch_manager__role="MANAGER",
                branch__branch_manager__status="active",
            )
        elif user.role != User.Role.SUPER_ADMIN:
            return queryset.none()
        for field in ("branch_id", "business_id"):
            value = self.request.query_params.get(field)
            if value:
                value = serializers.UUIDField().run_validation(value)
                queryset = queryset.filter(**{field: value})
        for field in ("role", "status"):
            value = self.request.query_params.get(field)
            if value:
                queryset = queryset.filter(**{field: value})
        return queryset

    @transaction.atomic
    def perform_create(self, serializer):
        business = BusinessModel.objects.select_for_update().get(
            pk=serializer.validated_data["business"].pk
        )
        limit = get_plan_limit(business.plan, "employees")
        if limit is not None and business.staff.count() >= limit:
            raise serializers.ValidationError({"employees": "Employee limit reached for the current plan."})
        # Recheck uniqueness after locking the business for concurrent creates.
        if business.staff.filter(email__iexact=serializer.validated_data["email"]).exists():
            raise serializers.ValidationError({"email": "Staff with this email already exists in this business."})
        serializer.save(business=business)
