"""Who can use what.

Business admins can do everything in their business. Every staff role gets a set of areas, and only in its
own branches: a manager's assigned branch plus the branches they are set as branch manager of; for other
roles, the branch they are assigned to. Super admins can read everything and change nothing here.

Viewsets list the roles that may read and write with `read_roles` / `write_roles` (business admins are always
allowed), optionally per action with `action_roles`, and use `RoleAccess`.
"""
from django.db.models import Q
from rest_framework.permissions import SAFE_METHODS, BasePermission

from users_auth.models import User

R = User.Role

# Areas, as the staff roles that may use them.
MANAGE = frozenset({R.MANAGER})  # branch setup: tables, warehouses, menu, staff, shifts, attendance
ORDERS = frozenset({R.MANAGER, R.CASHIER})  # customers, reservations, orders, payments, receipts
KITCHEN = frozenset({R.MANAGER, R.KITCHEN})
INVENTORY = frozenset({R.MANAGER, R.INVENTORY_MANAGER})  # purchasing, suppliers, ingredients, recipes
WAREHOUSE = frozenset({R.MANAGER, R.INVENTORY_MANAGER, R.WAREHOUSE_INCHARGE})  # stock in the warehouses
MENU_READ = frozenset({R.MANAGER, R.CASHIER, R.KITCHEN, R.INVENTORY_MANAGER})
TABLES_READ = ORDERS
BRANCH_READ = frozenset({R.MANAGER, R.CASHIER, R.KITCHEN, R.INVENTORY_MANAGER, R.WAREHOUSE_INCHARGE})
WAREHOUSE_READ = WAREHOUSE
LIVE_UPDATES = ORDERS | KITCHEN  # the WebSocket carries order, kitchen and reservation changes
NOBODY = frozenset()  # business admins only


def business_of(user):
    """The business of a business admin, or of an active staff member."""
    if user.role == R.BUSINESS_ADMIN:
        return getattr(user, "business_owner", None)
    staff = active_staff(user)
    return staff.business if staff else None


def active_staff(user):
    staff = getattr(user, "staff_profile", None)
    return staff if staff and staff.status == "active" else None


def staff_branch_ids(user):
    """Branches a staff member works in; empty for business and super admins."""
    staff = active_staff(user)
    if not staff:
        return []
    ids = {staff.branch_id} if staff.branch_id else set()
    if staff.role == R.MANAGER:
        from branches.models import BranchModel

        ids |= set(BranchModel.objects.filter(branch_manager=staff, business_id=staff.business_id).values_list("pk", flat=True))
    return sorted(ids, key=str)


def has_role_access(user, roles):
    if not user or not user.is_authenticated:
        return False
    if user.role == R.BUSINESS_ADMIN:
        return business_of(user) is not None
    return user.role in roles and bool(staff_branch_ids(user))


def scope_to_user(queryset, user, branch_path="branch__"):
    """Records in the branches the user can see. `branch_path` is the lookup prefix to the branch."""
    if user.role == R.SUPER_ADMIN:
        return queryset
    if user.role == R.BUSINESS_ADMIN:
        business = business_of(user)
        return queryset.filter(**{f"{branch_path}business": business}) if business else queryset.none()
    ids = staff_branch_ids(user)
    return queryset.filter(**{f"{branch_path}id__in": ids}) if ids else queryset.none()


def branch_q(user, *branch_fields):
    """Q for records linked to any of the user's branches through one of `branch_fields` (e.g. from/to branch)."""
    ids = staff_branch_ids(user)
    query = Q(pk__in=[])
    for field in branch_fields:
        query |= Q(**{f"{field}_id__in": ids})
    return query


def can_use_branch(user, branch):
    """Whether the user may work with records of this branch."""
    if branch is None:
        return False
    if user.role == R.SUPER_ADMIN:
        return True
    if user.role == R.BUSINESS_ADMIN:
        business = business_of(user)
        return bool(business and branch.business_id == business.pk)
    return branch.pk in staff_branch_ids(user)


class RoleAccess(BasePermission):
    message = "Your role does not have access to this."

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        read = request.method in SAFE_METHODS
        if user.role == R.SUPER_ADMIN:
            return read
        action_roles = getattr(view, "action_roles", {})
        action = getattr(view, "action", None)
        if action in action_roles:
            roles = action_roles[action]
        elif read:
            roles = view.read_roles
        else:
            roles = getattr(view, "write_roles", view.read_roles)
        return has_role_access(user, roles)
