from django.db import models
from django.contrib.auth.models import AbstractUser
from django.contrib.auth.base_user import BaseUserManager


# Create your models here.

class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self,email,password=None, **extra):
        if not email:
            raise ValueError("Email is required")
        user = self.model(
            email = self.normalize_email(email).lower(),
            **extra
        )
        user.set_password(password)
        user.save(using = self._db)
        return user

    def create_superuser(self,email,password=None, **extra):
        extra.setdefault("is_staff",True)
        extra.setdefault("is_superuser",True)
        extra.setdefault("role","admin")

        return self.create_user(email, password, **extra)

class User(AbstractUser):
    class Role(models.TextChoices):
        CUSTOMER = "customer"
        ADMIN = "admin"
        PACKER = "packer"
        RIDER = "rider"

    role = models.CharField(max_length=10,choices=Role.choices,default=Role.CUSTOMER)

    username = None

    email = models.EmailField(unique=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager() # pyright: ignore[reportAssignmentType]
