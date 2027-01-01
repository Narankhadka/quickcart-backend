from django import forms
from django.contrib import admin
from django.core.files.uploadedfile import UploadedFile

from .images import prepare_product_image
from .models import Brand, Category, Product


@admin.register(Brand)
class BrandAdmin(admin.ModelAdmin):
    list_display = ("id", "name")
    search_fields = ("name",)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("id", "name")
    search_fields = ("name",)


class ProductAdminForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = "__all__"

    def clean_image(self):
        image = self.cleaned_data["image"]

        # Process only newly uploaded images.
        if isinstance(image, UploadedFile):
            return prepare_product_image(image)

        return image


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    form = ProductAdminForm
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
                    "image",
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
