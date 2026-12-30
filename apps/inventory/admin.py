from django.contrib import admin

from .models import Inventory, StockMovement, Warehouse

# Register your models here.


@admin.register(Warehouse)
class WarehouseAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "area", "is_active")
    search_fields = ("name", "area")
    list_filter = ("is_active",)


@admin.register(Inventory)
class InventoryAdmin(admin.ModelAdmin):
    list_display = ("product", "warehouse", "available", "reserved")
    list_filter = ("warehouse",)
    search_fields = ("product__name", "product__sku")
    readonly_fields = ("available", "reserved")

    def has_change_permission(self, request, obj=None):
        # Prevent changes that could affect existing orders and stock history.
        return False


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ("inventory", "type", "quantity", "created_by", "created_at")
    list_filter = ("type", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
