from django.contrib import admin

from .models import Brand, Category, Product


@admin.register(Brand)
class BrandAdmin(admin.ModelAdmin):
    list_display = ("id", "name")
    search_fields = ("name",)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("id", "name")
    search_fields = ("name",)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "sku",
        "name",
        "category",
        "brand",
        "size",
        "unit",
        "price",
        "mrp",
        "is_active",
    )

    search_fields = ("name", "sku", "brand__name")

    list_filter = ("category", "brand", "is_active")

    list_select_related = ("category", "brand")

    readonly_fields = ("created_at", "updated_at")

    fieldsets = (
        (
            "Product Information",
            {
                "fields": (
                    "sku",
                    "name",
                    "category",
                    "brand",
                    "description",
                )
            },
        ),
        (
            "Packaging",
            {
                "fields": ("size", "unit"),
            },
        ),
        (
            "Pricing",
            {
                "fields": ("price", "mrp"),
            },
        ),
        (
            "Status",
            {
                "fields": ("is_active",),
            },
        ),
        (
            "Timestamps",
            {
                "fields": ("created_at", "updated_at"),
            },
        ),
    )
