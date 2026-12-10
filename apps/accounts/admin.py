from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User

# Register your models here.


@admin.register(User)
class CustomUserAdmin(UserAdmin):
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
