"""Menu rules shared by the menu and order APIs: what can be ordered now, and what must stay unique."""
from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers

from core.utils.timezones import branch_tz
from menu_management.models import MenuItem, MenuItemVariant, Offer

# Records hidden from the menu: deleted themselves, or under a deleted parent.
LIVE_ITEM = Q(is_deleted=False, category__is_deleted=False)
LIVE_VARIANT = Q(is_deleted=False, food_item__is_deleted=False, food_item__category__is_deleted=False)


def in_time_window(now, start, end):
    """True when `now` is inside start..end. A window like 22:00-02:00 crosses midnight; a missing end is midnight."""
    if start and end and start > end:
        return now >= start or now <= end
    return (not start or start <= now) and (not end or now <= end)


def window_text(start, end):
    if start and end:
        return f"{start:%H:%M}-{end:%H:%M}"
    return f"from {start:%H:%M}" if start else f"until {end:%H:%M}"


def branch_now(branch):
    return timezone.localtime(timezone.now(), branch_tz(branch))


def menu_item_problem(item, local_now):
    category = item.category
    if item.is_deleted or category.is_deleted:
        return f"{item.name} has been removed from the menu."
    if not item.is_active or not category.is_active:
        return f"{item.name} is not on the menu."
    if not item.is_available:
        return f"{item.name} is not available right now."
    now = local_now.time()
    for start, end in ((category.available_from, category.available_to), (item.available_from, item.available_to)):
        if not in_time_window(now, start, end):
            return (
                f"{item.name} is not served at this time. Serving hours {window_text(start, end)}, "
                f"branch time now {local_now:%H:%M} ({local_now.tzinfo})."
            )
    return None


def variant_problem(variant):
    if variant.is_deleted:
        return f"{variant.food_item.name} - {variant.name} has been removed from the menu."
    if not variant.is_available:
        return f"{variant.food_item.name} - {variant.name} is not available right now."
    return None


def addon_problem(addon):
    if addon.is_deleted or not addon.is_available:
        return f"{addon.name} is not available right now."
    return None


def combo_problem(combo, local_now):
    if combo.is_deleted:
        return f"{combo.name} has been removed from the menu."
    if not combo.is_active or not combo.is_available:
        return f"{combo.name} is not available right now."
    now = timezone.now()
    if (combo.valid_from and combo.valid_from > now) or (combo.valid_to and combo.valid_to < now):
        return f"{combo.name} is not offered at this time."
    for combo_item in combo.items.filter(is_deleted=False).select_related("menu_item", "menu_item__category", "variant"):
        problem = menu_item_problem(combo_item.menu_item, local_now)
        if not problem and combo_item.variant:
            problem = variant_problem(combo_item.variant)
        if problem:
            return f"{combo.name} is not available: {problem}"
    return None


def check_unique_sku(model, sku, business, exclude_pk=None, field="sku"):
    """SKUs are unique (case-insensitive) within a business among records that are not deleted."""
    if not sku:
        return
    if model is MenuItem:
        queryset = MenuItem.objects.filter(LIVE_ITEM, category__branch__business=business)
    else:
        queryset = MenuItemVariant.objects.filter(LIVE_VARIANT, food_item__category__branch__business=business)
    queryset = queryset.filter(sku__iexact=sku)
    if exclude_pk:
        queryset = queryset.exclude(pk=exclude_pk)
    if queryset.exists():
        raise serializers.ValidationError({field: f"SKU {sku} is already used in this business."})


def check_unique_name(model, parent_field, parent, name, exclude_pk=None):
    queryset = model.objects.filter(**{parent_field: parent, "name__iexact": name, "is_deleted": False})
    if exclude_pk:
        queryset = queryset.exclude(pk=exclude_pk)
    if queryset.exists():
        raise serializers.ValidationError({"name": f"{name} already exists here."})


def check_unique_offer_code(code, business, exclude_pk=None):
    if not code:
        return
    queryset = Offer.objects.filter(code__iexact=code, is_deleted=False, branch__business=business)
    if exclude_pk:
        queryset = queryset.exclude(pk=exclude_pk)
    if queryset.exists():
        raise serializers.ValidationError({"code": f"Offer code {code} is already used in this business."})


def check_item_restore(item, business):
    """A restored item (and its variants) must not clash with SKUs reused since it was deleted."""
    check_unique_sku(MenuItem, item.sku, business, exclude_pk=item.pk)
    for variant in item.variants.filter(is_deleted=False):
        check_unique_sku(MenuItemVariant, variant.sku, business, exclude_pk=variant.pk, field="variants")
