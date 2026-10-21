from rest_framework import serializers

from branches.models import BranchModel
from branches.serializers import BranchSerializer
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
from menu_management.rules import check_unique_name, check_unique_offer_code, check_unique_sku
from users_auth.models import BusinessModel, User


class ActiveListSerializer(serializers.ListSerializer):
    """Leaves out soft-deleted records, so nested lists (an item's variants, a combo's items) match the menu."""

    def to_representation(self, data):
        if self.parent is None:
            # A top-level list is already filtered by the view (the trash list shows deleted records on purpose).
            return super().to_representation(data)
        records = data.all() if hasattr(data, "all") else data
        return super().to_representation([record for record in records if not record.is_deleted])


def get_user_business(user):
    try:
        return user.business_owner
    except BusinessModel.DoesNotExist:
        return None


def get_branch_for_menu_object(obj):
    if isinstance(obj, (MenuCategory, ComboMeal, Offer)):
        return obj.branch
    if isinstance(obj, MenuItem):
        return obj.category.branch
    if isinstance(obj, (MenuItemVariant, MenuItemAddon, ModifierGroup)):
        return obj.food_item.category.branch
    if isinstance(obj, ModifierOption):
        return obj.group.food_item.category.branch
    if isinstance(obj, ComboItem):
        return obj.combo.branch
    return None


class BusinessBranchValidationMixin:
    def validate_owned_branch(self, branch):
        request = self.context.get("request")
        if not request or request.user.role != User.Role.BUSINESS_ADMIN:
            return branch
        business = get_user_business(request.user)
        if not business:
            raise serializers.ValidationError("Business admin has no business.")
        if branch.business_id != business.id:
            raise serializers.ValidationError("This branch does not belong to your business.")
        return branch

    def validate_owned_menu_object(self, obj, message="This object does not belong to your business."):
        branch = get_branch_for_menu_object(obj)
        try:
            self.validate_owned_branch(branch)
        except serializers.ValidationError:
            raise serializers.ValidationError(message)
        return obj


class MenuCategorySerializer(BusinessBranchValidationMixin, serializers.ModelSerializer):
    branch = BranchSerializer(read_only=True)
    branch_id = serializers.PrimaryKeyRelatedField(queryset=BranchModel.objects.all(), source="branch", write_only=True)

    class Meta:
        model = MenuCategory
        fields = (
            "id",
            "branch",
            "branch_id",
            "name",
            "slug",
            "image",
            "description",
            "sort_order",
            "is_active",
            "available_from",
            "available_to",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "branch", "slug", "created_at", "updated_at")
        validators = []
        list_serializer_class = ActiveListSerializer

    def validate_branch_id(self, value):
        return self.validate_owned_branch(value)


class MenuItemVariantSerializer(serializers.ModelSerializer):
    final_price = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = MenuItemVariant
        fields = (
            "id",
            "name",
            "sku",
            "base_price",
            "discount_price",
            "final_price",
            "is_available",
            "is_default",
            "sort_order",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "final_price", "created_at", "updated_at")
        list_serializer_class = ActiveListSerializer
        validators = []


class MenuItemAddonSerializer(serializers.ModelSerializer):
    class Meta:
        model = MenuItemAddon
        fields = (
            "id",
            "name",
            "price",
            "max_quantity",
            "is_available",
            "sort_order",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")
        list_serializer_class = ActiveListSerializer
        validators = []


class ModifierOptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ModifierOption
        fields = (
            "id",
            "name",
            "extra_price",
            "is_default",
            "is_available",
            "sort_order",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")
        list_serializer_class = ActiveListSerializer
        validators = []


class ModifierGroupSerializer(serializers.ModelSerializer):
    options = ModifierOptionSerializer(many=True, read_only=True)

    class Meta:
        model = ModifierGroup
        fields = (
            "id",
            "name",
            "is_required",
            "min_select",
            "max_select",
            "sort_order",
            "options",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "options", "created_at", "updated_at")
        list_serializer_class = ActiveListSerializer
        validators = []

    def validate(self, attrs):
        min_select = attrs.get("min_select", getattr(self.instance, "min_select", 0))
        max_select = attrs.get("max_select", getattr(self.instance, "max_select", 1))
        if min_select > max_select:
            raise serializers.ValidationError({"min_select": "min_select cannot be greater than max_select."})
        return attrs


class MenuItemSerializer(BusinessBranchValidationMixin, serializers.ModelSerializer):
    category = MenuCategorySerializer(read_only=True)
    category_id = serializers.PrimaryKeyRelatedField(
        queryset=MenuCategory.objects.select_related("branch", "branch__business").filter(is_deleted=False),
        source="category",
        write_only=True,
    )
    variants = MenuItemVariantSerializer(many=True, read_only=True)
    addons = MenuItemAddonSerializer(many=True, read_only=True)
    modifier_groups = ModifierGroupSerializer(many=True, read_only=True)

    class Meta:
        model = MenuItem
        fields = (
            "id",
            "category",
            "category_id",
            "name",
            "slug",
            "description",
            "image",
            "preparation_time",
            "sku",
            "sort_order",
            "is_available",
            "is_active",
            "is_featured",
            "available_from",
            "available_to",
            "variants",
            "addons",
            "modifier_groups",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "category", "slug", "variants", "addons", "modifier_groups", "created_at", "updated_at")
        validators = []
        list_serializer_class = ActiveListSerializer

    def validate_category_id(self, value):
        self.validate_owned_menu_object(value, "This category does not belong to your business.")
        return value

    def validate(self, attrs):
        category = attrs.get("category", getattr(self.instance, "category", None))
        sku = attrs.get("sku", getattr(self.instance, "sku", None))
        if category:
            check_unique_sku(MenuItem, sku, category.branch.business, exclude_pk=getattr(self.instance, "pk", None))
        return attrs


class MenuItemVariantWriteSerializer(BusinessBranchValidationMixin, MenuItemVariantSerializer):
    food_item_id = serializers.PrimaryKeyRelatedField(
        queryset=MenuItem.objects.select_related("category", "category__branch", "category__branch__business").filter(is_deleted=False),
        source="food_item",
        write_only=True,
    )

    class Meta(MenuItemVariantSerializer.Meta):
        fields = ("food_item_id",) + MenuItemVariantSerializer.Meta.fields

    def validate_food_item_id(self, value):
        self.validate_owned_menu_object(value, "This menu item does not belong to your business.")
        return value

    def validate(self, attrs):
        food_item = attrs.get("food_item", getattr(self.instance, "food_item", None))
        pk = getattr(self.instance, "pk", None)
        check_unique_name(MenuItemVariant, "food_item", food_item, attrs.get("name", getattr(self.instance, "name", None)), pk)
        check_unique_sku(MenuItemVariant, attrs.get("sku", getattr(self.instance, "sku", None)),
                         food_item.category.branch.business, exclude_pk=pk)
        return attrs


class MenuItemAddonWriteSerializer(BusinessBranchValidationMixin, MenuItemAddonSerializer):
    food_item_id = serializers.PrimaryKeyRelatedField(
        queryset=MenuItem.objects.select_related("category", "category__branch", "category__branch__business").filter(is_deleted=False),
        source="food_item",
        write_only=True,
    )

    class Meta(MenuItemAddonSerializer.Meta):
        fields = ("food_item_id",) + MenuItemAddonSerializer.Meta.fields

    def validate_food_item_id(self, value):
        self.validate_owned_menu_object(value, "This menu item does not belong to your business.")
        return value

    def validate(self, attrs):
        food_item = attrs.get("food_item", getattr(self.instance, "food_item", None))
        check_unique_name(MenuItemAddon, "food_item", food_item, attrs.get("name", getattr(self.instance, "name", None)),
                          getattr(self.instance, "pk", None))
        return attrs


class ModifierGroupWriteSerializer(BusinessBranchValidationMixin, ModifierGroupSerializer):
    food_item_id = serializers.PrimaryKeyRelatedField(
        queryset=MenuItem.objects.select_related("category", "category__branch", "category__branch__business").filter(is_deleted=False),
        source="food_item",
        write_only=True,
    )

    class Meta(ModifierGroupSerializer.Meta):
        fields = ("food_item_id",) + ModifierGroupSerializer.Meta.fields

    def validate_food_item_id(self, value):
        self.validate_owned_menu_object(value, "This menu item does not belong to your business.")
        return value

    def validate(self, attrs):
        attrs = super().validate(attrs)
        food_item = attrs.get("food_item", getattr(self.instance, "food_item", None))
        check_unique_name(ModifierGroup, "food_item", food_item, attrs.get("name", getattr(self.instance, "name", None)),
                          getattr(self.instance, "pk", None))
        return attrs


class ModifierOptionWriteSerializer(BusinessBranchValidationMixin, ModifierOptionSerializer):
    group_id = serializers.PrimaryKeyRelatedField(
        queryset=ModifierGroup.objects.select_related("food_item", "food_item__category", "food_item__category__branch", "food_item__category__branch__business").filter(is_deleted=False),
        source="group",
        write_only=True,
    )

    class Meta(ModifierOptionSerializer.Meta):
        fields = ("group_id",) + ModifierOptionSerializer.Meta.fields

    def validate_group_id(self, value):
        self.validate_owned_menu_object(value, "This modifier group does not belong to your business.")
        return value

    def validate(self, attrs):
        group = attrs.get("group", getattr(self.instance, "group", None))
        check_unique_name(ModifierOption, "group", group, attrs.get("name", getattr(self.instance, "name", None)),
                          getattr(self.instance, "pk", None))
        return attrs


class ComboItemSerializer(serializers.ModelSerializer):
    menu_item = MenuItemSerializer(read_only=True)
    variant = MenuItemVariantSerializer(read_only=True)

    class Meta:
        model = ComboItem
        fields = (
            "id",
            "menu_item",
            "variant",
            "quantity",
            "is_swappable",
            "sort_order",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "menu_item", "variant", "created_at", "updated_at")
        list_serializer_class = ActiveListSerializer


class ComboMealSerializer(BusinessBranchValidationMixin, serializers.ModelSerializer):
    branch = BranchSerializer(read_only=True)
    branch_id = serializers.PrimaryKeyRelatedField(queryset=BranchModel.objects.all(), source="branch", write_only=True)
    items = ComboItemSerializer(many=True, read_only=True)

    class Meta:
        model = ComboMeal
        fields = (
            "id",
            "branch",
            "branch_id",
            "name",
            "slug",
            "description",
            "image",
            "combo_price",
            "is_available",
            "is_active",
            "is_featured",
            "valid_from",
            "valid_to",
            "sort_order",
            "items",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "branch", "slug", "items", "created_at", "updated_at")
        validators = []

    def validate_branch_id(self, value):
        return self.validate_owned_branch(value)

    def validate(self, attrs):
        valid_from = attrs.get("valid_from", getattr(self.instance, "valid_from", None))
        valid_to = attrs.get("valid_to", getattr(self.instance, "valid_to", None))
        if valid_from and valid_to and valid_from > valid_to:
            raise serializers.ValidationError({"valid_from": "valid_from cannot be after valid_to."})
        return attrs


class ComboItemWriteSerializer(BusinessBranchValidationMixin, serializers.ModelSerializer):
    combo_id = serializers.PrimaryKeyRelatedField(
        queryset=ComboMeal.objects.select_related("branch", "branch__business").filter(is_deleted=False),
        source="combo",
        write_only=True,
    )
    menu_item_id = serializers.PrimaryKeyRelatedField(
        queryset=MenuItem.objects.select_related("category", "category__branch", "category__branch__business").filter(is_deleted=False),
        source="menu_item",
        write_only=True,
    )
    variant_id = serializers.PrimaryKeyRelatedField(
        queryset=MenuItemVariant.objects.select_related("food_item", "food_item__category", "food_item__category__branch").filter(is_deleted=False),
        source="variant",
        required=False,
        allow_null=True,
        write_only=True,
    )

    class Meta:
        model = ComboItem
        fields = (
            "id",
            "combo_id",
            "menu_item_id",
            "variant_id",
            "quantity",
            "is_swappable",
            "sort_order",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate(self, attrs):
        combo = attrs.get("combo", getattr(self.instance, "combo", None))
        menu_item = attrs.get("menu_item", getattr(self.instance, "menu_item", None))
        variant = attrs.get("variant", getattr(self.instance, "variant", None))
        if combo:
            self.validate_owned_menu_object(combo, "This combo does not belong to your business.")
        if menu_item:
            self.validate_owned_menu_object(menu_item, "This menu item does not belong to your business.")
        if combo and menu_item and combo.branch_id != menu_item.category.branch_id:
            raise serializers.ValidationError({"menu_item_id": "Menu item must belong to the same branch as the combo."})
        if variant and menu_item and variant.food_item_id != menu_item.id:
            raise serializers.ValidationError({"variant_id": "Variant must belong to the selected menu item."})
        return attrs


class OfferSerializer(BusinessBranchValidationMixin, serializers.ModelSerializer):
    branch = BranchSerializer(read_only=True)
    branch_id = serializers.PrimaryKeyRelatedField(queryset=BranchModel.objects.all(), source="branch", write_only=True)
    applies_to_item_ids = serializers.PrimaryKeyRelatedField(
        queryset=MenuItem.objects.select_related("category", "category__branch").filter(is_deleted=False),
        source="applies_to_items",
        many=True,
        write_only=True,
        required=False,
    )
    applies_to_category_ids = serializers.PrimaryKeyRelatedField(
        queryset=MenuCategory.objects.select_related("branch").filter(is_deleted=False),
        source="applies_to_categories",
        many=True,
        write_only=True,
        required=False,
    )
    applies_to_items = MenuItemSerializer(many=True, read_only=True)
    applies_to_categories = MenuCategorySerializer(many=True, read_only=True)

    class Meta:
        model = Offer
        fields = (
            "id",
            "branch",
            "branch_id",
            "title",
            "code",
            "discount_type",
            "discount_value",
            "min_order_amount",
            "max_discount",
            "applies_to_item_ids",
            "applies_to_category_ids",
            "applies_to_items",
            "applies_to_categories",
            "start_at",
            "end_at",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "branch", "applies_to_items", "applies_to_categories", "created_at", "updated_at")

    def validate_branch_id(self, value):
        return self.validate_owned_branch(value)

    def validate(self, attrs):
        branch = attrs.get("branch", getattr(self.instance, "branch", None))
        start_at = attrs.get("start_at", getattr(self.instance, "start_at", None))
        end_at = attrs.get("end_at", getattr(self.instance, "end_at", None))
        if start_at and end_at and start_at > end_at:
            raise serializers.ValidationError({"start_at": "start_at cannot be after end_at."})
        for item in attrs.get("applies_to_items", []):
            if branch and item.category.branch_id != branch.id:
                raise serializers.ValidationError({"applies_to_item_ids": "All items must belong to the offer branch."})
        for category in attrs.get("applies_to_categories", []):
            if branch and category.branch_id != branch.id:
                raise serializers.ValidationError({"applies_to_category_ids": "All categories must belong to the offer branch."})
        if branch:
            check_unique_offer_code(attrs.get("code", getattr(self.instance, "code", None)), branch.business,
                                    exclude_pk=getattr(self.instance, "pk", None))
        return attrs
