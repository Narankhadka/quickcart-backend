import pytest
from django.urls import reverse

from apps.accounts.models import User
from apps.catalog.models import Category, Product
from apps.inventory.models import Inventory, Warehouse
from apps.orders.models import Order, OrderItem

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
def api(client, rider):
    client.force_authenticate(user=rider)
    return client


@pytest.fixture
def order(customer, rider):
    return Order.objects.create(
        customer=customer,
        warehouse=rider.warehouse,
        rider=rider,
        status="ready",
        address="Balkumari Road",
        area="Thimi",
        total=300,
        idempotency_key="first",
    )


def detail(order):
    return reverse(
        "rider-orders-detail",
        args=[order.pk],
    )


@pytest.mark.parametrize(
    "status",
    ["ready", "out_for_delivery"],
)
def test_visible_order(api, order, status):
    order.status = status
    order.save()

    product = Product.objects.create(
        category=Category.objects.create(name="Food"),
        name="Rice",
        sku="R1",
        price=100,
    )

    stock = Inventory.objects.create(
        warehouse=order.warehouse,
        product=product,
        reserved=3,
    )

    item = OrderItem.objects.create(
        order=order,
        inventory=stock,
        product_name="Rice",
        quantity=3,
        unit_price=100,
    )

    response = api.get(detail(order))

    assert response.status_code == 200

    data = response.json()

    # An exact field list detects accidental exposure
    # of prices or unnecessary customer information.
    assert set(data) == {
        "id",
        "status",
        "warehouse_name",
        "address",
        "area",
        "items",
        "created_at",
    }

    assert data["id"] == order.pk
    assert data["status"] == status
    assert data["warehouse_name"] == "East"
    assert data["address"] == order.address
    assert data["area"] == order.area

    assert data["items"] == [
        {
            "id": item.pk,
            "product_name": "Rice",
            "quantity": 3,
        }
    ]

    listing = api.get(reverse("rider-orders-list"))

    assert listing.status_code == 200
    assert listing.json() == [data]


@pytest.mark.parametrize(
    "role",
    [None, "customer", "packer", "admin", "inactive"],
)
def test_permission(client, rider, order, role):
    if role == "inactive":
        # Bypass JWT to exercise IsRider's own account check.
        rider.is_active = False

    elif role:
        rider.role = role

    if role:
        client.force_authenticate(user=rider)

    expected = 403 if role else 401

    assert client.get(reverse("rider-orders-list")).status_code == expected

    assert client.get(detail(order)).status_code == expected


@pytest.mark.parametrize("assigned", [True, False])
def test_other_or_unassigned(api, order, assigned):
    order.rider = None

    if assigned:
        # Another rider in the same warehouse must
        # still be unable to access this order.
        order.rider = User.objects.create_user(
            "other@example.com",
            role="rider",
            warehouse=order.warehouse,
        )

    order.save()

    assert api.get(reverse("rider-orders-list")).json() == []

    assert api.get(detail(order)).status_code == 404


@pytest.mark.parametrize(
    "status",
    [
        "confirmed",
        "preparing",
        "delivered",
        "cancelled",
        "delivery_failed",
        "returned",
    ],
)
def test_hidden_status(api, order, status):
    order.status = status
    order.save()

    assert api.get(reverse("rider-orders-list")).json() == []

    assert api.get(detail(order)).status_code == 404


def test_read_only(api, order):
    # Riders must not modify orders through generic CRUD endpoints.
    assert (
        api.post(
            reverse("rider-orders-list"),
            {},
        ).status_code
        == 405
    )

    assert (
        api.put(
            detail(order),
            {},
        ).status_code
        == 405
    )

    assert (
        api.patch(
            detail(order),
            {"status": "delivered"},
        ).status_code
        == 405
    )

    assert api.delete(detail(order)).status_code == 405

    order.refresh_from_db()

    assert order.status == "ready"


def test_list_queries(api, order, django_assert_num_queries):
    # Create an extra row to test query scaling
    # without running the assignment service.
    order.pk = None
    order.idempotency_key = "second"
    order.save()

    route = reverse("rider-orders-list")

    # One query joins orders with warehouses.
    # Another query fetches items for all orders.
    with django_assert_num_queries(2):
        response = api.get(route)

    assert response.status_code == 200
    assert len(response.json()) == 2
