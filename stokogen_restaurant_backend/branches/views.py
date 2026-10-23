from django.db import IntegrityError, transaction
from rest_framework import filters, serializers
from rest_framework.permissions import IsAuthenticated

from branches.models import BranchModel, TableModel, WarehouseModel
from branches.serializers import BranchSerializer, TableSerializer, WarehouseSerializer
from core.access import BRANCH_READ, MANAGE, NOBODY, TABLES_READ, WAREHOUSE_READ, RoleAccess, business_of, scope_to_user
from core.utils.pagination import BasePagination
from core.utils.plan_limits import check_plan_limit
from core.utils.timezones import business_tz, request_time_zone
from core.utils.viewsets import BaseModelViewSet




class BranchAccessMixin:
    """Business admins manage everything; managers manage their branches; see core.access."""
    permission_classes = (IsAuthenticated, RoleAccess)
    pagination_class = BasePagination

    def _get_user_business(self):
        return business_of(self.request.user)


class BranchViewSet(BranchAccessMixin, BaseModelViewSet):
    serializer_class = BranchSerializer
    filter_backends = (filters.SearchFilter, filters.OrderingFilter)
    search_fields = ("name", "address", "phone_number", "business__name")
    ordering_fields = ("name", "status", "created_at", "updated_at")
    ordering = ("-created_at",)
    read_roles = BRANCH_READ
    write_roles = MANAGE  # managers can edit their own branch
    action_roles = {"create": NOBODY, "destroy": NOBODY}

    def get_queryset(self):
        queryset = BranchModel.objects.select_related("business", "branch_manager").all()
        return scope_to_user(queryset, self.request.user, branch_path="").order_by("-created_at")

    @transaction.atomic
    def perform_create(self, serializer):
        business = self._get_user_business()
        check_plan_limit(business, "branches")
        extra = {}
        # A branch created from a device in another zone gets that zone, unless the request set one.
        zone = request_time_zone(self.request)
        if "time_zone" not in serializer.validated_data and zone and zone != str(business_tz(business)):
            extra["time_zone"] = zone
        serializer.save(business=business, **extra)


class TableViewSet(BranchAccessMixin, BaseModelViewSet):
    serializer_class = TableSerializer
    filter_backends = (filters.SearchFilter, filters.OrderingFilter)
    search_fields = ("table_number", "branch__name", "branch__business__name")
    ordering_fields = ("table_number", "capacity", "status", "created_at", "updated_at")
    ordering = ("-created_at",)
    read_roles = TABLES_READ
    write_roles = MANAGE

    def get_queryset(self):
        queryset = TableModel.objects.select_related("branch", "branch__business", "branch__branch_manager").all()
        branch_id = self.request.query_params.get("branch_id")
        if branch_id:
            queryset = queryset.filter(branch_id=serializers.UUIDField().run_validation(branch_id))
        return scope_to_user(queryset, self.request.user).order_by("-created_at")

    @transaction.atomic
    def perform_create(self, serializer):
        check_plan_limit(serializer.validated_data["branch"].business, "tables")
        serializer.save()


class WarehouseViewSet(BranchAccessMixin, BaseModelViewSet):
    serializer_class = WarehouseSerializer
    filter_backends = (filters.SearchFilter, filters.OrderingFilter)
    search_fields = ("name", "address", "phone_number", "branch__name", "warehouse_incharge__full_name")
    ordering_fields = ("name", "status", "is_default_sale_warehouse", "created_at", "updated_at")
    ordering = ("-created_at", "id")
    read_roles = WAREHOUSE_READ
    write_roles = MANAGE

    def get_queryset(self):
        queryset = scope_to_user(WarehouseModel.objects.select_related(
            "branch", "branch__business", "branch__branch_manager", "warehouse_incharge",
        ), self.request.user)
        for param, field in (("branch_id", "branch_id"), ("business_id", "branch__business_id")):
            value = self.request.query_params.get(param)
            if value:
                queryset = queryset.filter(**{field: serializers.UUIDField().run_validation(value)})
        if "status" in self.request.query_params:
            queryset = queryset.filter(status=self.request.query_params["status"])
        if "is_default_sale_warehouse" in self.request.query_params:
            value = serializers.BooleanField().run_validation(self.request.query_params["is_default_sale_warehouse"])
            queryset = queryset.filter(is_default_sale_warehouse=value)
        return queryset

    def _save_warehouse(self, serializer):
        try:
            with transaction.atomic():
                serializer.save()
        except IntegrityError:
            # A concurrent request can claim the default after serializer validation.
            branch = serializer.validated_data.get("branch", getattr(serializer.instance, "branch", None))
            defaults = WarehouseModel.objects.filter(branch=branch, is_default_sale_warehouse=True)
            if serializer.instance:
                defaults = defaults.exclude(pk=serializer.instance.pk)
            if defaults.exists():
                raise serializers.ValidationError({"is_default_sale_warehouse": "This branch already has a default sale warehouse."})
            raise

    def perform_create(self, serializer):
        self._save_warehouse(serializer)

    def perform_update(self, serializer):
        self._save_warehouse(serializer)
