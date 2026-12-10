from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models

# Create your models here.


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra):
        if not email:
            raise ValueError("Email is required")
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra):
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        extra.setdefault("role", "admin")

        return self.create_user(email, password, **extra)


class User(AbstractUser):
    class Role(models.TextChoices):
        CUSTOMER = "customer"
        ADMIN = "admin"
        PACKER = "packer"
        RIDER = "rider"

    role = models.CharField(max_length=10, choices=Role.choices, default=Role.CUSTOMER)

    username = None

    email = models.EmailField(unique=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []
    warehouse_id = int | None

    warehouse = models.ForeignKey(
        "inventory.Warehouse", on_delete=models.PROTECT, null=True, blank=True, related_name="staff"
    )

    objects = UserManager()  # pyright: ignore[reportAssignmentType]

    def clean(self):
        super().clean()

        if self.role == self.Role.CUSTOMER and self.warehouse_id:
            raise ValidationError({"warehouse": "Customer cannot be assigned to a warehouse."})
        if self.role in (self.Role.PACKER, self.Role.RIDER):
            if not self.warehouse_id:
                raise ValidationError({"warehouse": "Warehouse assignment is required"})
