from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import connections
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.catalog.models import Category, Product
from apps.inventory.models import Inventory, StockMovement, Warehouse
from apps.inventory.services import InsufficientReservedStock, dispatch_stock
from apps.orders.models import Order, OrderItem, OrderStatusHistory
from apps.orders.services import OrderError, dispatch_order

pytestmark = pytest.mark.django_db


@pytest.fixture
def rider():
    warehouse = Warehouse.objects.create(
        name="East",
        area="Thimi",
    )

    return User.objects.create_user(
        "r@example.com",
        role="rider",
        warehouse=warehouse,
    )


@pytest.fixture
def order(customer, rider):
    order = Order.objects.create(
        customer=customer,
        warehouse=rider.warehouse,
        rider=rider,
        status="ready",
        address="Road",
        area="Thimi",
        total=500,
        idempotency_key="pickup",
    )

    food = Category.objects.create(name="Food")

    for name, qty in [("Rice", 3), ("Milk", 2)]:
        product = Product.objects.create(
            category=food,
            name=name,
            sku=name,
            price=100,
        )

        # Two units of rice are reserved for another order.
        stock = Inventory.objects.create(
            warehouse=rider.warehouse,
            product=product,
            available=7,
            reserved=5 if name == "Rice" else 2,
        )

        OrderItem.objects.create(
            order=order,
            inventory=stock,
            product_name=name,
            unit_price=100,
            quantity=qty,
        )

    return order


def pickup(client, order):
    return client.post(f"/api/v1/rider/orders/{order.pk}/dispatch/")


def stock():
    return list(
        Inventory.objects.order_by("pk").values_list(
            "available",
            "reserved",
        )
    )


def unchanged(order):
    before = (
        order.status,
        order.rider_id,
        order.updated_at,
    )

    order.refresh_from_db()

    assert (
        order.status,
        order.rider_id,
        order.updated_at,
    ) == before

    assert stock() == [(7, 5), (7, 2)]
    assert not StockMovement.objects.exists()
    assert not order.history.exists()


def dispatched(order, rider):
    order.refresh_from_db()

    assert order.status == "out_for_delivery"
    assert order.rider_id == rider.pk

    # Available stock must remain unchanged.
    # Only the dispatched quantity is removed from reserved stock.
    assert stock() == [(7, 2), (7, 0)]

    moves = StockMovement.objects.order_by("inventory_id").values_list(
        "inventory__product__name",
        "type",
        "quantity",
        "created_by_id",
    )

    assert list(moves) == [
        ("Rice", "dispatched", 3, rider.pk),
        ("Milk", "dispatched", 2, rider.pk),
    ]

    event = order.history.get()

    assert (
        event.from_status,
        event.to_status,
        event.changed_by_id,
    ) == (
        "ready",
        "out_for_delivery",
        rider.pk,
    )


def test_pickup_and_retry(client, order, rider):
    client.force_authenticate(user=rider)

    response = pickup(client, order)

    assert response.status_code == 200
    assert response.data["id"] == order.pk
    assert response.data["status"] == "out_for_delivery"

    dispatched(order, rider)

    # A repeated request must not deduct stock again.
    retry = pickup(client, order)

    assert retry.status_code == 400

    assert retry.json() == ["Only ready orders can be dispatched."]

    dispatched(order, rider)


@pytest.mark.parametrize(
    "role",
    [None, "customer", "packer", "admin", "inactive"],
)
def test_denied(client, order, rider, role):
    if role:
        if role == "inactive":
            rider.is_active = False
        else:
            rider.role = role

        client.force_authenticate(user=rider)

        # Verify that the service also enforces authorization.
        with pytest.raises(
            OrderError,
            match="Only active riders",
        ):
            dispatch_order(
                rider=rider,
                order_id=order.pk,
            )

    assert pickup(client, order).status_code == (403 if role else 401)

    unchanged(order)


@pytest.mark.parametrize(
    "case",
    ["other", "unassigned", "missing"],
)
def test_not_found(client, order, rider, case):
    if case == "other":
        rider = User.objects.create_user(
            "other@example.com",
            role="rider",
            warehouse=rider.warehouse,
        )

    elif case == "unassigned":
        order.rider = None
        order.save()

    client.force_authenticate(user=rider)

    target = Order(pk=order.pk + 1) if case == "missing" else order

    assert pickup(client, target).status_code == 404

    unchanged(order)


@pytest.mark.parametrize(
    "status",
    [s for s in Order.Status.values if s != "ready"],
)
def test_wrong_status(client, rider, order, status):
    order.status = status
    order.save()

    client.force_authenticate(user=rider)

    assert pickup(client, order).status_code == 400

    unchanged(order)


@pytest.mark.parametrize("qty", [0, -1, 6])
def test_invalid_stock(order, rider, qty):
    row = Inventory.objects.order_by("pk").first()

    with pytest.raises(InsufficientReservedStock if qty == 6 else ValueError):
        dispatch_stock(
            inventory=row,
            quantity=qty,
            user=rider,
        )

    unchanged(order)


def test_partial_rollback(client, order, rider):
    # Milk is processed after rice.
    # A shortage must undo the earlier rice dispatch.
    Inventory.objects.filter(product__name="Milk").update(reserved=1)

    client.force_authenticate(user=rider)

    response = pickup(client, order)

    assert response.status_code == 400

    assert response.json() == ["Insufficient reserved stock."]

    order.refresh_from_db()

    assert order.status == "ready"
    assert stock() == [(7, 5), (7, 1)]

    assert not StockMovement.objects.exists()
    assert not order.history.exists()


def test_history_rollback(order, rider, monkeypatch):
    # Simulate a failure after stock and order updates.
    def fail(**kwargs):
        raise RuntimeError("history failed")

    monkeypatch.setattr(
        OrderStatusHistory.objects,
        "create",
        fail,
    )

    with pytest.raises(
        RuntimeError,
        match="history failed",
    ):
        dispatch_order(
            rider=rider,
            order_id=order.pk,
        )

    unchanged(order)


@pytest.mark.django_db(transaction=True)
def test_concurrent_pickup(order, rider):
    start = Barrier(2)

    def send():
        try:
            client = APIClient()

            client.force_authenticate(user=User.objects.get(pk=rider.pk))

            # Synchronize both requests before dispatch.
            start.wait(timeout=10)

            return pickup(client, order).status_code

        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(send) for _ in range(2)]

        assert sorted(job.result() for job in requests) == [200, 400]

    # Exactly one dispatch should have affected the database.
    dispatched(order, rider)
