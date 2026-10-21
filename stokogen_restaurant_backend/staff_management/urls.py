from rest_framework.routers import DefaultRouter

from staff_management.views import AttendanceViewSet, ShiftViewSet, StaffViewSet


router = DefaultRouter()
router.register("staff", StaffViewSet, basename="staff")
router.register("shifts", ShiftViewSet, basename="shifts")
router.register("attendance", AttendanceViewSet, basename="attendance")
urlpatterns = router.urls
