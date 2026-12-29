from django.conf import settings
from django.db import models

# Create your models here.


class Order(models.Model):
    class Status(models.TextChoices):
        CONFIRMED = "confirmed", "Confirmed"
        PREPARING = "preparing", "Preparing"
        READY = "ready", "Ready"
        OUT_FOR_DELIVERY = "out_for_delivery", "Out for delivery"
        DELIVERED = "delivered", "Delivered"
        CANCELLED = "cancelled", "Cancelled"
        DELIVERY_FAILED = "delivery_failed", "Delivery failed"
        RETURNED = "returned", "Returned"

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="orders",
    )

    warehouse = models.ForeignKey(
        "inventory.Warehouse",
        on_delete=models.PROTECT,
        related_name="orders",
    )

    rider = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="deliveries",
        null=True,
        blank=True,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.CONFIRMED,
    )

    address = models.CharField(max_length=200)
    area = models.CharField(max_length=80)

    total = models.DecimalField(
        max_digits=18,
        decimal_places=2,
    )

    idempotency_key = models.CharField(max_length=64)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-id"]

        indexes = [
            models.Index(fields=["warehouse", "status"]),
        ]

        constraints = [
            models.UniqueConstraint(
                fields=["customer", "idempotency_key"],
                name="unique_order_request",
            ),
            models.CheckConstraint(
                condition=models.Q(total__gt=0),
                name="order_total_positive",
            ),
        ]

    def __str__(self):
        return f"Order #{self.pk} - {self.status}"


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    inventory = models.ForeignKey(
        "inventory.Inventory",
        on_delete=models.PROTECT,
        related_name="order_items",
    )
    product_name = models.CharField(max_length=120)

    unit_price = models.DecimalField(
        max_digits=18,
        decimal_places=2,
    )
    quantity = models.PositiveIntegerField()

    class Meta:
        ordering = ["id"]

        constraints = [
            models.UniqueConstraint(
                fields=["order", "inventory"],
                name="unique_order_inventory",
            ),
            models.CheckConstraint(
                condition=models.Q(quantity__gt=0),
                name="order_item_quantity_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(unit_price__gt=0),
                name="order_item_price_positive",
            ),
        ]

    @property
    def line_total(self):
        return self.unit_price * self.quantity

    def __str__(self):
        return f"{self.product_name} x {self.quantity}"


class OrderStatusHistory(models.Model):
    class FailureReason(models.TextChoices):
        CUSTOMER_UNAVAILABLE = "customer_unavailable", "Customer unavailable"
        CUSTOMER_REFUSED = "customer_refused", "Customer refused"
        INCORRECT_ADDRESS = "incorrect_address", "Incorrect address"
        CUSTOMER_UNREACHABLE = "customer_unreachable", "Customer unreachable"
        OTHER = "other", "Other"

    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="history",
    )

    from_status = models.CharField(
        max_length=20,
        choices=Order.Status.choices,
        blank=True,
        default="",
    )

    to_status = models.CharField(
        max_length=20,
        choices=Order.Status.choices,
    )
    failure_reason = models.CharField(
        max_length=30,
        choices=FailureReason.choices,
        blank=True,
        default="",
    )

    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="order_status_changes",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"Order #{self.order_id}: {self.from_status} -> {self.to_status}"
