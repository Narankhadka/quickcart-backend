from django.contrib import admin

from .models import Cart, CartItem

# Register your models here.


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Cart)
class CartAdmin(ReadOnlyAdmin):
    list_display = ("customer", "created_at", "updated_at")
    search_fields = ("customer__email",)


@admin.register(CartItem)
class CartItemAdmin(ReadOnlyAdmin):
    list_display = ("id", "cart", "product", "quantity")
    search_fields = ("cart__customer__email", "product__name")
