from django.db import IntegrityError, transaction
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import filters, serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated

from branches.models import BranchModel
from core.utils.api_response import api_response
from core.utils.pagination import BasePagination
from core.utils.periods import LocalPeriod
from core.utils.plan_limits import check_plan_limit
from core.utils.viewsets import BaseModelViewSet
from staff_management.attendance import (
    active_staff_profile,
    attendance_summary,
    can_manage,
    next_shift,
    shift_for_clock_in,
    visible_q,
)
from staff_management.models import AttendanceModel, ShiftModel, StaffModel
from staff_management.permissions import StaffPermission
from staff_management.serializers import (
    AttendanceSerializer,
    AttendanceSummaryQuerySerializer,
    ClockSerializer,
    ShiftBulkSerializer,
    ShiftSerializer,
    StaffSerializer,
)
from users_auth.account_emails import send_login_details, set_temporary_password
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
        check_plan_limit(business, "staffs")
        # Recheck uniqueness after locking the business for concurrent creates.
        if business.staff.filter(email__iexact=serializer.validated_data["email"]).exists():
            raise serializers.ValidationError({"email": "Staff with this email already exists in this business."})
        serializer.save(business=business)

    @extend_schema(request=None, responses={200: OpenApiTypes.OBJECT})
    @action(detail=True, methods=("post",), url_path="resend-login-details")
    @transaction.atomic
    def resend_login_details(self, request, *args, **kwargs):
        """New temporary password by email, for staff who have not signed in and changed it yet."""
        staff = self.get_object()
        user = staff.user
        if not user or not user.is_active:
            raise serializers.ValidationError({"detail": "This staff member has no active login."})
        if not user.must_change_password:
            raise serializers.ValidationError(
                {"detail": "This staff member has already set a password. They can use Forgot password instead."}
            )
        password = set_temporary_password(user)
        user.save(update_fields=("password", "must_change_password", "password_changed_at"))
        send_login_details(user, password, staff.business.name, staff.get_role_display().lower())
        return api_response(success=True, message=f"Login details sent to {user.email}", data={"email": user.email})


class ShiftAttendanceAccessMixin:
    """Admins and branch managers manage records of their branches; every staff member reads their own."""
    permission_classes = (IsAuthenticated,)
    pagination_class = BasePagination
    manage_message = "Only business admins and branch managers can change this."

    def _deny_unless_manager(self):
        if not can_manage(self.request.user):
            raise PermissionDenied(self.manage_message)

    def create(self, request, *args, **kwargs):
        self._deny_unless_manager()
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        self._deny_unless_manager()
        return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        self._deny_unless_manager()
        return super().destroy(request, *args, **kwargs)

    def filter_common(self, queryset):
        user = self.request.user
        queryset = queryset.filter(visible_q(user))
        for param in ("branch_id", "staff_id"):
            value = self.request.query_params.get(param)
            if value:
                queryset = queryset.filter(**{param: serializers.UUIDField().run_validation(value)})
        if self.request.query_params.get("mine") in ("true", "1"):
            staff = active_staff_profile(user)
            queryset = queryset.filter(staff=staff) if staff else queryset.none()
        return queryset

    def date_range(self):
        params = self.request.query_params
        return tuple(
            serializers.DateField().run_validation(params[name]) if params.get(name) else None
            for name in ("date_from", "date_to")
        )


class ShiftViewSet(ShiftAttendanceAccessMixin, BaseModelViewSet):
    serializer_class = ShiftSerializer
    filter_backends = (filters.OrderingFilter,)
    ordering_fields = ("date", "start_time", "created_at")
    ordering = ("date", "start_time", "id")

    def get_queryset(self):
        queryset = self.filter_common(ShiftModel.objects.select_related("staff", "branch__business"))
        date_from, date_to = self.date_range()
        if date_from:
            queryset = queryset.filter(date__gte=date_from)
        if date_to:
            queryset = queryset.filter(date__lte=date_to)
        return queryset

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @extend_schema(request=ShiftBulkSerializer, responses={201: ShiftSerializer(many=True)})
    @action(detail=False, methods=("post",), url_path="bulk")
    @transaction.atomic
    def bulk(self, request, *args, **kwargs):
        self._deny_unless_manager()
        serializer = ShiftBulkSerializer(data=request.data, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        shifts = serializer.validated_data["shifts"]
        for shift in shifts:
            shift.created_by = request.user
        ShiftModel.objects.bulk_create(shifts)
        return api_response(success=True, message=f"{len(shifts)} shifts created",
                            data=ShiftSerializer(shifts, many=True).data, status_code=status.HTTP_201_CREATED)


class AttendanceViewSet(ShiftAttendanceAccessMixin, BaseModelViewSet):
    serializer_class = AttendanceSerializer
    filter_backends = (filters.OrderingFilter,)
    ordering_fields = ("clock_in", "clock_out", "created_at")
    ordering = ("-clock_in", "id")

    def get_queryset(self):
        queryset = self.filter_common(
            AttendanceModel.objects.select_related("staff", "branch__business", "shift__branch__business", "created_by", "updated_by")
        )
        if self.request.query_params.get("open") in ("true", "1"):
            queryset = queryset.filter(clock_out__isnull=True)
        date_from, date_to = self.date_range()
        if date_from or date_to:
            if not (date_from and date_to):
                raise serializers.ValidationError({"date_from": "Send both date_from and date_to, or neither."})
            branches = list(BranchModel.objects.filter(pk__in=queryset.values("branch_id")).select_related("business"))
            queryset = queryset.filter(LocalPeriod(branches, date_from, date_to).q("branch", "clock_in"))
        return queryset

    def perform_create(self, serializer):
        serializer.save(source=AttendanceModel.Source.MANUAL, created_by=self.request.user, updated_by=self.request.user)

    def perform_update(self, serializer):
        serializer.save(updated_by=self.request.user)

    def _own_profile(self):
        staff = active_staff_profile(self.request.user)
        if not staff:
            raise PermissionDenied("Only active staff members with a branch can clock in and out.")
        return staff

    @extend_schema(request=ClockSerializer, responses={201: AttendanceSerializer})
    @action(detail=False, methods=("post",), url_path="clock-in")
    def clock_in(self, request, *args, **kwargs):
        staff = self._own_profile()
        note = ClockSerializer(data=request.data)
        note.is_valid(raise_exception=True)
        now = timezone.now()
        shift = shift_for_clock_in(staff, now)
        try:
            with transaction.atomic():
                record = AttendanceModel.objects.create(
                    staff=staff, branch=shift.branch if shift else staff.branch, shift=shift, clock_in=now,
                    note=note.validated_data["note"], created_by=request.user, updated_by=request.user,
                )
        except IntegrityError:
            raise serializers.ValidationError({"detail": "You are already clocked in. Clock out first."})
        return api_response(success=True, message="Clocked in", data=AttendanceSerializer(record).data,
                            status_code=status.HTTP_201_CREATED)

    @extend_schema(request=ClockSerializer, responses={200: AttendanceSerializer})
    @action(detail=False, methods=("post",), url_path="clock-out")
    @transaction.atomic
    def clock_out(self, request, *args, **kwargs):
        staff = self._own_profile()
        note = ClockSerializer(data=request.data)
        note.is_valid(raise_exception=True)
        record = AttendanceModel.objects.select_for_update().filter(staff=staff, clock_out__isnull=True).first()
        if not record:
            raise serializers.ValidationError({"detail": "You are not clocked in."})
        record.clock_out = max(timezone.now(), record.clock_in)
        if note.validated_data["note"]:
            record.note = "\n".join(filter(None, (record.note, note.validated_data["note"])))
        record.updated_by = request.user
        record.save(update_fields=("clock_out", "note", "updated_by", "updated_at"))
        return api_response(success=True, message="Clocked out", data=AttendanceSerializer(record).data)

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    @action(detail=False, methods=("get",), url_path="current")
    def current(self, request, *args, **kwargs):
        """The signed-in staff member's open record and their current or next shift."""
        staff = self._own_profile()
        record = AttendanceModel.objects.select_related("staff", "branch", "shift__branch__business").filter(
            staff=staff, clock_out__isnull=True
        ).first()
        shift = record.shift if record and record.shift else next_shift(staff)
        return api_response(success=True, message="Data retrieved successfully", data={
            "on_duty": record is not None,
            "attendance": AttendanceSerializer(record).data if record else None,
            "shift": ShiftSerializer(shift).data if shift else None,
        })

    @extend_schema(parameters=[AttendanceSummaryQuerySerializer], responses={200: OpenApiTypes.OBJECT})
    @action(detail=False, methods=("get",), url_path="summary")
    def summary(self, request, *args, **kwargs):
        user = request.user
        if user.role != User.Role.SUPER_ADMIN and not can_manage(user):
            raise PermissionDenied("Only business admins and branch managers can see the attendance summary.")
        query = AttendanceSummaryQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data
        if user.role == User.Role.SUPER_ADMIN and not params.get("branch_id"):
            raise serializers.ValidationError({"branch_id": "Super admins must choose a branch_id."})
        return api_response(success=True, message="Attendance summary retrieved successfully",
                            data=attendance_summary(user, params))
