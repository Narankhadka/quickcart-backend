from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import UserChangeForm

from apps.orders.services import is_rider_busy

from .models import User


class AdminUserChangeForm(UserChangeForm):
    def clean(self):
        data = super().clean()

        # Lock the user row to prevent concurrent rider assignment.
        user = User.objects.select_for_update().get(pk=self.instance.pk)

        # Skip restrictions when the user has no active delivery.
        if not is_rider_busy(rider=user):
            return data

        if "warehouse" in data:
            warehouse = data["warehouse"]
            new_id = warehouse.pk if warehouse else None

            if user.warehouse_id != new_id:
                self.add_error(
                    "warehouse",
                    "Cannot transfer a rider with an active order.",
                )

        if "role" in data and data["role"] != user.role:
            self.add_error(
                "role",
                "Cannot change a rider's role during an active order.",
            )

        if user.is_active and data.get("is_active") is False:
            self.add_error(
                "is_active",
                "Cannot deactivate a rider with an active order.",
            )

        return data


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    form = AdminUserChangeForm
    ordering = ["email"]
    list_display = ["email", "role", "warehouse", "is_active"]
    search_fields = ["email"]

    fieldsets = [
        (None, {"fields": ["email", "password", "role"]}),
        ("warehouse", {"fields": ["warehouse"]}),
        ("Permissions", {"fields": ["is_active", "is_staff", "is_superuser"]}),
    ]
    add_fieldsets = [
        (None, {"fields": ["email", "password1", "password2", "role", "warehouse"]}),
    ]
