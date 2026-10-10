from django.urls import include, path
from rest_framework.routers import DefaultRouter

from branches.views import BranchViewSet, TableViewSet


router = DefaultRouter()
router.register("branches", BranchViewSet, basename="branches")
router.register("tables", TableViewSet, basename="tables")

urlpatterns = [
    path("", include(router.urls)),
]
