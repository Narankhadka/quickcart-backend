from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

import pytest
from django.db import connections

from apps.accounts.models import User
from apps.catalog.models import Category, Product
from apps.inventory.models import Inventory, StockMovement, Warehouse
from apps.inventory.services import return_stock
from apps.orders.models import Order, OrderStatusHistory
from apps.orders.services import (
    OrderError,
    _is_rider_busy,
    dispatch_order,
    fail_delivery,
    return_order,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def packer():
    wh = Warehouse.objects.create(
        name="East",
        area="Thimi",
    )

    return User.objects.create_user(
        "p@example.com",
        role="packer",
        warehouse=wh,
    )


@pytest.fixture
def order(customer, packer):
    wh = packer.warehouse

    rider = User.objects.create_user(
        "r@example.com",
        role="rider",
        warehouse=wh,
    )

    order = Order.objects.create(
        customer=customer,
        warehouse=wh,
        rider=rider,
        status="ready",
        address="Road",
        area="Thimi",
        total=500,
        idempotency_key="return-1",
    )

    category = Category.objects.create(name="Food")

    # Create an order containing two different products.
    for name, qty in [("Rice", 3), ("Milk", 2)]:
        product = Product.objects.create(
            category=category,
            name=name,
            sku=name,
            price=100,
        )

        # Keep two units reserved for another order after dispatch.
        row = Inventory.objects.create(
            warehouse=wh,
            product=product,
            available=95,
            reserved=qty + 2,
        )

        order.items.create(
            inventory=row,
            product_name=name,
            quantity=qty,
            unit_price=100,
        )

    # Use actual services to simulate the delivery workflow.
    dispatch_order(
        rider=rider,
        order_id=order.pk,
    )

    return fail_delivery(
        rider=rider,
        order_id=order.pk,
        failure_reason="customer_refused",
    )


def url(pk):
    return f"/api/v1/warehouse/orders/{pk}/return/"


def check_state(order, receiver=None):
    rider = order.rider

    order.refresh_from_db()

    # Preserve rider information for historical records.
    assert order.rider_id == rider.pk

    assert _is_rider_busy(rider=rider) == (receiver is None)

    assert order.status == ("returned" if receiver else "delivery_failed")

    events = [
        ("ready", "out_for_delivery", rider.pk, ""),
        (
            "out_for_delivery",
            "delivery_failed",
            rider.pk,
            "customer_refused",
        ),
    ]

    if receiver:
        events.append(("delivery_failed", "returned", receiver.pk, ""))

    assert (
        list(
            order.history.order_by("pk").values_list(
                "from_status",
                "to_status",
                "changed_by_id",
                "failure_reason",
            )
        )
        == events
    )

    # Verify stock and movement history for each product.
    for row, qty in zip(
        Inventory.objects.order_by("pk"),
        [3, 2],
        strict=True,
    ):
        assert row.available == (95 + qty if receiver else 95)

        # Reserved stock must remain unchanged.
        assert row.reserved == 2

        moves = [
            ("dispatched", qty, rider.pk),
        ]

        if receiver:
            moves.append(("returned", qty, receiver.pk))

        assert (
            list(
                StockMovement.objects.filter(
                    inventory=row,
                )
                .order_by("pk")
                .values_list(
                    "type",
                    "quantity",
                    "created_by_id",
                )
            )
            == moves
        )


def test_return_and_retry(client, order, packer):
    check_state(order)

    client.force_authenticate(user=packer)

    response = client.post(url(order.pk))

    assert response.status_code == 200
    assert response.data["id"] == order.pk
    assert response.data["status"] == "returned"
    assert response.data["rider_id"] == order.rider_id

    check_state(order, packer)

    # A duplicate return must not increase stock again.
    assert client.post(url(order.pk)).status_code == 400

    check_state(order, packer)

    # Returned orders should disappear from active rider orders.
    client.force_authenticate(user=order.rider)

    assert client.get(f"/api/v1/rider/orders/{order.pk}/").status_code == 404


@pytest.mark.parametrize(
    "role",
    [None, "customer", "rider", "admin"],
)
def test_permissions(client, order, role):
    if role:
        user = User.objects.create_user(
            "other@example.com",
            role=role,
            warehouse=order.warehouse,
        )

        client.force_authenticate(user=user)

    assert client.post(url(order.pk)).status_code == (403 if role else 401)

    check_state(order)


@pytest.mark.parametrize(
    "case",
    [
        "missing",
        "foreign",
        "unassigned",
        "inactive_warehouse",
    ],
)
def test_warehouse_access(client, order, packer, case):
    pk = order.pk

    if case == "missing":
        pk += 1

    elif case == "foreign":
        packer.warehouse = Warehouse.objects.create(
            name="West",
            area="Patan",
        )

    elif case == "unassigned":
        packer.warehouse = None

    else:
        packer.warehouse.is_active = False
        packer.warehouse.save()

    packer.save()

    client.force_authenticate(user=packer)

    response = client.post(url(pk))

    if case in {"missing", "foreign"}:
        assert response.status_code == 404
        assert response.json()["detail"] == "Order not found."
    else:
        assert response.status_code == 403

    check_state(order)


@pytest.mark.parametrize(
    "role,active",
    [
        ("packer", False),
        ("customer", True),
    ],
)
def test_service_access(order, packer, role, active):
    packer.role = role
    packer.is_active = active

    # Verify permission checks even without an API request.
    with pytest.raises(OrderError, match="Only active packers"):
        return_order(
            packer=packer,
            order_id=order.pk,
        )

    check_state(order)


@pytest.mark.parametrize(
    "status",
    [s for s in Order.Status.values if s != "delivery_failed"],
)
def test_wrong_status(client, order, packer, status):
    Order.objects.filter(pk=order.pk).update(status=status)

    client.force_authenticate(user=packer)

    assert client.post(url(order.pk)).status_code == 400

    order.refresh_from_db()

    assert order.status == status
    assert order.history.count() == 2
    assert StockMovement.objects.count() == 2

    assert (
        Inventory.objects.filter(
            available=95,
            reserved=2,
        ).count()
        == 2
    )


@pytest.mark.parametrize("qty", [0, -1])
def test_invalid_quantity(order, packer, qty):
    with pytest.raises(ValueError, match="Quantity must be greater"):
        return_stock(
            inventory=Inventory.objects.first(),
            quantity=qty,
            user=packer,
        )

    check_state(order)


def test_stale_inventory(order, packer):
    row = Inventory.objects.order_by("pk").first()

    # Simulate another operation updating the same inventory.
    Inventory.objects.filter(pk=row.pk).update(
        available=100,
    )

    result = return_stock(
        inventory=row,
        quantity=3,
        user=packer,
    )

    assert (result.available, result.reserved) == (103, 2)

    row.refresh_from_db()

    assert (row.available, row.reserved) == (103, 2)


@pytest.mark.parametrize(
    "stage",
    ["second_item", "history"],
)
def test_rollback(order, packer, stage):
    def restore(**kwargs):
        if kwargs["quantity"] == 2:
            # The first product has already been restored.
            assert StockMovement.objects.filter(type="returned").count() == 1

            raise RuntimeError("second_item")

        return return_stock(**kwargs)

    if stage == "history":
        failure = patch.object(
            OrderStatusHistory.objects,
            "create",
            side_effect=RuntimeError(stage),
        )
    else:
        failure = patch(
            "apps.orders.services.return_stock",
            side_effect=restore,
        )

    # Any failure must roll back every database change.
    with failure, pytest.raises(RuntimeError, match=stage):
        return_order(
            packer=packer,
            order_id=order.pk,
        )

    check_state(order)


@pytest.mark.django_db(transaction=True)
def test_concurrent_return(order, packer):
    other = User.objects.create_user(
        "p2@example.com",
        role="packer",
        warehouse=packer.warehouse,
    )

    barrier = Barrier(2)

    def attempt(pk):
        try:
            user = User.objects.get(pk=pk)

            # Both packers attempt to confirm the same return.
            barrier.wait(timeout=10)

            return_order(
                packer=user,
                order_id=order.pk,
            )

            return pk

        except OrderError as exc:
            assert str(exc) == ("Only failed deliveries can be returned.")

            return None

        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                attempt,
                [packer.pk, other.pk],
            )
        )

    # Exactly one packer should succeed.
    assert results.count(None) == 1

    winner = next(pk for pk in results if pk is not None)

    check_state(
        order,
        User.objects.get(pk=winner),
    )
