from rest_framework import serializers

from apps.catalog.models import Product


class StockInSerializer(serializers.Serializer):
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.all())
    quantity = serializers.IntegerField(
        min_value=1,
        max_value=10000,
    )
