from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import UserChangeForm
from django.core.exceptions import ValidationError

from apps.orders.services import is_rider_busy

from .models import User


class AdminUserChangeForm(UserChangeForm):
    def clean_warehouse(self):
        warehouse = self.cleaned_data["warehouse"]
        new_id = warehouse.pk if warehouse else None

        # Lock the user row until the admin transaction finishes.
        user = User.objects.select_for_update().get(pk=self.instance.pk)

        if user.warehouse_id != new_id and is_rider_busy(rider=user):
            raise ValidationError("Cannot transfer a rider with an active order.")

        return warehouse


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
