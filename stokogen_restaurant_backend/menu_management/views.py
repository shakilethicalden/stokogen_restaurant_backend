from django.db import transaction
from rest_framework import filters, serializers, status
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from core.utils.api_response import api_response
from core.utils.pagination import BasePagination
from core.utils.plan_limits import check_plan_limit
from core.utils.viewsets import BaseModelViewSet
from menu_management.models import (
    ComboItem,
    ComboMeal,
    MenuCategory,
    MenuItem,
    MenuItemAddon,
    MenuItemVariant,
    ModifierGroup,
    ModifierOption,
    Offer,
)
from menu_management.rules import check_item_restore
from menu_management.serializers import (
    ComboItemSerializer,
    ComboItemWriteSerializer,
    ComboMealSerializer,
    MenuCategorySerializer,
    MenuItemAddonSerializer,
    MenuItemAddonWriteSerializer,
    MenuItemSerializer,
    MenuItemVariantSerializer,
    MenuItemVariantWriteSerializer,
    ModifierGroupSerializer,
    ModifierGroupWriteSerializer,
    ModifierOptionSerializer,
    ModifierOptionWriteSerializer,
    OfferSerializer,
    get_user_business,
)
from users_auth.models import User


class BusinessMenuWriteMixin:
    permission_classes = (IsAuthenticated,)
    pagination_class = BasePagination

    def _user_can_write(self):
        return self.request.user.role == User.Role.BUSINESS_ADMIN and get_user_business(self.request.user) is not None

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
        instance = self.get_object()
        instance.is_deleted = True
        instance.save(update_fields=("is_deleted", "updated_at"))
        return api_response(success=True, message="Deleted successfully", data=[])


class MenuScopedQuerysetMixin:
    filter_backends = (filters.SearchFilter, filters.OrderingFilter)

    def scope_queryset_to_user(self, queryset, branch_path):
        user = self.request.user
        if user.role == User.Role.SUPER_ADMIN:
            return queryset
        if user.role == User.Role.BUSINESS_ADMIN:
            business = get_user_business(user)
            if not business:
                return queryset.none()
            return queryset.filter(**{f"{branch_path}business": business})
        staff = getattr(user, "staff_profile", None)
        if staff and staff.status == "active" and staff.branch_id:
            return queryset.filter(**{f"{branch_path}id": staff.branch_id})
        return queryset.none()


class RestorableMenuMixin:
    """Deleted records: business admins list them with ?deleted=true and bring them back with POST {id}/restore/."""

    def show_deleted(self):
        wants_deleted = self.action == "restore" or self.request.query_params.get("deleted") in ("true", "1")
        return wants_deleted and self._user_can_write()

    def validate_restore(self, instance):
        pass

    @action(detail=True, methods=("post",), url_path="restore")
    @transaction.atomic
    def restore(self, request, *args, **kwargs):
        if not self._user_can_write():
            return Response({"detail": "Only business admins can restore this resource."}, status=status.HTTP_403_FORBIDDEN)
        instance = self.get_object()
        self.validate_restore(instance)
        instance.is_deleted = False
        instance.save(update_fields=("is_deleted", "updated_at"))
        return api_response(success=True, message="Restored successfully", data=self.get_serializer(instance).data)


class MenuCategoryViewSet(RestorableMenuMixin, BusinessMenuWriteMixin, MenuScopedQuerysetMixin, BaseModelViewSet):
    serializer_class = MenuCategorySerializer
    search_fields = ("name", "slug", "description", "branch__name")
    ordering_fields = ("sort_order", "name", "created_at", "updated_at")
    ordering = ("sort_order", "name")

    def get_queryset(self):
        queryset = MenuCategory.objects.select_related("branch", "branch__business").filter(is_deleted=self.show_deleted())
        branch_id = self.request.query_params.get("branch_id")
        if branch_id:
            queryset = queryset.filter(branch_id=branch_id)
        return self.scope_queryset_to_user(queryset, "branch__")

    def validate_restore(self, instance):
        # Its items come back too, so their SKUs must still be free.
        for item in instance.items.filter(is_deleted=False):
            check_item_restore(item, instance.branch.business)


class MenuItemViewSet(RestorableMenuMixin, BusinessMenuWriteMixin, MenuScopedQuerysetMixin, BaseModelViewSet):
    serializer_class = MenuItemSerializer
    search_fields = ("name", "slug", "sku", "description", "category__name", "category__branch__name")
    ordering_fields = ("sort_order", "name", "preparation_time", "created_at", "updated_at")
    ordering = ("sort_order", "name")

    def get_queryset(self):
        queryset = (
            MenuItem.objects.select_related("category", "category__branch", "category__branch__business")
            .prefetch_related("variants", "addons", "modifier_groups__options")
        )
        if self.show_deleted():
            queryset = queryset.filter(is_deleted=True)
        else:
            queryset = queryset.filter(is_deleted=False, category__is_deleted=False)
        category_id = self.request.query_params.get("category_id")
        branch_id = self.request.query_params.get("branch_id")
        if category_id:
            queryset = queryset.filter(category_id=category_id)
        if branch_id:
            queryset = queryset.filter(category__branch_id=branch_id)
        return self.scope_queryset_to_user(queryset, "category__branch__")

    @transaction.atomic
    def perform_create(self, serializer):
        check_plan_limit(serializer.validated_data["category"].branch.business, "products")
        serializer.save()

    def validate_restore(self, instance):
        if instance.category.is_deleted:
            raise serializers.ValidationError({"category": "Restore the category first."})
        business = instance.category.branch.business
        check_item_restore(instance, business)
        check_plan_limit(business, "products")


class MenuItemVariantViewSet(BusinessMenuWriteMixin, MenuScopedQuerysetMixin, BaseModelViewSet):
    search_fields = ("name", "sku", "food_item__name")
    ordering_fields = ("sort_order", "name", "base_price", "created_at", "updated_at")
    ordering = ("sort_order",)

    def get_serializer_class(self):
        if self.action in ("list", "retrieve"):
            return MenuItemVariantSerializer
        return MenuItemVariantWriteSerializer

    def get_queryset(self):
        queryset = (
            MenuItemVariant.objects.select_related("food_item", "food_item__category", "food_item__category__branch")
            .filter(is_deleted=False, food_item__is_deleted=False)
        )
        food_item_id = self.request.query_params.get("food_item_id")
        if food_item_id:
            queryset = queryset.filter(food_item_id=food_item_id)
        return self.scope_queryset_to_user(queryset, "food_item__category__branch__")


class MenuItemAddonViewSet(BusinessMenuWriteMixin, MenuScopedQuerysetMixin, BaseModelViewSet):
    search_fields = ("name", "food_item__name")
    ordering_fields = ("sort_order", "name", "price", "created_at", "updated_at")
    ordering = ("sort_order",)

    def get_serializer_class(self):
        if self.action in ("list", "retrieve"):
            return MenuItemAddonSerializer
        return MenuItemAddonWriteSerializer

    def get_queryset(self):
        queryset = (
            MenuItemAddon.objects.select_related("food_item", "food_item__category", "food_item__category__branch")
            .filter(is_deleted=False, food_item__is_deleted=False)
        )
        food_item_id = self.request.query_params.get("food_item_id")
        if food_item_id:
            queryset = queryset.filter(food_item_id=food_item_id)
        return self.scope_queryset_to_user(queryset, "food_item__category__branch__")


class ModifierGroupViewSet(BusinessMenuWriteMixin, MenuScopedQuerysetMixin, BaseModelViewSet):
    search_fields = ("name", "food_item__name")
    ordering_fields = ("sort_order", "name", "created_at", "updated_at")
    ordering = ("sort_order",)

    def get_serializer_class(self):
        if self.action in ("list", "retrieve"):
            return ModifierGroupSerializer
        return ModifierGroupWriteSerializer

    def get_queryset(self):
        queryset = (
            ModifierGroup.objects.select_related("food_item", "food_item__category", "food_item__category__branch")
            .prefetch_related("options")
            .filter(is_deleted=False, food_item__is_deleted=False)
        )
        food_item_id = self.request.query_params.get("food_item_id")
        if food_item_id:
            queryset = queryset.filter(food_item_id=food_item_id)
        return self.scope_queryset_to_user(queryset, "food_item__category__branch__")


class ModifierOptionViewSet(BusinessMenuWriteMixin, MenuScopedQuerysetMixin, BaseModelViewSet):
    search_fields = ("name", "group__name", "group__food_item__name")
    ordering_fields = ("sort_order", "name", "extra_price", "created_at", "updated_at")
    ordering = ("sort_order",)

    def get_serializer_class(self):
        if self.action in ("list", "retrieve"):
            return ModifierOptionSerializer
        return ModifierOptionWriteSerializer

    def get_queryset(self):
        queryset = (
            ModifierOption.objects.select_related("group", "group__food_item", "group__food_item__category", "group__food_item__category__branch")
            .filter(is_deleted=False, group__is_deleted=False)
        )
        group_id = self.request.query_params.get("group_id")
        if group_id:
            queryset = queryset.filter(group_id=group_id)
        return self.scope_queryset_to_user(queryset, "group__food_item__category__branch__")


class ComboMealViewSet(RestorableMenuMixin, BusinessMenuWriteMixin, MenuScopedQuerysetMixin, BaseModelViewSet):
    serializer_class = ComboMealSerializer
    search_fields = ("name", "slug", "description", "branch__name")
    ordering_fields = ("sort_order", "name", "combo_price", "created_at", "updated_at")
    ordering = ("sort_order", "name")

    def get_queryset(self):
        queryset = (
            ComboMeal.objects.select_related("branch", "branch__business")
            .prefetch_related("items__menu_item", "items__variant")
            .filter(is_deleted=self.show_deleted())
        )
        branch_id = self.request.query_params.get("branch_id")
        if branch_id:
            queryset = queryset.filter(branch_id=branch_id)
        return self.scope_queryset_to_user(queryset, "branch__")


class ComboItemViewSet(BusinessMenuWriteMixin, MenuScopedQuerysetMixin, BaseModelViewSet):
    search_fields = ("combo__name", "menu_item__name")
    ordering_fields = ("sort_order", "quantity", "created_at", "updated_at")
    ordering = ("sort_order",)

    def get_serializer_class(self):
        if self.action in ("list", "retrieve"):
            return ComboItemSerializer
        return ComboItemWriteSerializer

    def get_queryset(self):
        queryset = (
            ComboItem.objects.select_related("combo", "combo__branch", "menu_item", "menu_item__category", "variant")
            .filter(is_deleted=False, combo__is_deleted=False)
        )
        combo_id = self.request.query_params.get("combo_id")
        if combo_id:
            queryset = queryset.filter(combo_id=combo_id)
        return self.scope_queryset_to_user(queryset, "combo__branch__")


class OfferViewSet(BusinessMenuWriteMixin, MenuScopedQuerysetMixin, BaseModelViewSet):
    serializer_class = OfferSerializer
    search_fields = ("title", "code", "branch__name")
    ordering_fields = ("start_at", "end_at", "title", "created_at", "updated_at")
    ordering = ("-start_at",)

    def get_queryset(self):
        queryset = (
            Offer.objects.select_related("branch", "branch__business")
            .prefetch_related("applies_to_items", "applies_to_categories")
            .filter(is_deleted=False)
        )
        branch_id = self.request.query_params.get("branch_id")
        if branch_id:
            queryset = queryset.filter(branch_id=branch_id)
        return self.scope_queryset_to_user(queryset, "branch__")
