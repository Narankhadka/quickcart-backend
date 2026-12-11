from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch

import pytest
from django.db import close_old_connections, connections
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.catalog.models import Category, Product
from apps.inventory.models import Inventory, StockMovement, Warehouse
from apps.inventory.services import add_stock

pytestmark = pytest.mark.django_db


# ==================== FIXTURES ====================


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def warehouse():
    return Warehouse.objects.create(
        name="Thimi Warehouse",
        area="Thimi",
    )


@pytest.fixture
def another_warehouse():
    return Warehouse.objects.create(
        name="Baneshwor Warehouse",
        area="Baneshwor",
    )


@pytest.fixture
def product():
    category = Category.objects.create(name="Grocery")

    return Product.objects.create(
        category=category,
        name="Rice",
        sku="RICE-001",
        price=Decimal("150.00"),
    )


@pytest.fixture
def admin_user():
    return User.objects.create_user(
        email="admin@example.com",
        password="TestPass123!",
        role="admin",
    )


@pytest.fixture
def packer(warehouse):
    return User.objects.create_user(
        email="packer@example.com",
        role="packer",
        warehouse=warehouse,
    )


@pytest.fixture
def url(warehouse):
    return f"/api/v1/warehouses/{warehouse.pk}/stock/"


# ==================== STOCK ADDITION ====================


def test_admin_can_add_stock(client, warehouse, product, admin_user, url):
    client.force_authenticate(user=admin_user)

    response = client.post(
        url,
        {"product": product.pk, "quantity": 100},
        format="json",
    )

    assert response.status_code == 201

    inventory = Inventory.objects.get(
        warehouse=warehouse,
        product=product,
    )

    assert inventory.available == 100
    assert inventory.reserved == 0

    movement = StockMovement.objects.get(inventory=inventory)

    assert movement.quantity == 100
    assert movement.type == StockMovement.Type.STOCK_IN
    assert movement.created_by == admin_user

    assert response.json() == {
        "message": "Stock added successfully.",
        "warehouse": warehouse.pk,
        "product": product.pk,
        "available": 100,
        "reserved": 0,
    }


def test_add_stock_to_existing_inventory(client, warehouse, product, admin_user, url):
    inventory = Inventory.objects.create(
        warehouse=warehouse,
        product=product,
        available=50,
        reserved=10,
    )

    client.force_authenticate(user=admin_user)

    response = client.post(
        url,
        {"product": product.pk, "quantity": 100},
        format="json",
    )

    assert response.status_code == 201

    inventory.refresh_from_db()

    assert inventory.available == 150
    assert inventory.reserved == 10
    assert Inventory.objects.count() == 1
    assert StockMovement.objects.count() == 1


# ==================== AUTHORIZATION ====================


def test_assigned_packer_can_add_stock(client, warehouse, product, packer, url):
    client.force_authenticate(user=packer)

    response = client.post(
        url,
        {"product": product.pk, "quantity": 100},
        format="json",
    )

    assert response.status_code == 201

    inventory = Inventory.objects.get(
        warehouse=warehouse,
        product=product,
    )

    assert inventory.available == 100
    assert inventory.movements.get().created_by == packer


@pytest.mark.parametrize(
    "role",
    ["customer", "rider", "packer"],
)
def test_unauthorized_roles_cannot_add_stock(client, product, another_warehouse, url, role):
    user = User.objects.create_user(
        email=f"{role}@example.com",
        role=role,
        warehouse=(None if role == "customer" else another_warehouse),
    )

    client.force_authenticate(user=user)

    response = client.post(
        url,
        {"product": product.pk, "quantity": 100},
        format="json",
    )

    assert response.status_code == 403
    assert Inventory.objects.count() == 0
    assert StockMovement.objects.count() == 0


def test_anonymous_user_cannot_add_stock(client, product, url):
    response = client.post(
        url,
        {"product": product.pk, "quantity": 100},
        format="json",
    )

    assert response.status_code == 401
    assert Inventory.objects.count() == 0
    assert StockMovement.objects.count() == 0


# ==================== INPUT VALIDATION ====================


@pytest.mark.parametrize(
    "quantity",
    [0, -10, 10001, 2.5, "abc"],
)
def test_invalid_quantity(client, product, admin_user, url, quantity):
    client.force_authenticate(user=admin_user)

    response = client.post(
        url,
        {"product": product.pk, "quantity": quantity},
        format="json",
    )

    assert response.status_code == 400
    assert "quantity" in response.json()
    assert Inventory.objects.count() == 0
    assert StockMovement.objects.count() == 0


@pytest.mark.parametrize(
    "missing_field",
    ["product", "quantity"],
)
def test_missing_required_fields(client, product, admin_user, url, missing_field):
    client.force_authenticate(user=admin_user)

    data = {
        "product": product.pk,
        "quantity": 100,
    }

    data.pop(missing_field)

    response = client.post(
        url,
        data,
        format="json",
    )

    assert response.status_code == 400
    assert missing_field in response.json()
    assert Inventory.objects.count() == 0
    assert StockMovement.objects.count() == 0


def test_invalid_product(client, admin_user, url):
    client.force_authenticate(user=admin_user)

    response = client.post(
        url,
        {"product": 2147483647, "quantity": 100},
        format="json",
    )

    assert response.status_code == 400
    assert "product" in response.json()
    assert Inventory.objects.count() == 0
    assert StockMovement.objects.count() == 0


def test_invalid_warehouse(client, product, admin_user):
    client.force_authenticate(user=admin_user)

    response = client.post(
        "/api/v1/warehouses/2147483647/stock/",
        {"product": product.pk, "quantity": 100},
        format="json",
    )

    assert response.status_code == 404
    assert Inventory.objects.count() == 0
    assert StockMovement.objects.count() == 0


def test_inactive_warehouse(client, warehouse, product, admin_user, url):
    warehouse.is_active = False
    warehouse.save(update_fields=["is_active"])

    client.force_authenticate(user=admin_user)

    response = client.post(
        url,
        {"product": product.pk, "quantity": 100},
        format="json",
    )

    assert response.status_code == 404
    assert Inventory.objects.count() == 0
    assert StockMovement.objects.count() == 0


# ==================== SERVICE VALIDATION ====================


@pytest.mark.parametrize("quantity", [0, -10])
def test_service_rejects_invalid_quantity(warehouse, product, admin_user, quantity):
    with pytest.raises(ValueError):
        add_stock(
            warehouse=warehouse,
            product=product,
            quantity=quantity,
            user=admin_user,
        )

    assert Inventory.objects.count() == 0
    assert StockMovement.objects.count() == 0


# ==================== TRANSACTION ROLLBACK ====================


@pytest.mark.parametrize(
    "existing_inventory",
    [True, False],
)
def test_stock_addition_rollback(warehouse, product, admin_user, existing_inventory):
    if existing_inventory:
        Inventory.objects.create(
            warehouse=warehouse,
            product=product,
            available=50,
        )

    with patch.object(
        StockMovement.objects,
        "create",
        side_effect=RuntimeError("Simulated database failure"),
    ):
        with pytest.raises(RuntimeError):
            add_stock(
                warehouse=warehouse,
                product=product,
                quantity=100,
                user=admin_user,
            )

    if existing_inventory:
        inventory = Inventory.objects.get(
            warehouse=warehouse,
            product=product,
        )

        assert inventory.available == 50
    else:
        assert Inventory.objects.count() == 0

    assert StockMovement.objects.count() == 0


# ==================== CONCURRENCY TESTING ====================


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "existing_inventory",
    [True, False],
)
def test_concurrent_stock_addition(warehouse, product, admin_user, existing_inventory):
    initial_stock = 50 if existing_inventory else 0

    if existing_inventory:
        Inventory.objects.create(
            warehouse=warehouse,
            product=product,
            available=initial_stock,
        )

    barrier = Barrier(2)

    def worker(quantity):
        close_old_connections()

        try:
            barrier.wait(timeout=10)

            add_stock(
                warehouse=warehouse,
                product=product,
                quantity=quantity,
                user=admin_user,
            )
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(worker, 20)
        second = executor.submit(worker, 30)

        first.result(timeout=20)
        second.result(timeout=20)

    inventory = Inventory.objects.get(
        warehouse=warehouse,
        product=product,
    )

    assert inventory.available == initial_stock + 50
    assert inventory.reserved == 0
    assert Inventory.objects.count() == 1

    movements = StockMovement.objects.filter(inventory=inventory)

    assert movements.count() == 2

    assert sorted(movements.values_list("quantity", flat=True)) == [20, 30]
