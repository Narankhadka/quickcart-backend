from django.contrib import admin

from .models import Order, OrderItem, OrderStatusHistory


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0

    readonly_fields = (
        "inventory",
        "product_name",
        "unit_price",
        "quantity",
        "line_total",
    )


class OrderStatusHistoryInline(admin.TabularInline):
    model = OrderStatusHistory

    extra = 0

    readonly_fields = (
        "from_status",
        "to_status",
        "changed_by",
        "created_at",
    )

    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "customer",
        "warehouse",
        "status",
        "total",
        "created_at",
    )

    list_filter = (
        "status",
        "warehouse",
    )

    search_fields = ("customer__email",)

    list_select_related = (
        "customer",
        "warehouse",
    )

    inlines = [
        OrderItemInline,
        OrderStatusHistoryInline,
    ]
    readonly_fields = (
        "customer",
        "warehouse",
        "rider",
        "status",
        "address",
        "area",
        "total",
        "idempotency_key",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False
