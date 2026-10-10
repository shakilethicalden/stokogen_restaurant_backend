from django.urls import include, path
from rest_framework.routers import DefaultRouter

from menu_management.views import (
    ComboItemViewSet,
    ComboMealViewSet,
    MenuCategoryViewSet,
    MenuItemAddonViewSet,
    MenuItemVariantViewSet,
    MenuItemViewSet,
    ModifierGroupViewSet,
    ModifierOptionViewSet,
    OfferViewSet,
)


router = DefaultRouter()
router.register("menu-categories", MenuCategoryViewSet, basename="menu-categories")
router.register("menu-items", MenuItemViewSet, basename="menu-items")
router.register("menu-item-variants", MenuItemVariantViewSet, basename="menu-item-variants")
router.register("menu-item-addons", MenuItemAddonViewSet, basename="menu-item-addons")
router.register("modifier-groups", ModifierGroupViewSet, basename="modifier-groups")
router.register("modifier-options", ModifierOptionViewSet, basename="modifier-options")
router.register("combo-meals", ComboMealViewSet, basename="combo-meals")
router.register("combo-items", ComboItemViewSet, basename="combo-items")
router.register("offers", OfferViewSet, basename="offers")

urlpatterns = [
    path("", include(router.urls)),
]
