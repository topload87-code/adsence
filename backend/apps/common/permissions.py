from rest_framework.permissions import BasePermission, SAFE_METHODS

from apps.common.exceptions import AuthenticationRequired


class AuthenticatedPermission(BasePermission):
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            raise AuthenticationRequired()
        return True


class IsStaffWithPermission(BasePermission):
    message = 'You do not have permission to perform this staff action.'

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            raise AuthenticationRequired()
        permission = getattr(view, 'required_permission', None)
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.is_staff
            and permission
            and request.user.has_perm(permission)
        )


class ReadOnlyOrStaff(BasePermission):
    def has_permission(self, request, view):
        return bool(request.method in SAFE_METHODS or (
            request.user and request.user.is_authenticated and request.user.is_staff
        ))


class IsOwnerOrStaff(BasePermission):
    def has_object_permission(self, request, view, obj):
        owner_id = getattr(obj, 'user_id', None) or getattr(obj, 'owner_id', None)
        permission = getattr(view, 'staff_object_permission', None)
        return bool(
            owner_id == request.user.id
            or (
                permission
                and request.user.is_staff
                and request.user.has_perm(permission)
            )
        )
