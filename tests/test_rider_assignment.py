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
from apps.orders.models import Order
from apps.orders.services import (
    assign_rider,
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
    return User.objects.create_user(
        "p@example.com",
        role="packer",
        warehouse=warehouse,
    )


@pytest.fixture
def rider(warehouse):
    return User.objects.create_user(
        "r@example.com",
        role="rider",
        warehouse=warehouse,
    )


@pytest.fixture
def api(client, packer):
    client.force_authenticate(user=packer)
    return client


@pytest.fixture
def make_ready(customer, warehouse, packer):
    rice = Product.objects.create(
        category=Category.objects.create(name="Food"),
        name="Rice",
        sku="R1",
        price=100,
    )

    Inventory.objects.create(
        warehouse=warehouse,
        product=rice,
        available=10,
    )

    def create(key):
        add_item_to_cart(
            customer=customer,
            product=rice,
            quantity=3,
        )

        order = place_order(
            customer=customer,
            address="Road",
            area="Thimi",
            idempotency_key=key,
        )

        start_preparing_order(
            packer=packer,
            order_id=order.pk,
        )

        return mark_order_as_ready(
            packer=packer,
            order_id=order.pk,
        )

    return create


@pytest.fixture
def order(make_ready):
    return make_ready("first")


def url(order):
    return reverse(
        "warehouse-orders-assign-rider",
        args=[order.pk],
    )


def test_assign(api, order, rider):
    response = api.post(
        url(order),
        {"rider_id": rider.pk},
        format="json",
    )

    assert response.status_code == 200

    order.refresh_from_db()

    assert response.data["rider_id"] == order.rider_id == rider.pk
    assert response.data["status"] == order.status == "ready"

    assert order.history.count() == 3

    row = Inventory.objects.get()

    assert (row.available, row.reserved) == (7, 3)

    assert list(StockMovement.objects.values_list("type", "quantity")) == [("reserved", 3)]

    assert api.get(reverse("warehouse-orders-list")).json()["results"] == [response.json()]

    assert api.get(reverse("warehouse-orders-detail", args=[order.pk])).json() == response.json()


@pytest.mark.parametrize(
    "value",
    [None, 0, -1, "abc", True, 1.5, ""],
)
def test_invalid_input(api, order, value):
    response = api.post(
        url(order),
        {"rider_id": value},
        format="json",
    )

    assert response.status_code == 400
    assert "rider_id" in response.data

    order.refresh_from_db()

    assert order.rider_id is None


def test_missing_id(api, order):
    response = api.post(
        url(order),
        {},
        format="json",
    )

    assert response.status_code == 400
    assert "rider_id" in response.data


@pytest.mark.parametrize(
    "case",
    ["missing", "inactive", "packer", "other_warehouse"],
)
def test_invalid_rider(api, order, rider, case):
    if case == "missing":
        rider.delete()

    elif case == "inactive":
        rider.is_active = False
        rider.save()

    elif case == "packer":
        rider.role = "packer"
        rider.save()

    else:
        rider.warehouse = Warehouse.objects.create(
            name="West",
            area="Thimi",
        )
        rider.save()

    response = api.post(
        url(order),
        {"rider_id": rider.pk or 999999},
    )

    assert response.status_code == 400

    assert response.json() == ["Invalid or unavailable rider."]

    order.refresh_from_db()

    assert order.rider_id is None


@pytest.mark.parametrize(
    "role",
    [
        None,
        "customer",
        "rider",
        "admin",
        "unassigned",
        "inactive_wh",
    ],
)
def test_permission(client, order, packer, rider, role):
    if role == "unassigned":
        packer.warehouse = None

    elif role == "inactive_wh":
        packer.warehouse.is_active = False
        packer.warehouse.save()

    elif role:
        packer.role = role

    if role:
        client.force_authenticate(user=packer)

    response = client.post(
        url(order),
        {"rider_id": rider.pk},
    )

    assert response.status_code == (403 if role else 401)

    order.refresh_from_db()

    assert order.rider_id is None


def test_foreign_order(api, order, packer, rider):
    packer.warehouse = Warehouse.objects.create(
        name="West",
        area="Thimi",
    )
    packer.save()

    response = api.post(
        url(order),
        {"rider_id": rider.pk},
    )

    assert response.status_code == 404

    order.refresh_from_db()

    assert order.rider_id is None


def test_missing_order(api, rider):
    route = reverse(
        "warehouse-orders-assign-rider",
        args=[999999],
    )

    response = api.post(
        route,
        {"rider_id": rider.pk},
    )

    assert response.status_code == 404


@pytest.mark.parametrize(
    "status",
    [s for s in Order.Status.values if s != "ready"],
)
def test_not_ready(api, order, rider, status):
    Order.objects.filter(pk=order.pk).update(
        status=status,
    )

    response = api.post(
        url(order),
        {"rider_id": rider.pk},
    )

    assert response.status_code == 400

    order.refresh_from_db()

    assert order.rider_id is None
    assert order.status == status


def test_cannot_reassign(api, order, rider, warehouse):
    other = User.objects.create_user(
        "r2@example.com",
        role="rider",
        warehouse=warehouse,
    )

    response = api.post(
        url(order),
        {"rider_id": rider.pk},
    )

    assert response.status_code == 200

    for candidate in (rider, other):
        response = api.post(
            url(order),
            {"rider_id": candidate.pk},
        )

        assert response.status_code == 400

        assert response.json() == ["Order already has a rider."]

    order.refresh_from_db()

    assert order.rider_id == rider.pk


@pytest.mark.parametrize(
    "status",
    ["ready", "out_for_delivery", "delivery_failed", "delivered", "returned"],
)
def test_availability(api, order, rider, make_ready, status):
    first = make_ready("other")

    Order.objects.filter(pk=first.pk).update(
        rider=rider,
        status=status,
    )

    response = api.post(
        url(order),
        {"rider_id": rider.pk},
    )

    order.refresh_from_db()

    if status in {"delivered", "returned"}:
        assert response.status_code == 200
        assert order.rider_id == rider.pk

    else:
        assert response.status_code == 400

        assert response.json() == ["Rider is already busy."]

        assert order.rider_id is None


def test_rollback(order, packer, rider, monkeypatch):
    before = order.updated_at

    save = Order.save

    def fail_after_save(self, *args, **kwargs):
        save(self, *args, **kwargs)

        assert Order.objects.get(pk=self.pk).rider_id == rider.pk

        raise RuntimeError("after save")

    monkeypatch.setattr(
        Order,
        "save",
        fail_after_save,
    )

    with pytest.raises(RuntimeError, match="after save"):
        assign_rider(
            packer=packer,
            order_id=order.pk,
            rider_id=rider.pk,
        )

    order.refresh_from_db()

    assert order.rider_id is None
    assert order.updated_at == before


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("same_order", [True, False])
def test_concurrent_assignment(
    order,
    make_ready,
    warehouse,
    packer,
    rider,
    same_order,
):
    second = User.objects.create_user(
        "p2@example.com",
        role="packer",
        warehouse=warehouse,
    )

    if same_order:
        other = User.objects.create_user(
            "r2@example.com",
            role="rider",
            warehouse=warehouse,
        )
        target = order

    else:
        other = rider
        target = make_ready("second")

    start = Barrier(2)

    def send(actor, destination, candidate):
        try:
            client = APIClient()

            client.force_authenticate(user=User.objects.get(pk=actor.pk))

            start.wait(timeout=10)

            return client.post(
                url(destination),
                {"rider_id": candidate.pk},
            )

        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(
            send,
            packer,
            order,
            rider,
        )

        b = pool.submit(
            send,
            second,
            target,
            other,
        )

        results = [a.result(), b.result()]

    assert sorted(r.status_code for r in results) == [200, 400]

    winner = next(r.json() for r in results if r.status_code == 200)

    error = next(r.json() for r in results if r.status_code == 400)

    assert error == (["Order already has a rider."] if same_order else ["Rider is already busy."])

    assigned = Order.objects.filter(rider__isnull=False).values_list("pk", "rider_id")

    assert list(assigned) == [(winner["id"], winner["rider_id"])]


def edit_rider(
    admin_client,
    rider,
    warehouse,
    email=None,
    role="rider",
    is_active=True,
):
    data = {
        "email": email or rider.email,
        "role": role,
        "warehouse": warehouse.pk,
        "_save": "Save",
    }

    # Unchecked HTML checkboxes are omitted from form submissions.
    if is_active:
        data["is_active"] = "on"

    return admin_client.post(
        reverse("admin:accounts_user_change", args=[rider.pk]),
        data,
    )


@pytest.mark.parametrize("status", ["ready", "out_for_delivery", "delivery_failed"])
def test_block_busy_transfer(admin_client, rider, order, status):
    order.rider = rider
    order.status = status
    order.save()

    other = Warehouse.objects.create(name="West", area="Thimi")

    response = edit_rider(admin_client, rider, other)

    assert response.status_code == 200
    assert "warehouse" in response.context["adminform"].form.errors

    rider.refresh_from_db()
    order.refresh_from_db()

    assert rider.warehouse_id == order.warehouse_id
    assert (order.rider_id, order.status) == (rider.pk, status)


@pytest.mark.parametrize("status", [None, "delivered", "returned"])
def test_allow_free_transfer(admin_client, rider, order, status):
    if status:
        order.rider = rider
        order.status = status
        order.save()

    other = Warehouse.objects.create(name="West", area="Thimi")

    assert edit_rider(admin_client, rider, other).status_code == 302

    rider.refresh_from_db()
    assert rider.warehouse_id == other.pk


def test_busy_email_change(admin_client, rider, order):
    order.rider = rider
    order.save()

    response = edit_rider(admin_client, rider, rider.warehouse, "new@example.com")

    assert response.status_code == 302

    rider.refresh_from_db()
    assert rider.email == "new@example.com"
    assert rider.warehouse_id == order.warehouse_id


@pytest.mark.django_db(transaction=True)
def test_transfer_vs_assignment(admin_client, api, rider, order):
    other = Warehouse.objects.create(name="West", area="Thimi")
    start = Barrier(2)

    def assign():
        try:
            start.wait(timeout=10)
            return api.post(url(order), {"rider_id": rider.pk}, format="json")
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(assign)
        start.wait(timeout=10)

        transfer = edit_rider(admin_client, rider, other)
        assignment = pending.result(timeout=15)

    rider.refresh_from_db()
    order.refresh_from_db()

    # Only one operation may succeed.
    if assignment.status_code == 200:
        assert transfer.status_code == 200
        assert "warehouse" in transfer.context["adminform"].form.errors
        assert (order.rider_id, rider.warehouse_id) == (rider.pk, order.warehouse_id)
    else:
        assert (assignment.status_code, transfer.status_code) == (400, 302)
        assert (order.rider_id, rider.warehouse_id) == (None, other.pk)


@pytest.mark.parametrize("status", ["ready", "out_for_delivery", "delivery_failed"])
@pytest.mark.parametrize(
    "field, changes",
    [
        ("role", {"role": "packer"}),
        ("is_active", {"is_active": False}),
    ],
)
def test_block_busy_rider_changes(admin_client, rider, order, status, field, changes):
    order.rider = rider
    order.status = status
    order.save()

    response = edit_rider(
        admin_client,
        rider,
        rider.warehouse,
        **changes,
    )

    assert response.status_code == 200
    assert field in response.context["adminform"].form.errors

    # Verify that the rider account remains unchanged.
    rider.refresh_from_db()

    assert rider.role == "rider"
    assert rider.is_active is True


@pytest.mark.parametrize("status", [None, "delivered", "returned"])
@pytest.mark.parametrize(
    "field, changes, expected",
    [
        ("role", {"role": "packer"}, "packer"),
        ("is_active", {"is_active": False}, False),
    ],
)
def test_allow_free_rider_changes(admin_client, rider, order, status, field, changes, expected):
    if status:
        order.rider = rider
        order.status = status
        order.save()

    response = edit_rider(
        admin_client,
        rider,
        rider.warehouse,
        **changes,
    )

    assert response.status_code == 302

    # Verify that the requested account change was saved.
    rider.refresh_from_db()
    assert getattr(rider, field) == expected
