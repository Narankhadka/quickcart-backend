from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

import pytest
from django.db import connections

from apps.accounts.models import User
from apps.catalog.models import Category, Product
from apps.inventory.models import Inventory, StockMovement, Warehouse
from apps.orders.models import Order, OrderStatusHistory
from apps.orders.services import OrderError, delivery_order, dispatch_order, fail_delivery

pytestmark = pytest.mark.django_db
REFUSED = "customer_refused"


@pytest.fixture
def rider():
    warehouse = Warehouse.objects.create(name="East", area="Thimi")

    return User.objects.create_user(
        "r@example.com",
        role="rider",
        warehouse=warehouse,
    )


@pytest.fixture
def order(customer, rider):
    product = Product.objects.create(
        category=Category.objects.create(name="Food"),
        name="Rice",
        sku="R1",
        price=100,
    )

    stock = Inventory.objects.create(
        product=product,
        warehouse=rider.warehouse,
        available=95,
        reserved=5,
    )

    order = Order.objects.create(
        customer=customer,
        warehouse=rider.warehouse,
        rider=rider,
        status="ready",
        address="Road",
        area="Thimi",
        total=300,
        idempotency_key="first",
    )

    order.items.create(
        inventory=stock,
        product_name="Rice",
        quantity=3,
        unit_price=100,
    )

    # Perform a real dispatch before testing delivery failure.
    return dispatch_order(
        rider=rider,
        order_id=order.pk,
    )


def report(client, pk, data):
    return client.post(
        f"/api/v1/rider/orders/{pk}/fail-delivery/",
        data,
        format="json",
    )


def check_state(order, rider, status="out_for_delivery", reason=""):
    order.refresh_from_db()

    assert (order.status, order.rider_id) == (status, rider.pk)

    # Failed delivery must not restore warehouse stock.
    stock = Inventory.objects.get()

    assert (stock.available, stock.reserved) == (95, 2)

    # Only the original dispatch movement should exist.
    move = StockMovement.objects.get()

    assert (move.type, move.quantity) == ("dispatched", 3)

    events = [
        ("ready", "out_for_delivery", "", rider.pk),
    ]

    if status != "out_for_delivery":
        events.append(("out_for_delivery", status, reason, rider.pk))

    assert (
        list(
            order.history.order_by("pk").values_list(
                "from_status",
                "to_status",
                "failure_reason",
                "changed_by_id",
            )
        )
        == events
    )


@pytest.mark.parametrize(
    "reason",
    OrderStatusHistory.FailureReason.values,
)
def test_failure_and_retry(client, rider, order, reason):
    client.force_authenticate(user=rider)

    response = report(
        client,
        order.pk,
        {"failure_reason": reason},
    )

    assert response.status_code == 200
    assert response.data["id"] == order.pk
    assert response.data["status"] == "delivery_failed"

    check_state(order, rider, "delivery_failed", reason)

    # A duplicate report must not overwrite the original reason.
    retry = "other" if reason != "other" else REFUSED

    assert (
        report(
            client,
            order.pk,
            {"failure_reason": retry},
        ).status_code
        == 400
    )

    # Failed orders cannot be marked as delivered.
    assert client.post(f"/api/v1/rider/orders/{order.pk}/deliver/").status_code == 400

    check_state(order, rider, "delivery_failed", reason)


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"failure_reason": ""},
        {"failure_reason": None},
        {"failure_reason": "bad"},
        {"failure_reason": " "},
        {"failure_reason": []},
    ],
)
def test_invalid_body(client, rider, order, data):
    client.force_authenticate(user=rider)

    response = report(client, order.pk, data)

    assert response.status_code == 400
    assert "failure_reason" in response.data

    check_state(order, rider)


def test_invalid_reason_in_service(rider, order):
    # Direct service calls bypass serializer validation.
    with pytest.raises(OrderError, match="Invalid failure reason"):
        fail_delivery(
            rider=rider,
            order_id=order.pk,
            failure_reason="bad",
        )

    check_state(order, rider)


@pytest.mark.parametrize(
    "role,code",
    [
        (None, 401),
        ("customer", 403),
        ("admin", 403),
        ("packer", 403),
        ("rider", 404),
    ],
)
def test_access(client, rider, order, role, code):
    if role:
        other = User.objects.create_user(
            "other@example.com",
            role=role,
        )

        client.force_authenticate(user=other)

    assert (
        report(
            client,
            order.pk,
            {"failure_reason": REFUSED},
        ).status_code
        == code
    )

    check_state(order, rider)


def test_missing_order(client, rider, order):
    client.force_authenticate(user=rider)

    assert (
        report(
            client,
            order.pk + 1,
            {"failure_reason": REFUSED},
        ).status_code
        == 404
    )

    check_state(order, rider)


@pytest.mark.parametrize(
    "role,active",
    [
        ("rider", False),
        ("customer", True),
    ],
)
def test_service_permissions(rider, order, role, active):
    rider.role = role
    rider.is_active = active

    with pytest.raises(OrderError, match="Only active riders"):
        fail_delivery(
            rider=rider,
            order_id=order.pk,
            failure_reason=REFUSED,
        )

    check_state(order, rider)


@pytest.mark.parametrize(
    "status",
    [s for s in Order.Status.values if s != "out_for_delivery"],
)
def test_wrong_status(client, rider, order, status):
    Order.objects.filter(pk=order.pk).update(status=status)

    client.force_authenticate(user=rider)

    assert (
        report(
            client,
            order.pk,
            {"failure_reason": REFUSED},
        ).status_code
        == 400
    )

    order.refresh_from_db()

    assert order.status == status
    assert order.history.count() == 1


def test_history_rollback(rider, order):
    # Simulate a failure while writing order history.
    with patch.object(
        OrderStatusHistory.objects,
        "create",
        side_effect=RuntimeError("audit"),
    ):
        with pytest.raises(RuntimeError, match="audit"):
            fail_delivery(
                rider=rider,
                order_id=order.pk,
                failure_reason=REFUSED,
            )

    check_state(order, rider)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "second",
    ["other", "deliver"],
)
def test_race(order, rider, second):
    barrier = Barrier(2)

    def run(action):
        try:
            # Each thread uses its own database connection.
            user = User.objects.get(pk=rider.pk)

            # Start both requests at approximately the same time.
            barrier.wait(timeout=10)

            if action == "deliver":
                delivery_order(
                    rider=user,
                    order_id=order.pk,
                )
            else:
                fail_delivery(
                    rider=user,
                    order_id=order.pk,
                    failure_reason=action,
                )

            return action

        except OrderError:
            return None

        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, [REFUSED, second]))

    # Exactly one operation must succeed.
    assert results.count(None) == 1

    winner = next(x for x in results if x)

    if winner == "deliver":
        check_state(order, rider, "delivered")
    else:
        check_state(order, rider, "delivery_failed", winner)
