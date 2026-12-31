"""QuickCart order API and service tests. Run with pytest tests/test_orders.py on PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from queue import Queue
from threading import Barrier

import pytest
from django.db import IntegrityError, OperationalError, connections, transaction
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.cart.models import Cart
from apps.cart.services import add_item_to_cart
from apps.catalog.models import Category, Product
from apps.inventory.models import Inventory, StockMovement, Warehouse
from apps.inventory.services import InsufficientReservedStock, release_stock
from apps.orders import services
from apps.orders.models import Order, OrderItem, OrderStatusHistory

pytestmark = pytest.mark.django_db
DETAILS = {"address": "Balkumari Road", "area": "Thimi"}


# Fixtures: customer and client come from the project's conftest.py.
@pytest.fixture
def other_customer():
    return User.objects.create_user(email="othercustomer@example.com")


@pytest.fixture
def customer_client(client, customer):
    client.force_authenticate(user=customer)
    return client


@pytest.fixture
def warehouse():
    return Warehouse.objects.create(name="Thimi Warehouse", area="Thimi")


@pytest.fixture
def category():
    return Category.objects.create(name="Grocery")


@pytest.fixture
def product(category):
    return Product.objects.create(
        category=category, sku="RICE-001", name="Basmati Rice", price=Decimal("150.50")
    )


@pytest.fixture
def second_product(category):
    return Product.objects.create(
        category=category, sku="MILK-001", name="Fresh Milk", price=Decimal("100.00")
    )


@pytest.fixture
def inventory(warehouse, product):
    return Inventory.objects.create(warehouse=warehouse, product=product, available=20)


@pytest.fixture
def second_inventory(warehouse, second_product):
    return Inventory.objects.create(warehouse=warehouse, product=second_product, available=15)


@pytest.fixture
def populated_cart(customer, product, second_product):
    add_item_to_cart(customer=customer, product=product, quantity=2)
    add_item_to_cart(customer=customer, product=second_product, quantity=3)
    return Cart.objects.get(customer=customer)


@pytest.fixture
def stock(inventory, second_inventory, populated_cart):
    """Prepare a full checkout. Row 0 is rice and row 1 is milk."""
    return inventory, second_inventory


@pytest.fixture
def checkout_data():
    return DETAILS.copy()


def checkout(customer_client, key="abc", data=None):
    headers = {} if key is None else {"HTTP_IDEMPOTENCY_KEY": key}
    return customer_client.post(
        reverse("order-checkout"), DETAILS if data is None else data, format="json", **headers
    )


@pytest.fixture
def order(customer, stock):
    return services.place_order(customer=customer, idempotency_key="abc", **DETAILS)


def balances():
    return list(Inventory.objects.order_by("id").values_list("available", "reserved"))


def movements(kind):
    return StockMovement.objects.filter(type=kind).order_by("inventory_id")


# Checkout, pricing and historical snapshots
def test_checkout_contract(customer_client, customer, stock, checkout_data):
    cart = Cart.objects.get(customer=customer)
    response = checkout(
        customer_client,
        data={**checkout_data, "total": "0.01", "warehouse": 999, "status": "delivered"},
    )
    assert response.status_code == 201
    order = Order.objects.get()
    assert order.customer == customer
    assert order.warehouse == stock[0].warehouse
    assert order.total == Decimal("601.00")
    assert order.status == Order.Status.CONFIRMED
    assert order.rider is None
    assert Cart.objects.get(customer=customer) == cart
    assert not cart.items.exists()
    assert balances() == [(18, 2), (12, 3)]
    history = order.history.get()
    assert (history.from_status, history.to_status, history.changed_by) == (
        "",
        "confirmed",
        customer,
    )
    assert list(movements("reserved").values_list("inventory_id", "quantity", "created_by_id")) == [
        (stock[0].pk, 2, customer.pk),
        (stock[1].pk, 3, customer.pk),
    ]
    data = response.json()
    assert set(data) == {
        "id",
        "status",
        "warehouse_name",
        "address",
        "area",
        "total",
        "items",
        "created_at",
        "updated_at",
    }
    assert data["warehouse_name"] == "Thimi Warehouse"
    assert data["address"] == order.address == checkout_data["address"]
    assert data["area"] == order.area == checkout_data["area"]
    assert data["status"] == "confirmed"
    assert data["total"] == "601.00"
    assert len(data["items"]) == 2
    item = order.items.get(inventory=stock[0])
    assert item.line_total == Decimal("301.00")
    assert {
        "id": item.pk,
        "quantity": 2,
        "unit_price": "150.50",
        "line_total": "301.00",
        "product_name": "Basmati Rice",
    } in data["items"]
    milk = order.items.get(inventory=stock[1])
    assert {
        "id": milk.pk,
        "quantity": 3,
        "unit_price": "100.00",
        "line_total": "300.00",
        "product_name": "Fresh Milk",
    } in data["items"]
    Product.objects.update(name="Changed", price=Decimal("9.99"))
    assert customer_client.get(reverse("orders-detail", args=[order.pk])).json() == data


def test_current_price_and_longest_product_name(customer_client, stock, product):
    # Rename and reprice after the customer added rice to the cart.
    Product.objects.filter(pk=product.pk).update(name="A" * 120, price=Decimal("0.01"))
    assert checkout(customer_client).status_code == 201
    item = OrderItem.objects.get(inventory=stock[0])
    assert item.product_name == "A" * 120
    assert item.unit_price == Decimal("0.01")
    assert item.order.total == Decimal("300.02")


def test_exact_stock_and_case_insensitive_area(customer_client, stock, checkout_data):
    Inventory.objects.filter(pk=stock[0].pk).update(available=2, reserved=4)
    Inventory.objects.filter(pk=stock[1].pk).update(available=3)
    checkout_data["area"] = "  tHiMi  "
    assert checkout(customer_client, data=checkout_data).status_code == 201
    assert balances() == [(0, 6), (0, 3)]


# Warehouse selection and rejected checkouts
@pytest.mark.parametrize("reason", ["inactive", "wrong_area", "missing", "short", "eligible"])
def test_first_eligible_warehouse(customer_client, stock, reason):
    first = stock[0].warehouse
    if reason == "inactive":
        first.is_active = False
    if reason == "wrong_area":
        first.area = "Elsewhere"
    first.save()
    products = [row.product for row in stock]
    if reason == "missing":
        stock[1].delete()
    if reason == "short":
        Inventory.objects.filter(pk=stock[1].pk).update(available=2)
    for name in ["West", "North"]:
        warehouse = Warehouse.objects.create(name=name, area="Thimi")
        for product in products:
            Inventory.objects.create(warehouse=warehouse, product=product, available=10)
    assert checkout(customer_client).status_code == 201
    expected = "Thimi Warehouse" if reason == "eligible" else "West"
    assert Order.objects.get().warehouse.name == expected
    assert not StockMovement.objects.exclude(inventory__warehouse__name=expected).exists()


@pytest.mark.parametrize("reason", ["split", "short", "missing", "inactive_product", "area"])
def test_rejected_checkout_preserves_cart_and_stock(customer_client, stock, reason):
    if reason == "split":
        stock[1].warehouse = Warehouse.objects.create(name="West", area="Thimi")
        stock[1].save()
    elif reason == "short":
        Inventory.objects.filter(pk=stock[1].pk).update(available=2, reserved=8)
    elif reason == "missing":
        stock[0].delete()
    elif reason == "area":
        Warehouse.objects.update(area="Elsewhere")
    else:
        Product.objects.filter(pk=stock[0].product_id).update(is_active=False)
    before = balances()
    assert checkout(customer_client).status_code == 400
    assert balances() == before
    assert Cart.objects.get().items.count() == 2
    assert not Order.objects.exists()
    assert not StockMovement.objects.exists()


@pytest.mark.parametrize("create_cart", [False, True])
def test_empty_cart(customer_client, customer, create_cart):
    if create_cart:
        Cart.objects.create(customer=customer)
    assert checkout(customer_client).status_code == 400
    assert not Order.objects.exists()


# Idempotency and customer isolation
def test_retry_after_clear_and_refill(customer_client, customer, stock):
    first = checkout(customer_client, key=" abc ")
    assert first.status_code == 201
    assert checkout(customer_client).json() == first.json()
    add_item_to_cart(customer=customer, product=stock[0].product, quantity=1)
    retry = checkout(customer_client)
    assert retry.status_code == 201
    assert retry.json() == first.json()
    assert Cart.objects.get().items.get().quantity == 1
    assert Order.objects.count() == OrderStatusHistory.objects.count() == 1
    assert StockMovement.objects.count() == OrderItem.objects.count() == 2
    assert balances() == [(18, 2), (12, 3)]


@pytest.mark.parametrize("field", ["address", "area"])
def test_key_conflict(customer_client, order, stock, customer, field):
    add_item_to_cart(customer=customer, product=stock[0].product, quantity=1)
    response = checkout(customer_client, data={**DETAILS, field: "Changed"})
    assert response.status_code == 400
    assert "Idempotency" in str(response.data)
    assert Cart.objects.get().items.count() == 1
    assert balances() == [(18, 2), (12, 3)]


def test_customer_scope(customer_client, order, other_customer, stock):
    add_item_to_cart(customer=other_customer, product=stock[0].product, quantity=1)
    customer_client.force_authenticate(user=other_customer)
    response = checkout(customer_client)
    assert response.status_code == 201
    assert response.data["id"] != order.pk
    assert customer_client.get(reverse("orders-list")).json()["results"] == [response.json()]
    for pk in (order.pk, order.pk + 1000):
        assert customer_client.get(reverse("orders-detail", args=[pk])).status_code == 404
        assert customer_client.post(reverse("orders-cancel", args=[pk])).status_code == 404
    order.refresh_from_db()
    assert order.status == "confirmed"
    assert not movements("released").exists()


def test_retry_cancelled_order_does_not_reserve_again(customer_client, order):
    response = customer_client.post(reverse("orders-cancel", args=[order.pk]))
    assert response.status_code == 200
    retry = checkout(customer_client)
    assert retry.status_code == 201
    assert retry.json() == response.json()
    assert Order.objects.count() == 1
    assert movements("reserved").count() == 2
    assert balances() == [(20, 0), (15, 0)]


def test_new_key_creates_new_order_after_refill(customer_client, order, product, customer):
    add_item_to_cart(customer=customer, product=product, quantity=1)
    result = checkout(customer_client, key="next")
    assert result.status_code == 201
    assert result.data["id"] != order.pk
    assert result.data["total"] == "150.50"
    assert balances() == [(17, 3), (12, 3)]
    assert [row["id"] for row in customer_client.get(reverse("orders-list")).json()["results"]] == [
        result.data["id"],
        order.pk,
    ]


# Request validation and permissions
@pytest.mark.parametrize("key", [None, "", "   ", "x" * 65])
def test_invalid_header(customer_client, stock, key):
    result = checkout(customer_client, key=key)
    assert result.status_code == 400
    assert "Idempotency-Key" in result.data
    assert not Order.objects.exists()


def test_max_lengths(customer_client, stock, warehouse):
    Warehouse.objects.filter(pk=warehouse.pk).update(area="y" * 80)
    assert (
        checkout(
            customer_client, key="x" * 64, data={"area": "y" * 80, "address": "x" * 200}
        ).status_code
        == 201
    )


@pytest.mark.parametrize("field,limit", [("address", 200), ("area", 80)])
@pytest.mark.parametrize("value", ["missing", "  ", None, "oversized", []])
def test_invalid_body(customer_client, stock, field, limit, value):
    data = DETAILS.copy()
    if value == "missing":
        del data[field]
    else:
        data[field] = "x" * (limit + 1) if value == "oversized" else value
    result = checkout(customer_client, data=data)
    assert result.status_code == 400
    assert field in result.data
    assert not Order.objects.exists()


@pytest.mark.parametrize("role", [None, "packer", "rider", "admin"])
def test_permissions(client, role, order):
    if role:
        user = User.objects.create_user(
            email="staff@example.com", role=role, warehouse=order.warehouse
        )
        client.force_authenticate(user=user)
        with pytest.raises(services.OrderError, match="customers"):
            services.place_order(customer=user, idempotency_key="test", **DETAILS)
        with pytest.raises(services.OrderError, match="customers"):
            services.cancel_order(customer=user, order_id=order.pk)
    expected = 403 if role else 401
    assert checkout(client).status_code == expected
    assert client.get(reverse("orders-list")).status_code == expected
    assert client.get(reverse("orders-detail", args=[order.pk])).status_code == expected
    assert client.post(reverse("orders-cancel", args=[order.pk])).status_code == expected


def test_unsupported_methods_and_non_numeric_ids(customer_client, order):
    assert customer_client.get(reverse("order-checkout")).status_code == 405
    assert customer_client.post(reverse("orders-list")).status_code == 405
    url = reverse("orders-detail", args=[order.pk])
    assert customer_client.patch(url, {"status": "delivered"}).status_code == 405
    assert customer_client.delete(url).status_code == 405
    assert customer_client.get(reverse("orders-cancel", args=[order.pk])).status_code == 405
    assert customer_client.get(reverse("orders-list") + "abc/").status_code == 404
    order.refresh_from_db()
    assert order.status == "confirmed"


# Cancellation and stock release
def test_cancel_once(customer_client, order, customer, stock):
    url = reverse("orders-cancel", args=[order.pk])
    result = customer_client.post(url)
    assert result.status_code == 200
    assert result.data["status"] == "cancelled"
    assert customer_client.post(url).status_code == 400
    order.refresh_from_db()
    assert order.status == Order.Status.CANCELLED
    assert balances() == [(20, 0), (15, 0)]
    assert list(movements("released").values_list("inventory_id", "quantity", "created_by_id")) == [
        (stock[0].pk, 2, customer.pk),
        (stock[1].pk, 3, customer.pk),
    ]
    assert order.history.count() == 2
    event = order.history.last()
    assert (event.from_status, event.to_status, event.changed_by) == (
        "confirmed",
        "cancelled",
        customer,
    )
    assert order.items.count() == 2
    assert not Cart.objects.get().items.exists()


@pytest.mark.parametrize("status", [s for s in Order.Status if s != Order.Status.CONFIRMED])
def test_cancellation_status_gate(customer_client, order, status):
    Order.objects.filter(pk=order.pk).update(status=status)
    assert customer_client.post(reverse("orders-cancel", args=[order.pk])).status_code == 400
    order.refresh_from_db()
    assert order.status == status
    assert balances() == [(18, 2), (12, 3)]
    assert not movements("released").exists()
    assert order.history.count() == 1


@pytest.mark.parametrize("qty", [0, -1, 3])
def test_invalid_release(order, stock, customer, qty):
    with pytest.raises(InsufficientReservedStock if qty > 0 else ValueError):
        release_stock(inventory=stock[0], quantity=qty, user=customer)
    assert balances() == [(18, 2), (12, 3)]
    assert not movements("released").exists()


def test_release_refreshes_stale_inventory(order, stock, customer):
    row = release_stock(inventory=stock[0], quantity=1, user=customer)
    assert (row.available, row.reserved) == (19, 1)
    assert balances() == [(19, 1), (12, 3)]
    assert movements("released").get().quantity == 1


# Atomic rollback after partial writes
def test_cancellation_rollback(customer_client, order, stock):
    Inventory.objects.filter(pk=stock[1].pk).update(reserved=1)
    assert customer_client.post(reverse("orders-cancel", args=[order.pk])).status_code == 400
    order.refresh_from_db()
    assert order.status == "confirmed"
    assert order.history.count() == 1
    assert balances() == [(18, 2), (12, 1)]
    assert not movements("released").exists()


def test_checkout_rollback(customer, stock, monkeypatch):
    reserve = services.reserve_stock

    def fail_second(**kwargs):
        if movements("reserved").exists():
            raise RuntimeError("second reservation")
        return reserve(**kwargs)

    monkeypatch.setattr(services, "reserve_stock", fail_second)
    with pytest.raises(RuntimeError, match="second reservation"):
        services.place_order(customer=customer, idempotency_key="abc", **DETAILS)
    assert balances() == [(20, 0), (15, 0)]
    assert Cart.objects.get().items.count() == 2
    assert not StockMovement.objects.exists()
    assert not Order.objects.exists()
    assert not OrderItem.objects.exists()
    assert not OrderStatusHistory.objects.exists()


@pytest.mark.parametrize("operation", ["checkout", "cancel"])
def test_history_failure_rolls_back_every_write(customer, stock, monkeypatch, operation):
    def fail_history(**kwargs):
        raise RuntimeError("history unavailable")

    if operation == "cancel":
        order = services.place_order(customer=customer, idempotency_key="abc", **DETAILS)
    monkeypatch.setattr(OrderStatusHistory.objects, "create", fail_history)
    with pytest.raises(RuntimeError, match="history unavailable"):
        if operation == "checkout":
            services.place_order(customer=customer, idempotency_key="abc", **DETAILS)
        else:
            services.cancel_order(customer=customer, order_id=order.pk)
    if operation == "checkout":
        assert balances() == [(20, 0), (15, 0)]
        assert not StockMovement.objects.exists()
        assert not Order.objects.exists()
        assert not OrderItem.objects.exists()
        assert not OrderStatusHistory.objects.exists()
        assert Cart.objects.get().items.count() == 2
    else:
        assert Order.objects.get().status == "confirmed"
        assert balances() == [(18, 2), (12, 3)]
        assert not movements("released").exists()
        assert OrderStatusHistory.objects.count() == 1


# Bypass the services to exercise the database constraints themselves.
@pytest.mark.parametrize(
    "case", ["duplicate_key", "zero_total", "duplicate_line", "zero_qty", "zero_price"]
)
def test_database_guards(order, stock, case):
    with pytest.raises(IntegrityError), transaction.atomic():
        if case == "duplicate_key":
            Order.objects.create(
                customer=order.customer,
                warehouse=order.warehouse,
                address=order.address,
                area=order.area,
                total=order.total,
                idempotency_key=order.idempotency_key,
            )
        elif case == "zero_total":
            Order.objects.filter(pk=order.pk).update(total=0)
        elif case == "duplicate_line":
            OrderItem.objects.create(
                order=order,
                inventory=stock[0],
                product_name="Rice",
                unit_price=Decimal("150.50"),
                quantity=1,
            )
        elif case == "zero_qty":
            order.items.update(quantity=0)
        else:
            order.items.update(unit_price=0)
    assert Order.objects.count() == 1
    assert order.items.count() == 2


# PostgreSQL concurrency. Each thread uses its own connection and API client.
def race(users, action):
    start = Barrier(2)

    def worker(pk):
        try:
            customer_client = APIClient()
            customer_client.force_authenticate(user=User.objects.get(pk=pk))
            start.wait(timeout=10)
            response = action(customer_client)
            order_id = response.data["id"] if response.status_code < 300 else None
            return response.status_code, order_id
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(worker, [user.pk for user in users]))


@pytest.mark.django_db(transaction=True)
def test_competing_customers(customer, other_customer, stock, monkeypatch):
    Inventory.objects.filter(pk=stock[0].pk).update(available=2)
    add_item_to_cart(customer=other_customer, product=stock[0].product, quantity=2)
    # Both requests see enough stock before either takes an inventory lock.
    selected = Barrier(2)
    select = services.select_warehouse

    def synchronize(**kwargs):
        warehouse = select(**kwargs)
        selected.wait(timeout=10)
        return warehouse

    monkeypatch.setattr(services, "select_warehouse", synchronize)
    results = race([customer, other_customer], checkout)
    assert sorted(code for code, _ in results) == [201, 400]
    winner = Order.objects.get().customer
    assert balances() == [(0, 2), (12, 3) if winner == customer else (15, 0)]
    assert stock[0].movements.get().quantity == 2
    assert not Cart.objects.get(customer=winner).items.exists()
    assert Cart.objects.exclude(customer=winner).get().items.exists()


@pytest.mark.django_db(transaction=True)
def test_simultaneous_retry(customer, stock):
    results = race([customer, customer], checkout)
    assert results == [(201, Order.objects.get().pk)] * 2
    assert balances() == [(18, 2), (12, 3)]
    assert movements("reserved").count() == 2
    assert OrderStatusHistory.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_simultaneous_cancellation(customer, order, stock):
    # Extra reservations would allow a second release if the status gate raced.
    Inventory.objects.update(reserved=6)
    url = reverse("orders-cancel", args=[order.pk])
    results = race([customer, customer], lambda customer_client: customer_client.post(url))
    assert sorted(code for code, _ in results) == [200, 400]
    assert balances() == [(20, 4), (15, 3)]
    assert movements("released").count() == 2
    assert order.history.filter(to_status="cancelled").count() == 1


@pytest.mark.django_db(transaction=True)
def test_simultaneous_different_keys_share_one_cart(customer, stock):

    keys = Queue()
    keys.put("first")
    keys.put("second")

    def submit(client):
        return checkout(client, key=keys.get_nowait())

    results = race([customer, customer], submit)
    assert sorted(code for code, _ in results) == [201, 400]
    assert Order.objects.get().idempotency_key in {"first", "second"}
    assert not Cart.objects.get().items.exists()
    assert balances() == [(18, 2), (12, 3)]
    assert movements("reserved").count() == 2


@pytest.mark.parametrize("warehouse_count", [2, 10])
def test_warehouse_selection_query_count(
    populated_cart,
    product,
    second_product,
    django_assert_num_queries,
    warehouse_count,
):
    # Create warehouses without sufficient stock.
    for i in range(warehouse_count - 1):
        Warehouse.objects.create(
            name=f"Warehouse {i}",
            area="Thimi",
        )

    # Only the last warehouse can fulfill the order.
    warehouse = Warehouse.objects.create(
        name="Final Warehouse",
        area="Thimi",
    )

    for item in [product, second_product]:
        Inventory.objects.create(
            warehouse=warehouse,
            product=item,
            available=100,
        )

    cart_items = list(populated_cart.items.all())

    # Query count must remain constant.
    with django_assert_num_queries(2):
        selected = services.select_warehouse(
            area="Thimi",
            cart_items=cart_items,
        )

    assert selected == warehouse


def deactivate_warehouse(admin_client, warehouse):
    # An unchecked checkbox is omitted from the submitted form.
    return admin_client.post(
        reverse("admin:inventory_warehouse_change", args=[warehouse.pk]),
        {
            "name": warehouse.name,
            "area": warehouse.area,
            "_save": "Save",
        },
    )


@pytest.mark.parametrize(
    "status",
    [
        "confirmed",
        "preparing",
        "ready",
        "out_for_delivery",
        "delivery_failed",
    ],
)
def test_block_warehouse_closure(admin_client, order, warehouse, status):
    order.status = status
    order.save(update_fields=["status"])

    response = deactivate_warehouse(admin_client, warehouse)

    assert response.status_code == 200
    assert "is_active" in response.context["adminform"].form.errors

    warehouse.refresh_from_db()
    assert warehouse.is_active


@pytest.mark.parametrize(
    "status",
    [None, "cancelled", "delivered", "returned"],
)
def test_allow_warehouse_closure(admin_client, warehouse, customer, status):
    if status:
        Order.objects.create(
            warehouse=warehouse,
            customer=customer,
            status=status,
            total=10,
            idempotency_key="done",
            **DETAILS,
        )

    response = deactivate_warehouse(admin_client, warehouse)

    assert response.status_code == 302

    warehouse.refresh_from_db()
    assert not warehouse.is_active


@pytest.mark.django_db(transaction=True)
def test_checkout_blocks_concurrent_closure(customer, stock, warehouse, admin_client):
    def attempt_closure_lock():
        # Simulate another database connection attempting to lock the warehouse.
        try:
            with transaction.atomic():
                Warehouse.objects.select_for_update(nowait=True).get(pk=warehouse.pk)
        finally:
            connections.close_all()

    with transaction.atomic():
        services.place_order(
            customer=customer,
            idempotency_key="test",
            **DETAILS,
        )

        with ThreadPoolExecutor(max_workers=1) as pool:
            with pytest.raises(OperationalError) as error:
                pool.submit(attempt_closure_lock).result(timeout=10)

            # PostgreSQL error code for lock_not_available.
            assert error.value.__cause__.sqlstate == "55P03"

    response = deactivate_warehouse(admin_client, warehouse)

    assert "is_active" in response.context["adminform"].form.errors

    warehouse.refresh_from_db()
    assert warehouse.is_active


@pytest.mark.django_db(transaction=True)
def test_warehouse_closed_after_selection(monkeypatch, customer, stock, warehouse):
    select = services.select_warehouse

    def close_warehouse():
        try:
            Warehouse.objects.filter(pk=warehouse.pk).update(is_active=False)
        finally:
            connections.close_all()

    def close_after_selection(**kwargs):
        chosen = select(**kwargs)

        # Simulate warehouse deactivation before checkout acquires its lock.
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(close_warehouse).result(timeout=10)

        return chosen

    monkeypatch.setattr(
        services,
        "select_warehouse",
        close_after_selection,
    )

    before = balances()

    with pytest.raises(services.OrderError, match="no longer active"):
        services.place_order(
            customer=customer,
            idempotency_key="test",
            **DETAILS,
        )

    warehouse.refresh_from_db()

    assert not warehouse.is_active
    assert not Order.objects.exists()
    assert not StockMovement.objects.exists()
    assert balances() == before
    assert customer.cart.items.count() == 2
