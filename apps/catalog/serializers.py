from rest_framework import serializers

from .models import Category, Product
from .validators import validate_product_details


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ("id", "name")


class CategoryListResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = CategorySerializer(many=True)


class ProductSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(
        source="category.name",
        read_only=True,
    )
    brand_name = serializers.CharField(
        source="brand.name",
        read_only=True,
        allow_null=True,
    )
    image = serializers.ImageField(
        read_only=True,
        allow_null=True,
        use_url=True,
    )
    discount_amount = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        read_only=True,
    )
    discount_percentage = serializers.DecimalField(
        max_digits=5,
        decimal_places=2,
        read_only=True,
    )

    class Meta:
        model = Product
        fields = (
            "id",
            "sku",
            "name",
            "category",
            "category_name",
            "brand",
            "brand_name",
            "description",
            "image",
            "size",
            "unit",
            "price",
            "mrp",
            "discount_amount",
            "discount_percentage",
            "is_active",
            "created_at",
            "updated_at",
        )

    def update(self, instance, validated_data):
        # Update only submitted fields to preserve concurrent changes.
        for field, value in validated_data.items():
            setattr(instance, field, value)

        instance.save(update_fields=[*validated_data, "updated_at"])
        instance.refresh_from_db()

        return instance

    def validate(self, attrs):
        validate_product_details(
            price=attrs.get("price", getattr(self.instance, "price", None)),
            mrp=attrs.get("mrp", getattr(self.instance, "mrp", None)),
            size=attrs.get("size", getattr(self.instance, "size", None)),
            unit=attrs.get("unit", getattr(self.instance, "unit", "")),
        )
        return attrs


class ProductListResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = ProductSerializer(many=True)
