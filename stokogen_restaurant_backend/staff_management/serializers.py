from django.utils import timezone
from rest_framework import serializers

from branches.models import BranchModel
from core.access import staff_branch_ids
from staff_management.attendance import managed_branches, manageable_staff, overlapping_attendance, overlapping_shifts
from staff_management.models import AttendanceModel, ShiftModel, StaffModel
from users_auth.account_emails import send_login_details, set_temporary_password
from users_auth.models import User


class StaffSerializer(serializers.ModelSerializer):
    business_id = serializers.UUIDField(read_only=True)
    branch_id = serializers.PrimaryKeyRelatedField(
        source="branch", queryset=BranchModel.objects.all(), required=False, allow_null=True
    )
    user_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = StaffModel
        fields = (
            "id", "user_id", "full_name", "business_id", "branch_id", "email",
            "phone", "join_date", "role", "status", "created_at", "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate(self, attrs):
        user = self.context["request"].user
        branch = attrs.get("branch", getattr(self.instance, "branch", None))
        if user.role == User.Role.BUSINESS_ADMIN:
            business = user.business_owner
            if branch and branch.business_id != business.pk:
                raise serializers.ValidationError({"branch_id": "Branch must belong to your business."})
        else:
            if not branch or branch.pk not in staff_branch_ids(user):
                raise serializers.ValidationError({"branch_id": "Select a branch that you manage."})
            role = attrs.get("role", getattr(self.instance, "role", None))
            if StaffModel.Role.BUSINESS_ADMIN in (role, getattr(self.instance, "role", None)):
                raise serializers.ValidationError({"role": "Only the business admin can create or change business admin accounts."})
            business = branch.business

        if self.instance and self.instance.business_id != business.pk:
            raise serializers.ValidationError({"branch_id": "Staff cannot be moved to another business."})

        email = attrs.get("email", getattr(self.instance, "email", None))
        duplicate = StaffModel.objects.filter(business=business, email__iexact=email)
        if self.instance:
            duplicate = duplicate.exclude(pk=self.instance.pk)
        if duplicate.exists():
            raise serializers.ValidationError({"email": "Staff with this email already exists in this business."})

        user_duplicate = User.objects.filter(email__iexact=email) | User.objects.filter(username__iexact=email)
        if self.instance and self.instance.user_id:
            user_duplicate = user_duplicate.exclude(pk=self.instance.user_id)
        if user_duplicate.exists():
            raise serializers.ValidationError({"email": "A user with this email already exists."})

        attrs["business"] = business
        return attrs

    def create(self, validated_data):
        email = validated_data["email"]
        role = validated_data.get("role", StaffModel.Role.WAITER)
        status = validated_data.get("status", "active")
        user = User(email=email, username=email, role=role, is_active=status == "active")
        password = set_temporary_password(user)
        user.save()
        staff = StaffModel.objects.create(user=user, **validated_data)
        send_login_details(user, password, staff.business.name, staff.get_role_display().lower())
        return staff

    def update(self, instance, validated_data):
        staff = super().update(instance, validated_data)
        if staff.user_id:
            update_fields = []
            if staff.user.email != staff.email:
                staff.user.email = staff.email
                staff.user.username = staff.email
                update_fields.extend(("email", "username"))
            if staff.user.role != staff.role:
                staff.user.role = staff.role
                update_fields.append("role")
            is_active = staff.status == "active"
            if staff.user.is_active != is_active:
                staff.user.is_active = is_active
                update_fields.append("is_active")
            if update_fields:
                staff.user.save(update_fields=update_fields)
        return staff


class StaffLiteSerializer(serializers.ModelSerializer):
    class Meta:
        model = StaffModel
        fields = ("id", "full_name", "role")


def _check_branch(user, branch, staff):
    if not managed_branches(user).filter(pk=branch.pk).exists():
        raise serializers.ValidationError({"branch_id": "Select a branch that you manage."})
    if branch.business_id != staff.business_id:
        raise serializers.ValidationError({"branch_id": "The branch must belong to the staff member's business."})


class ShiftSerializer(serializers.ModelSerializer):
    staff = StaffLiteSerializer(read_only=True)
    staff_id = serializers.PrimaryKeyRelatedField(source="staff", queryset=StaffModel.objects.select_related("branch"), write_only=True)
    branch_id = serializers.PrimaryKeyRelatedField(
        source="branch", queryset=BranchModel.objects.select_related("business"), required=False,
    )
    # In the branch's local time, like date/start_time/end_time.
    starts_at = serializers.SerializerMethodField()
    ends_at = serializers.SerializerMethodField()
    scheduled_minutes = serializers.IntegerField(read_only=True)

    class Meta:
        model = ShiftModel
        fields = (
            "id", "staff", "staff_id", "branch_id", "date", "start_time", "end_time", "break_minutes", "note",
            "starts_at", "ends_at", "scheduled_minutes", "created_at", "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def get_starts_at(self, obj) -> str:
        return obj.starts_at.isoformat()

    def get_ends_at(self, obj) -> str:
        return obj.ends_at.isoformat()

    def validate_staff_id(self, staff):
        if not manageable_staff(self.context["request"].user).filter(pk=staff.pk).exists():
            raise serializers.ValidationError("Select a staff member that you manage.")
        if staff.status != "active":
            raise serializers.ValidationError("This staff member is inactive.")
        return staff

    def validate(self, attrs):
        staff = attrs.get("staff", getattr(self.instance, "staff", None))
        branch = attrs.get("branch") or getattr(self.instance, "branch", None) or staff.branch
        if not branch:
            raise serializers.ValidationError({"branch_id": "This staff member has no branch. Choose a branch_id."})
        _check_branch(self.context["request"].user, branch, staff)
        attrs["branch"] = branch
        shift = ShiftModel(
            staff=staff, branch=branch,
            date=attrs.get("date", getattr(self.instance, "date", None)),
            start_time=attrs.get("start_time", getattr(self.instance, "start_time", None)),
            end_time=attrs.get("end_time", getattr(self.instance, "end_time", None)),
            break_minutes=attrs.get("break_minutes", getattr(self.instance, "break_minutes", 0)),
        )
        if shift.start_time == shift.end_time:
            raise serializers.ValidationError({"end_time": "The shift must end after it starts."})
        if shift.break_minutes >= (shift.ends_at - shift.starts_at).total_seconds() // 60:
            raise serializers.ValidationError({"break_minutes": "The break must be shorter than the shift."})
        clash = overlapping_shifts(staff, shift.starts_at, shift.ends_at, exclude_pk=getattr(self.instance, "pk", None))
        if clash:
            other = clash[0]
            raise serializers.ValidationError({
                "start_time": f"{staff.full_name} already has a shift on {other.date} from {other.start_time:%H:%M} to {other.end_time:%H:%M}."
            })
        return attrs


class ShiftBulkSerializer(serializers.Serializer):
    """The same shift for several staff members on several dates, created together or not at all."""
    staff_ids = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=100)
    dates = serializers.ListField(child=serializers.DateField(), min_length=1, max_length=31)
    branch_id = serializers.UUIDField(required=False)
    start_time = serializers.TimeField()
    end_time = serializers.TimeField()
    break_minutes = serializers.IntegerField(min_value=0, default=0)
    note = serializers.CharField(required=False, allow_blank=True, default="")

    def validate(self, attrs):
        common = {key: attrs[key] for key in ("start_time", "end_time", "break_minutes", "note")}
        if attrs.get("branch_id"):
            common["branch_id"] = attrs["branch_id"]
        shifts, errors = [], []
        for staff_id in dict.fromkeys(attrs["staff_ids"]):
            for date in sorted(set(attrs["dates"])):
                row = ShiftSerializer(data={**common, "staff_id": staff_id, "date": date}, context=self.context)
                if not row.is_valid():
                    errors.append({"staff_id": str(staff_id), "date": str(date), "errors": row.errors})
                    continue
                # Shifts in this request must not overlap each other either.
                new = ShiftModel(**row.validated_data)
                if any(other.staff == new.staff and other.starts_at < new.ends_at and new.starts_at < other.ends_at for other in shifts):
                    errors.append({"staff_id": str(staff_id), "date": str(date), "errors": {"date": ["Overlaps another shift in this request."]}})
                else:
                    shifts.append(new)
        if errors:
            raise serializers.ValidationError({"shifts": errors})
        attrs["shifts"] = shifts
        return attrs


class AttendanceSerializer(serializers.ModelSerializer):
    """Admins and managers enter or correct records by hand, with a note; staff use clock-in and clock-out."""
    staff = StaffLiteSerializer(read_only=True)
    staff_id = serializers.PrimaryKeyRelatedField(source="staff", queryset=StaffModel.objects.select_related("branch"), write_only=True)
    branch_id = serializers.PrimaryKeyRelatedField(
        source="branch", queryset=BranchModel.objects.select_related("business"), required=False,
    )
    shift_id = serializers.PrimaryKeyRelatedField(
        source="shift", queryset=ShiftModel.objects.select_related("branch__business"), required=False, allow_null=True,
    )
    note = serializers.CharField(allow_blank=False)
    worked_minutes = serializers.IntegerField(read_only=True)
    late_minutes = serializers.IntegerField(read_only=True)
    left_early_minutes = serializers.IntegerField(read_only=True)
    is_open = serializers.SerializerMethodField()
    created_by = serializers.EmailField(source="created_by.email", read_only=True, default=None)
    updated_by = serializers.EmailField(source="updated_by.email", read_only=True, default=None)

    class Meta:
        model = AttendanceModel
        fields = (
            "id", "staff", "staff_id", "branch_id", "shift_id", "clock_in", "clock_out", "source", "note",
            "worked_minutes", "late_minutes", "left_early_minutes", "is_open",
            "created_by", "updated_by", "created_at", "updated_at",
        )
        read_only_fields = ("id", "source", "created_at", "updated_at")

    def get_is_open(self, obj) -> bool:
        return obj.clock_out is None

    def validate_staff_id(self, staff):
        if self.instance and staff != self.instance.staff:
            raise serializers.ValidationError("A record cannot be moved to another staff member.")
        if not manageable_staff(self.context["request"].user).filter(pk=staff.pk).exists():
            raise serializers.ValidationError("Select a staff member that you manage.")
        return staff

    def validate(self, attrs):
        staff = attrs.get("staff", getattr(self.instance, "staff", None))
        shift = attrs["shift"] if "shift" in attrs else getattr(self.instance, "shift", None)
        if shift and shift.staff_id != staff.pk:
            raise serializers.ValidationError({"shift_id": "This shift belongs to another staff member."})
        branch = attrs.get("branch") or (shift.branch if shift else None) or getattr(self.instance, "branch", None) or staff.branch
        if not branch:
            raise serializers.ValidationError({"branch_id": "This staff member has no branch. Choose a branch_id."})
        _check_branch(self.context["request"].user, branch, staff)
        attrs["branch"] = branch

        clock_in = attrs.get("clock_in", getattr(self.instance, "clock_in", None))
        clock_out = attrs["clock_out"] if "clock_out" in attrs else getattr(self.instance, "clock_out", None)
        now = timezone.now()
        if clock_in > now or (clock_out and clock_out > now):
            raise serializers.ValidationError({"clock_in": "Attendance times cannot be in the future."})
        if clock_out and clock_out < clock_in:
            raise serializers.ValidationError({"clock_out": "clock_out must be after clock_in."})
        clash = overlapping_attendance(staff, clock_in, clock_out, exclude_pk=getattr(self.instance, "pk", None)).first()
        if clash:
            raise serializers.ValidationError({"clock_in": f"This overlaps another attendance record from {clash.clock_in.isoformat()}."})
        return attrs


class ClockSerializer(serializers.Serializer):
    note = serializers.CharField(required=False, allow_blank=True, default="")


class AttendanceSummaryQuerySerializer(serializers.Serializer):
    date_from = serializers.DateField()
    date_to = serializers.DateField()
    branch_id = serializers.UUIDField(required=False)
    staff_id = serializers.UUIDField(required=False)

    def validate(self, attrs):
        if attrs["date_from"] > attrs["date_to"]:
            raise serializers.ValidationError({"date_from": "date_from cannot be after date_to."})
        if (attrs["date_to"] - attrs["date_from"]).days > 92:
            raise serializers.ValidationError({"date_to": "The date range cannot be longer than 93 days."})
        return attrs
