from decimal import ROUND_HALF_UP, Decimal

from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Floor

from .validators import validate_product_details


class Category(models.Model):
    name = models.CharField(max_length=80, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Brand(models.Model):
    name = models.CharField(max_length=100, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Product(models.Model):
    class Unit(models.TextChoices):
        GRAM = "g", "Gram"
        KILOGRAM = "kg", "Kilogram"
        MILLILITER = "ml", "Milliliter"
        LITER = "l", "Liter"
        PIECE = "pcs", "Pieces"

    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="products",
    )
    brand = models.ForeignKey(
        Brand,
        on_delete=models.PROTECT,
        related_name="products",
        null=True,
        blank=True,
    )

    sku = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    image = models.ImageField(
        upload_to="products/",
        blank=True,
    )

    size = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
    )

    unit = models.CharField(
        max_length=10,
        choices=Unit.choices,
        blank=True,
    )
    price = models.DecimalField(max_digits=10, decimal_places=2)
    mrp = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(
        auto_now_add=True,
        null=True,
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]
        indexes = [models.Index(fields=["category", "is_active"])]
        constraints = [
            models.CheckConstraint(
                condition=Q(price__gt=0),
                name="price_positive",
            ),
            models.CheckConstraint(
                condition=Q(mrp__isnull=True) | Q(mrp__gte=F("price")),
                name="product_mrp_gte_price",
            ),
            models.CheckConstraint(
                condition=Q(size__isnull=True) | Q(size__gt=0),
                name="product_size_positive",
            ),
            models.CheckConstraint(
                condition=(Q(size__isnull=True, unit="") | (Q(size__isnull=False) & ~Q(unit=""))),
                name="product_size_unit_together",
            ),
            models.CheckConstraint(
                condition=~Q(unit="pcs") | Q(size=Floor(F("size"))),
                name="product_whole_pieces",
            ),
        ]

    def clean(self):
        super().clean()

        validate_product_details(
            price=self.price,
            mrp=self.mrp,
            size=self.size,
            unit=self.unit,
        )

    @property
    def discount_amount(self) -> Decimal:
        if self.mrp is None:
            return Decimal("0.00")

        return self.mrp - self.price

    @property
    def discount_percentage(self) -> Decimal:
        if not self.mrp:
            return Decimal("0.00")

        return (self.discount_amount / self.mrp * Decimal("100")).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP,
        )

    def __str__(self) -> str:
        return self.name
