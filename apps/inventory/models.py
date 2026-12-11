from django.conf import settings
from django.db import models

# Create your models here.


class Warehouse(models.Model):
    name = models.CharField(max_length=80, unique=True)
    area = models.CharField(max_length=80)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class Inventory(models.Model):
    warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.PROTECT,
    )
    product_id: int
    product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.PROTECT,
    )
    available = models.PositiveIntegerField(default=0)
    reserved = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["warehouse", "product"],
                name="unique_warehouse_product",
            )
        ]

    def __str__(self):
        return f"{self.product} - {self.warehouse}"


class StockMovement(models.Model):
    class Type(models.TextChoices):
        STOCK_IN = "stock_in"
        RESERVED = "reserved"
        RELEASED = "released"
        DISPATCHED = "dispatched"
        RETURNED = "returned"

    inventory = models.ForeignKey(
        Inventory,
        on_delete=models.PROTECT,
        related_name="movements",
    )
    type = models.CharField(max_length=20, choices=Type.choices)
    quantity = models.PositiveIntegerField()
    reason = models.CharField(max_length=120, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
    )
    created_at = models.DateTimeField(auto_now_add=True)
