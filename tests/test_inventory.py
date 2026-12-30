from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.urls import reverse

from apps.accounts.models import User
from apps.catalog.models import Category, Product
from apps.inventory.models import Inventory, StockMovement, Warehouse

pytestmark = pytest.mark.django_db


# ==================== FIXTURES ====================


@pytest.fixture
def warehouse():
    return Warehouse.objects.create(
        name="Thimi Warehouse",
        area="Thimi",
    )


@pytest.fixture
def product():
    category = Category.objects.create(name="Grocery")

    return Product.objects.create(
        category=category,
        sku="RICE-001",
        name="Rice",
        price=Decimal("150.00"),
    )


@pytest.fixture
def inventory(warehouse, product):
    return Inventory.objects.create(
        warehouse=warehouse,
        product=product,
    )


# ==================== WAREHOUSE TESTS ====================


def test_warehouse_creation(warehouse):
    assert warehouse.pk is not None
    assert warehouse.name == "Thimi Warehouse"
    assert warehouse.area == "Thimi"
    assert warehouse.is_active is True


def test_duplicate_warehouse_name(warehouse):
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Warehouse.objects.create(
                name=warehouse.name,
                area="Baneshwor",
            )


# ==================== STAFF ASSIGNMENT ====================


def test_staff_warehouse_assignment(warehouse):
    staff = User.objects.create_user(
        email="packer@example.com",
        role="packer",
        warehouse=warehouse,
    )

    assert staff.warehouse == warehouse
    assert warehouse.staff.filter(pk=staff.pk).exists()

    another_warehouse = Warehouse.objects.create(
        name="Baneshwor Warehouse",
        area="Baneshwor",
    )

    staff.warehouse = another_warehouse
    staff.save()
    staff.refresh_from_db()

    assert staff.warehouse == another_warehouse
    assert not warehouse.staff.filter(pk=staff.pk).exists()


@pytest.mark.parametrize(
    "role, assigned, valid",
    [
        ("customer", False, True),
        ("customer", True, False),
        ("admin", False, True),
        ("admin", True, True),
        ("packer", False, False),
        ("packer", True, True),
        ("rider", False, False),
        ("rider", True, True),
    ],
)
def test_warehouse_assignment_validation(warehouse, role, assigned, valid):
    user = User(
        email="user@example.com",
        role=role,
        warehouse=warehouse if assigned else None,
    )

    if valid:
        user.clean()
    else:
        with pytest.raises(ValidationError) as error:
            user.clean()

        assert "warehouse" in error.value.message_dict


# ==================== INVENTORY TESTS ====================


def test_inventory_creation(inventory):
    assert inventory.pk is not None
    assert inventory.available == 0
    assert inventory.reserved == 0


def test_duplicate_inventory(inventory):
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Inventory.objects.create(
                warehouse=inventory.warehouse,
                product=inventory.product,
            )


def test_same_product_different_warehouse(inventory):
    warehouse = Warehouse.objects.create(
        name="Baneshwor Warehouse",
        area="Baneshwor",
    )

    Inventory.objects.create(
        warehouse=warehouse,
        product=inventory.product,
    )

    assert Inventory.objects.count() == 2


@pytest.mark.parametrize("field", ["available", "reserved"])
def test_negative_stock(inventory, field):
    setattr(inventory, field, -10)

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            inventory.save()


def test_warehouse_delete_protection(inventory):
    with pytest.raises(ProtectedError):
        inventory.warehouse.delete()


def test_product_delete_protection(inventory):
    with pytest.raises(ProtectedError):
        inventory.product.delete()


# ==================== STOCK MOVEMENT TESTS ====================


def test_stock_movement_creation(inventory):
    admin = User.objects.create_user(
        email="admin@example.com",
        role="admin",
    )

    movement = StockMovement.objects.create(
        inventory=inventory,
        type=StockMovement.Type.STOCK_IN,
        quantity=100,
        reason="Supplier delivery",
        created_by=admin,
    )

    assert movement.quantity == 100
    assert movement.inventory == inventory
    assert movement.created_by == admin
    assert movement.created_at is not None
    assert inventory.movements.filter(pk=movement.pk).exists()


def test_admin_cannot_change_inventory(admin_client, inventory):
    original_warehouse = inventory.warehouse

    another_warehouse = Warehouse.objects.create(
        name="Patan Warehouse",
        area="Patan",
    )

    url = reverse(
        "admin:inventory_inventory_change",
        args=[inventory.pk],
    )

    response = admin_client.post(
        url,
        {
            "warehouse": another_warehouse.pk,
            "product": inventory.product_id,
        },
    )

    assert response.status_code == 403

    # Verify that the original warehouse remains unchanged.
    inventory.refresh_from_db()
    assert inventory.warehouse == original_warehouse


def test_admin_can_create_inventory(admin_client, warehouse, product):
    url = reverse("admin:inventory_inventory_add")

    response = admin_client.post(
        url,
        {
            "warehouse": warehouse.pk,
            "product": product.pk,
            "available": 100,
            "reserved": 20,
        },
    )

    assert response.status_code == 302

    inventory = Inventory.objects.get(
        warehouse=warehouse,
        product=product,
    )

    # Ignore manually submitted stock quantities.
    assert inventory.available == 0
    assert inventory.reserved == 0
