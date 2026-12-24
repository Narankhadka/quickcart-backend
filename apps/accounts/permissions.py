from rest_framework import permissions


class IsAdminRoleOrReadOnly(permissions.BasePermission):
    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return True
        return request.user.is_authenticated and request.user.role == "admin"


class IsCustomer(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role == "customer"


class IsWarehousePacker(permissions.BasePermission):
    message = "Only assigned warehouse packer can access this resource."

    def has_permission(self, request, view):
        user = request.user

        return (
            user.is_authenticated
            and user.role == "packer"
            and user.warehouse_id is not None
            and user.warehouse.is_active
        )


class IsRider(permissions.BasePermission):
    message = "Only active riders can access this resource"

    def has_permission(self, request, view):
        user = request.user

        return user.is_authenticated and user.is_active and user.role == "rider"
