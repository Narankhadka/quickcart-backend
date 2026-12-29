from rest_framework import serializers

from .models import Order, OrderItem, OrderStatusHistory


class CheckoutSerializer(serializers.Serializer):
    address = serializers.CharField(max_length=200)
    area = serializers.CharField(max_length=80)


class OrderItemSerializer(serializers.ModelSerializer):
    line_total = serializers.DecimalField(
        max_digits=18,
        decimal_places=2,
        read_only=True,
    )

    class Meta:
        model = OrderItem
        fields = [
            "id",
            "product_name",
            "unit_price",
            "quantity",
            "line_total",
        ]
        read_only_fields = fields


class OrderSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)

    warehouse_name = serializers.CharField(
        source="warehouse.name",
        read_only=True,
    )

    class Meta:
        model = Order
        fields = [
            "id",
            "status",
            "warehouse_name",
            "address",
            "area",
            "total",
            "items",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class WarehouseOrderItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderItem
        fields = [
            "id",
            "product_name",
            "quantity",
        ]
        read_only_fields = fields


class WarehouseOrderSerializer(serializers.ModelSerializer):
    items = WarehouseOrderItemSerializer(many=True, read_only=True)
    rider_id = serializers.IntegerField(read_only=True, allow_null=True)

    class Meta:
        model = Order
        fields = [
            "id",
            "status",
            "rider_id",
            "items",
            "created_at",
            "updated_at",
        ]

        read_only_fields = fields


class AssignRiderSerializer(serializers.Serializer):
    rider_id = serializers.IntegerField(min_value=1)


class RiderOrderSerializer(serializers.ModelSerializer):
    items = WarehouseOrderItemSerializer(many=True, read_only=True)

    warehouse_name = serializers.CharField(source="warehouse.name", read_only=True)

    class Meta:
        model = Order
        fields = ["id", "status", "warehouse_name", "address", "area", "items", "created_at"]
        read_only_fields = fields


class FailedDeliverySerializer(serializers.Serializer):
    failure_reason = serializers.ChoiceField(
        choices=OrderStatusHistory.FailureReason.choices,
    )
