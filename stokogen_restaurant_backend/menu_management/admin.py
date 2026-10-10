from django.contrib import admin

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


@admin.register(MenuCategory)
class MenuCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "branch", "sort_order", "is_active", "is_deleted")
    list_filter = ("is_active", "is_deleted", "branch__business", "branch")
    search_fields = ("name", "slug", "branch__name", "branch__business__name")


@admin.register(MenuItem)
class MenuItemAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "sku", "is_available", "is_active", "is_featured", "is_deleted")
    list_filter = ("is_available", "is_active", "is_featured", "is_deleted", "category__branch")
    search_fields = ("name", "slug", "sku", "category__name")


@admin.register(MenuItemVariant)
class MenuItemVariantAdmin(admin.ModelAdmin):
    list_display = ("name", "food_item", "sku", "base_price", "discount_price", "is_available", "is_default")
    list_filter = ("is_available", "is_default", "is_deleted")
    search_fields = ("name", "sku", "food_item__name")


@admin.register(MenuItemAddon)
class MenuItemAddonAdmin(admin.ModelAdmin):
    list_display = ("name", "food_item", "price", "max_quantity", "is_available", "sort_order")
    list_filter = ("is_available", "is_deleted")
    search_fields = ("name", "food_item__name")


@admin.register(ModifierGroup)
class ModifierGroupAdmin(admin.ModelAdmin):
    list_display = ("name", "food_item", "is_required", "min_select", "max_select", "sort_order")
    list_filter = ("is_required", "is_deleted")
    search_fields = ("name", "food_item__name")


@admin.register(ModifierOption)
class ModifierOptionAdmin(admin.ModelAdmin):
    list_display = ("name", "group", "extra_price", "is_default", "is_available", "sort_order")
    list_filter = ("is_default", "is_available", "is_deleted")
    search_fields = ("name", "group__name", "group__food_item__name")


class ComboItemInline(admin.TabularInline):
    model = ComboItem
    extra = 0


@admin.register(ComboMeal)
class ComboMealAdmin(admin.ModelAdmin):
    list_display = ("name", "branch", "combo_price", "is_available", "is_active", "is_featured", "is_deleted")
    list_filter = ("is_available", "is_active", "is_featured", "is_deleted", "branch")
    search_fields = ("name", "slug", "branch__name")
    inlines = (ComboItemInline,)


@admin.register(ComboItem)
class ComboItemAdmin(admin.ModelAdmin):
    list_display = ("combo", "menu_item", "variant", "quantity", "is_swappable", "sort_order")
    list_filter = ("is_swappable", "is_deleted")
    search_fields = ("combo__name", "menu_item__name")


@admin.register(Offer)
class OfferAdmin(admin.ModelAdmin):
    list_display = ("title", "branch", "code", "discount_type", "discount_value", "start_at", "end_at", "is_active")
    list_filter = ("discount_type", "is_active", "is_deleted", "branch")
    search_fields = ("title", "code", "branch__name")
    filter_horizontal = ("applies_to_items", "applies_to_categories")
