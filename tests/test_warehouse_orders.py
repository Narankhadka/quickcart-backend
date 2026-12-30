from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import connections
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.cart.services import add_item_to_cart
from apps.catalog.models import Category, Product
from apps.inventory.models import Inventory, StockMovement, Warehouse
from apps.orders.models import Order, OrderStatusHistory
from apps.orders.services import (
    OrderError,
    mark_order_as_ready,
    place_order,
    start_preparing_order,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def warehouse():
    return Warehouse.objects.create(name="East", area="Thimi")


@pytest.fixture
def packer(warehouse):
    return User.objects.create_user("p@example.com", role="packer", warehouse=warehouse)


@pytest.fixture
def api(client, packer):
    client.force_authenticate(user=packer)
    return client


@pytest.fixture
def order(customer, warehouse):
    rice = Product.objects.create(
        category=Category.objects.create(name="Food"), name="Rice", sku="R1", price=100
    )
    Inventory.objects.create(warehouse=warehouse, product=rice, available=10)
    add_item_to_cart(customer=customer, product=rice, quantity=3)
    return place_order(customer=customer, address="Road", area="Thimi", idempotency_key="k")


def url(action, order):
    return reverse(f"warehouse-orders-{action}", args=[order.pk])


def check_stock(released=False):
    row = Inventory.objects.get()
    expected = (10, 0) if released else (7, 3)
    assert (row.available, row.reserved) == expected
    moves = StockMovement.objects.order_by("id").values_list("type", "quantity")
    assert list(moves) == [("reserved", 3)] + ([("released", 3)] if released else [])


def test_workflow(api, order, packer, customer):
    data = api.get(url("detail", order)).json()
    assert api.get(reverse("warehouse-orders-list")).json()["results"] == [data]
    assert set(data) == {"id", "status", "rider_id", "items", "created_at", "updated_at"}
    assert data["rider_id"] is None
    assert data["items"] == [{"id": order.items.get().pk, "product_name": "Rice", "quantity": 3}]

    for action, status in [("prepare", "preparing"), ("ready", "ready")]:
        response = api.post(url(action, order))
        assert response.status_code == 200
        order.refresh_from_db()
        assert response.data["status"] == order.status == status
        assert api.post(url(action, order)).status_code == 400
        check_stock()

    assert list(order.history.values_list("from_status", "to_status", "changed_by_id")) == [
        ("", "confirmed", customer.pk),
        ("confirmed", "preparing", packer.pk),
        ("preparing", "ready", packer.pk),
    ]


@pytest.mark.parametrize("role", [None, "customer", "admin", "rider", "unassigned", "inactive"])
def test_denied(client, order, packer, role):
    if role == "unassigned":
        packer.warehouse = None
    elif role == "inactive":
        packer.warehouse.is_active = False
        packer.warehouse.save()
    elif role:
        packer.role = role

    if role:
        client.force_authenticate(user=packer)
        for service in (start_preparing_order, mark_order_as_ready):
            with pytest.raises(OrderError) as error:
                service(packer=packer, order_id=order.pk)
            assert type(error.value) is OrderError

    expected = 403 if role else 401

    assert client.get(reverse("warehouse-orders-list")).status_code == expected
    assert client.get(url("detail", order)).status_code == expected

    for action in ("prepare", "ready"):
        assert client.post(url(action, order)).status_code == expected

    assert order.history.count() == 1


def test_other_warehouse_same_area(api, order, packer):
    packer.warehouse = Warehouse.objects.create(name="West", area="Thimi")
    packer.save()

    assert api.get(reverse("warehouse-orders-list")).json()["results"] == []
    assert api.get(url("detail", order)).status_code == 404

    for action in ("prepare", "ready"):
        assert api.post(url(action, order)).status_code == 404

    order.refresh_from_db()
    assert order.status == "confirmed"
    assert order.history.count() == 1


@pytest.mark.parametrize("status", Order.Status.values)
def test_invalid_transitions(api, order, status):
    Order.objects.filter(pk=order.pk).update(status=status)

    for action, allowed in [("prepare", "confirmed"), ("ready", "preparing")]:
        if status != allowed:
            assert api.post(url(action, order)).status_code == 400

    order.refresh_from_db()
    assert order.status == status
    assert order.history.count() == 1
    check_stock()


@pytest.mark.parametrize("action", ["prepare", "ready"])
def test_history_rollback(api, order, action, monkeypatch):
    if action == "ready":
        assert api.post(url("prepare", order)).status_code == 200

    order.refresh_from_db()
    before = (order.status, order.updated_at, order.history.count())

    def fail(**kwargs):
        raise RuntimeError("history failed")

    monkeypatch.setattr(OrderStatusHistory.objects, "create", fail)

    with pytest.raises(RuntimeError, match="history failed"):
        api.post(url(action, order))

    order.refresh_from_db()
    assert (order.status, order.updated_at, order.history.count()) == before
    check_stock()


@pytest.mark.django_db(transaction=True)
def test_cancel_vs_prepare(customer, packer, order):
    start = Barrier(2)

    def send(user, route):
        try:
            client = APIClient()
            client.force_authenticate(user=User.objects.get(pk=user.pk))
            start.wait(timeout=10)
            return client.post(route).status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        cancel = pool.submit(send, customer, reverse("orders-cancel", args=[order.pk]))
        prepare = pool.submit(send, packer, url("prepare", order))
        result = (cancel.result(), prepare.result())

    order.refresh_from_db()

    assert result in [(200, 400), (400, 200)]

    cancelled = result[0] == 200

    assert order.status == ("cancelled" if cancelled else "preparing")
    assert order.history.count() == 2

    event = order.history.last()

    assert event.to_status == order.status
    assert event.changed_by == (customer if cancelled else packer)

    check_stock(released=cancelled)
