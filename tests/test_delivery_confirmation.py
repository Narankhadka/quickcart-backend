from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import connections
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.catalog.models import Category, Product
from apps.inventory.models import Inventory, StockMovement, Warehouse
from apps.orders.models import Order, OrderItem, OrderStatusHistory
from apps.orders.services import (
    OrderError,
    assign_rider,
    delivery_order,
    dispatch_order,
)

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
    rice = Product.objects.create(
        category=Category.objects.create(name="Food"),
        name="Rice",
        sku="R1",
        price=100,
    )

    row = Inventory.objects.create(
        warehouse=rider.warehouse,
        product=rice,
        available=95,
        reserved=5,
    )

    ready = Order.objects.create(
        customer=customer,
        warehouse=rider.warehouse,
        rider=rider,
        status="ready",
        address="Road",
        area="Thimi",
        total=300,
        idempotency_key="first",
    )

    OrderItem.objects.create(
        order=ready,
        inventory=row,
        product_name="Rice",
        unit_price=100,
        quantity=3,
    )

    # Use a real dispatch to detect a second stock deduction.
    return dispatch_order(
        rider=rider,
        order_id=ready.pk,
    )


def deliver(client, pk):
    return client.post(f"/api/v1/rider/orders/{pk}/deliver/")


def check_state(order, expected):
    order.refresh_from_db()

    assert order.status == expected

    # Delivery must not change inventory.
    row = Inventory.objects.get()

    assert (row.available, row.reserved) == (95, 2)

    # Only the original dispatch movement should exist.
    move = StockMovement.objects.get()

    assert (move.type, move.quantity) == ("dispatched", 3)

    events = list(
        order.history.order_by("pk").values_list(
            "from_status",
            "to_status",
            "changed_by_id",
        )
    )

    history = [("ready", "out_for_delivery", move.created_by_id)]

    if expected == "delivered":
        history.append(
            (
                "out_for_delivery",
                "delivered",
                move.created_by_id,
            )
        )

    assert events == history


def test_delivery_and_retry(client, rider, order):
    client.force_authenticate(user=rider)

    response = deliver(client, order.pk)

    assert response.status_code == 200
    assert response.data["id"] == order.pk
    assert response.data["status"] == "delivered"

    check_state(order, "delivered")

    # Preserve rider assignment for historical records.
    assert order.rider_id == rider.pk

    # Delivered orders must disappear from active deliveries.
    assert client.get("/api/v1/rider/orders/").json() == []

    assert client.get(f"/api/v1/rider/orders/{order.pk}/").status_code == 404

    # Duplicate delivery must be rejected.
    retry = deliver(client, order.pk)

    assert retry.status_code == 400

    assert retry.json() == ["Only dispatched orders can be delivered."]

    check_state(order, "delivered")


def test_rider_available_again(order, rider):
    packer = User.objects.create_user(
        "p@example.com",
        role="packer",
        warehouse=rider.warehouse,
    )

    second = Order.objects.create(
        customer=order.customer,
        warehouse=rider.warehouse,
        status="ready",
        address="Road",
        area="Thimi",
        total=200,
        idempotency_key="second",
    )

    # Rider must remain busy before delivery completion.
    with pytest.raises(OrderError, match="already busy"):
        assign_rider(
            packer=packer,
            order_id=second.pk,
            rider_id=rider.pk,
        )

    delivery_order(
        rider=rider,
        order_id=order.pk,
    )

    # Rider becomes available after successful delivery.
    assign_rider(
        packer=packer,
        order_id=second.pk,
        rider_id=rider.pk,
    )

    second.refresh_from_db()

    assert second.rider_id == rider.pk


@pytest.mark.parametrize(
    "role",
    [None, "customer", "packer", "admin", "inactive"],
)
def test_permission(client, order, rider, role):
    if role:
        if role == "inactive":
            rider.is_active = False
        else:
            rider.role = role

        client.force_authenticate(user=rider)

        # Verify authorization at the service layer.
        with pytest.raises(
            OrderError,
            match="Only active riders",
        ):
            delivery_order(
                rider=rider,
                order_id=order.pk,
            )

    assert deliver(client, order.pk).status_code == (403 if role else 401)

    check_state(order, "out_for_delivery")


@pytest.mark.parametrize(
    "case",
    ["other", "unassigned", "missing"],
)
def test_not_found(client, order, rider, case):
    if case == "other":
        rider = User.objects.create_user(
            "b@example.com",
            role="rider",
            warehouse=rider.warehouse,
        )

    elif case == "unassigned":
        order.rider = None
        order.save()

    client.force_authenticate(user=rider)

    pk = order.pk + 1 if case == "missing" else order.pk

    assert deliver(client, pk).status_code == 404

    check_state(order, "out_for_delivery")


@pytest.mark.parametrize(
    "status",
    [s for s in Order.Status.values if s != "out_for_delivery"],
)
def test_wrong_status(client, order, rider, status):
    # Force each invalid starting state without creating history.
    Order.objects.filter(pk=order.pk).update(status=status)

    client.force_authenticate(user=rider)

    assert deliver(client, order.pk).status_code == 400

    order.refresh_from_db()

    assert order.status == status
    assert order.history.count() == 1
    assert StockMovement.objects.count() == 1


def test_rollback(order, rider, monkeypatch):
    before = order.updated_at

    # Simulate a failure while recording status history.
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
        delivery_order(
            rider=rider,
            order_id=order.pk,
        )

    check_state(order, "out_for_delivery")

    assert order.updated_at == before


@pytest.mark.django_db(transaction=True)
def test_concurrent_delivery(order, rider):
    start = Barrier(2)

    def send():
        try:
            client = APIClient()

            client.force_authenticate(user=User.objects.get(pk=rider.pk))

            # Synchronize before either request locks the order.
            start.wait(timeout=10)

            return deliver(client, order.pk).status_code

        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(send) for _ in range(2)]

        assert sorted(job.result() for job in jobs) == [200, 400]

    # Only one successful delivery event should exist.
    check_state(order, "delivered")
