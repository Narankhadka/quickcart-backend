from rest_framework import serializers

from apps.catalog.models import Product


class StockInSerializer(serializers.Serializer):
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.all())
    quantity = serializers.IntegerField(
        min_value=1,
        max_value=10000,
    )


class StockInResponseSerializer(serializers.Serializer):
    message = serializers.CharField()
    warehouse = serializers.IntegerField()
    product = serializers.IntegerField()
    available = serializers.IntegerField()
    reserved = serializers.IntegerField()
