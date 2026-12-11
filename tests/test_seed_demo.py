import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.accounts.models import User
from apps.catalog.models import Category, Product
from apps.inventory.models import Inventory, StockMovement, Warehouse

pytestmark = pytest.mark.django_db

DEMO_PASSWORD = "DemoTestPass123!"


@pytest.fixture
def seed_demo(settings, monkeypatch):
    settings.DEBUG = True
    monkeypatch.setenv("QUICKCART_DEMO_PASSWORD", DEMO_PASSWORD)

    def run():
        call_command("seed_demo")

    return run


# ==================== DATA CREATION ====================


def test_seed_demo_creates_data(seed_demo):
    seed_demo()

    assert Category.objects.count() == 5
    assert Product.objects.count() == 20
    assert Warehouse.objects.count() == 3
    assert User.objects.count() == 9
    assert Inventory.objects.count() == 60
    assert StockMovement.objects.count() == 60

    assert Inventory.objects.filter(available=100).count() == 60
    assert Inventory.objects.filter(reserved=0).count() == 60


# ==================== USER PASSWORD ====================


def test_demo_password_is_hashed(seed_demo):
    seed_demo()

    for user in User.objects.all():
        assert user.password != DEMO_PASSWORD
        assert user.check_password(DEMO_PASSWORD)


# ==================== WAREHOUSE ASSIGNMENT ====================


def test_demo_user_roles(seed_demo):
    seed_demo()

    assert User.objects.filter(role="admin").count() == 1
    assert User.objects.filter(role="customer").count() == 2
    assert User.objects.filter(role="packer").count() == 3
    assert User.objects.filter(role="rider").count() == 3

    assert (
        User.objects.filter(
            role__in=["packer", "rider"],
            warehouse__isnull=True,
        ).count()
        == 0
    )

    assert (
        User.objects.filter(
            role="customer",
            warehouse__isnull=False,
        ).count()
        == 0
    )


# ==================== IDEMPOTENCY ====================


def test_seed_demo_is_idempotent(seed_demo):
    seed_demo()
    seed_demo()

    assert Category.objects.count() == 5
    assert Product.objects.count() == 20
    assert Warehouse.objects.count() == 3
    assert User.objects.count() == 9
    assert Inventory.objects.count() == 60
    assert StockMovement.objects.count() == 60

    assert Inventory.objects.filter(available=100).count() == 60


# ==================== EXISTING STOCK ====================


def test_seed_preserves_existing_stock(seed_demo):
    seed_demo()

    inventory = Inventory.objects.first()
    assert inventory is not None

    inventory.available = 75
    inventory.reserved = 25
    inventory.save(update_fields=["available", "reserved"])

    seed_demo()

    inventory.refresh_from_db()

    assert inventory.available == 75
    assert inventory.reserved == 25


# ==================== EXISTING PASSWORD ====================


def test_seed_preserves_existing_password(seed_demo, monkeypatch):
    seed_demo()

    monkeypatch.setenv(
        "QUICKCART_DEMO_PASSWORD",
        "AnotherPassword123!",
    )

    seed_demo()

    user = User.objects.get(email="admin@quickcart.test")

    assert user.check_password(DEMO_PASSWORD)
    assert not user.check_password("AnotherPassword123!")


# ==================== PRODUCTION PROTECTION ====================


def test_seed_demo_rejects_debug_false(settings, monkeypatch):
    settings.DEBUG = False
    monkeypatch.setenv("QUICKCART_DEMO_PASSWORD", DEMO_PASSWORD)

    with pytest.raises(CommandError):
        call_command("seed_demo")

    assert User.objects.count() == 0
    assert Product.objects.count() == 0
    assert Inventory.objects.count() == 0
