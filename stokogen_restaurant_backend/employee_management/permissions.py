from rest_framework.permissions import BasePermission, SAFE_METHODS

from users_auth.models import User


class StaffPermission(BasePermission):
    message = "Only business admins or assigned branch managers can manage staff."

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if request.method in SAFE_METHODS and user.role == User.Role.SUPER_ADMIN:
            return True
        if user.role == User.Role.BUSINESS_ADMIN:
            return hasattr(user, "business_owner")
        return user.role == User.Role.MANAGER and user.managed_branches.filter(
            business__isnull=False
        ).exists()
