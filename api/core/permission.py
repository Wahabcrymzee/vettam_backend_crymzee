from django.contrib.auth import get_user_model
from rest_framework import permissions

User = get_user_model()


class IsEmployee(permissions.BasePermission):
    message = {"permission": ["You don't have permissions"]}

    def has_permission(self, request, view):
        if not getattr(request.user, "role", False):
            return False
        return request.user.role == User.Role.EMPLOYEE


class IsEmployer(permissions.BasePermission):
    message = {"permission": ["You don't have permissions"]}

    def has_permission(self, request, view):
        if not getattr(request.user, "role", False):
            return False
        return request.user.role == User.Role.EMPLOYER


class IsEmployeeOrEmployer(permissions.BasePermission):
    message = {"permission": ["You don't have permissions"]}

    def has_permission(self, request, view):
        if not getattr(request.user, "role", False):
            return False
        return request.user.role in (User.Role.EMPLOYEE, User.Role.EMPLOYER)


class IsAdmin(permissions.BasePermission):
    message = {"permission": ["You don't have permissions"]}

    def has_permission(self, request, view):
        if not getattr(request.user, "role", False):
            return False
        return request.user.role == User.Role.ADMIN
