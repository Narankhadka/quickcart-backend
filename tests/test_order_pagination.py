import pytest
from django.urls import reverse

from apps.accounts.models import User
from apps.inventory.models import Warehouse
from apps.orders.models import Order


def make_order(customer, warehouse, key):
    return Order.objects.create(
        customer=customer,
        warehouse=warehouse,
        address="Balkumari Road",
        area="Thimi",
        total=100,
        idempotency_key=str(key),
    ).pk


@pytest.mark.django_db
@pytest.mark.parametrize(
    "route",
    ["orders-list", "warehouse-orders-list"],
)
def test_order_pagination(client, customer, route):
    warehouse = Warehouse.objects.create(name="East", area="Thimi")
    url = reverse(route)

    # Create an order that must remain hidden.
    if route == "orders-list":
        user = customer
        other = User.objects.create_user("other@example.com")
        make_order(other, warehouse, "hidden")
    else:
        user = User.objects.create_user(
            "packer@example.com",
            role=User.Role.PACKER,
            warehouse=warehouse,
        )
        other_warehouse = Warehouse.objects.create(name="West", area="Thimi")
        make_order(customer, other_warehouse, "hidden")

    client.force_authenticate(user=user)

    # Verify empty pagination and data isolation.
    assert client.get(url).json() == {
        "count": 0,
        "next": None,
        "previous": None,
        "results": [],
    }

    # Create 21 visible orders.
    ids = [make_order(customer, warehouse, i) for i in range(21)]
    ids.reverse()

    # First page must contain 20 orders.
    first = client.get(url).json()
    assert first["count"] == 21
    assert first["previous"] is None
    assert first["next"]
    assert [row["id"] for row in first["results"]] == ids[:20]

    # Second page must contain the remaining order.
    second = client.get(first["next"]).json()
    assert second["count"] == 21
    assert second["next"] is None
    assert [row["id"] for row in second["results"]] == ids[20:]
    assert second["previous"]

    # Previous page must return the original results.
    assert client.get(second["previous"]).json() == first

    # Invalid page must return 404.
    assert client.get(url, {"page": 3}).status_code == 404
