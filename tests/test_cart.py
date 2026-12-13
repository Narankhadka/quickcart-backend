from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier

import pytest
from django.db import IntegrityError, connections, transaction
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.cart.models import Cart, CartItem
from apps.cart.services import (
    CartError,
    CartItemNotFoundError,
    add_item_to_cart,
    get_cart_summary,
    remove_cart_item,
    update_cart_item,
)
from apps.catalog.models import Category, Product
from apps.inventory.models import Inventory, StockMovement, Warehouse

pytestmark = pytest.mark.django_db


# ========================================
# Fixtures
# ========================================


@pytest.fixture
def customer():
    return User.objects.create_user(
        email="cartcustomer@example.com",
        password="TestPass123!",
        role="customer",
    )


@pytest.fixture
def cart_client(customer):
    client = APIClient()
    client.force_authenticate(user=customer)
    return client


@pytest.fixture
def category():
    return Category.objects.create(name="Cart Grocery")


@pytest.fixture
def product(category):
    return Product.objects.create(
        category=category,
        name="Rice",
        sku="CART-RICE-001",
        price=Decimal("1200.00"),
        is_active=True,
    )


@pytest.fixture
def second_product(category):
    return Product.objects.create(
        category=category,
        name="Milk",
        sku="CART-MILK-001",
        price=Decimal("100.00"),
        is_active=True,
    )


@pytest.fixture
def cart(customer):
    return Cart.objects.create(customer=customer)


@pytest.fixture
def cart_item(cart, product):
    return CartItem.objects.create(
        cart=cart,
        product=product,
        quantity=2,
    )


# ========================================
# Empty Cart Tests
# ========================================


def test_empty_cart(cart_client, customer):
    response = cart_client.get(reverse("cart-items-list"))

    assert response.status_code == 200
    assert response.data == []
    assert not Cart.objects.filter(customer=customer).exists()


def test_empty_cart_summary(cart_client, customer):
    response = cart_client.get(reverse("cart-summary"))

    assert response.status_code == 200
    assert response.data["total_items"] == 0
    assert response.data["total_quantity"] == 0
    assert response.data["subtotal"] == "0.00"
    assert response.data["items"] == []
    assert not Cart.objects.filter(customer=customer).exists()


# ========================================
# Add CartItem Tests
# ========================================


@pytest.mark.parametrize("quantity", [1, 5, 50])
def test_add_cart_item(cart_client, customer, product, quantity):
    response = cart_client.post(
        reverse("cart-items-list"),
        {
            "product": product.pk,
            "quantity": quantity,
        },
        format="json",
    )

    assert response.status_code == 201
    assert response.data["quantity"] == quantity

    item = CartItem.objects.get(cart__customer=customer)

    assert item.product == product
    assert item.quantity == quantity
    assert Decimal(response.data["line_total"]) == (product.price * quantity)


@pytest.mark.parametrize("quantity", [-1, 0, 51])
def test_add_invalid_quantity(cart_client, product, quantity):
    response = cart_client.post(
        reverse("cart-items-list"),
        {
            "product": product.pk,
            "quantity": quantity,
        },
        format="json",
    )

    assert response.status_code == 400
    assert not CartItem.objects.exists()


def test_duplicate_product(cart_client, cart_item):
    response = cart_client.post(
        reverse("cart-items-list"),
        {
            "product": cart_item.product_id,
            "quantity": 5,
        },
        format="json",
    )

    assert response.status_code == 400
    assert CartItem.objects.count() == 1

    cart_item.refresh_from_db()
    assert cart_item.quantity == 2


def test_add_inactive_product(cart_client, product):
    product.is_active = False
    product.save(update_fields=["is_active"])

    response = cart_client.post(
        reverse("cart-items-list"),
        {
            "product": product.pk,
            "quantity": 2,
        },
        format="json",
    )

    assert response.status_code == 400
    assert not CartItem.objects.exists()


def test_multiple_products_in_cart(
    cart_client,
    cart_item,
    second_product,
):
    response = cart_client.post(
        reverse("cart-items-list"),
        {
            "product": second_product.pk,
            "quantity": 3,
        },
        format="json",
    )

    assert response.status_code == 201
    assert Cart.objects.count() == 1
    assert CartItem.objects.filter(cart=cart_item.cart).count() == 2


# ========================================
# Update CartItem Tests
# ========================================


@pytest.mark.parametrize("quantity", [1, 5, 50])
def test_update_cart_item(cart_client, cart_item, quantity):
    response = cart_client.patch(
        reverse("cart-items-detail", args=[cart_item.pk]),
        {"quantity": quantity},
        format="json",
    )

    assert response.status_code == 200
    assert response.data["quantity"] == quantity

    cart_item.refresh_from_db()

    assert cart_item.quantity == quantity
    assert Decimal(response.data["line_total"]) == (cart_item.product.price * quantity)


@pytest.mark.parametrize("quantity", [-1, 0, 51])
def test_update_invalid_quantity(cart_client, cart_item, quantity):
    response = cart_client.patch(
        reverse("cart-items-detail", args=[cart_item.pk]),
        {"quantity": quantity},
        format="json",
    )

    assert response.status_code == 400

    cart_item.refresh_from_db()
    assert cart_item.quantity == 2


def test_update_inactive_product(cart_client, cart_item):
    product = cart_item.product
    product.is_active = False
    product.save(update_fields=["is_active"])

    response = cart_client.patch(
        reverse("cart-items-detail", args=[cart_item.pk]),
        {"quantity": 5},
        format="json",
    )

    assert response.status_code == 400

    cart_item.refresh_from_db()
    assert cart_item.quantity == 2


# ========================================
# Delete CartItem Tests
# ========================================


def test_remove_cart_item(cart_client, cart_item):
    product_id = cart_item.product_id
    cart_id = cart_item.cart_id

    response = cart_client.delete(reverse("cart-items-detail", args=[cart_item.pk]))

    assert response.status_code == 204
    assert not CartItem.objects.filter(pk=cart_item.pk).exists()
    assert Product.objects.filter(pk=product_id).exists()
    assert Cart.objects.filter(pk=cart_id).exists()


def test_remove_inactive_product(cart_client, cart_item):
    product = cart_item.product
    product.is_active = False
    product.save(update_fields=["is_active"])

    response = cart_client.delete(reverse("cart-items-detail", args=[cart_item.pk]))

    assert response.status_code == 204
    assert not CartItem.objects.filter(pk=cart_item.pk).exists()


# ========================================
# Cart Summary Tests
# ========================================


def test_cart_summary(cart_client, cart_item, second_product):
    CartItem.objects.create(
        cart=cart_item.cart,
        product=second_product,
        quantity=3,
    )

    response = cart_client.get(reverse("cart-summary"))

    assert response.status_code == 200
    assert response.data["total_items"] == 2
    assert response.data["total_quantity"] == 5
    assert response.data["subtotal"] == "2700.00"
    assert len(response.data["items"]) == 2


def test_summary_excludes_inactive_product(
    cart_client,
    cart_item,
    second_product,
):
    CartItem.objects.create(
        cart=cart_item.cart,
        product=second_product,
        quantity=3,
    )

    product = cart_item.product
    product.is_active = False
    product.save(update_fields=["is_active"])

    response = cart_client.get(reverse("cart-summary"))

    assert response.status_code == 200
    assert response.data["total_items"] == 2
    assert response.data["total_quantity"] == 5
    assert response.data["subtotal"] == "300.00"


def test_summary_uses_latest_product_price(cart_client, cart_item):
    product = cart_item.product
    product.price = Decimal("1500.00")
    product.save(update_fields=["price"])

    response = cart_client.get(reverse("cart-summary"))

    assert response.status_code == 200
    assert response.data["subtotal"] == "3000.00"
    assert response.data["items"][0]["line_total"] == "3000.00"


# ========================================
# Authentication and Permission Tests
# ========================================


@pytest.mark.parametrize(
    "url_name",
    ["cart-items-list", "cart-summary"],
)
def test_unauthenticated_access(url_name):
    client = APIClient()

    response = client.get(reverse(url_name))

    assert response.status_code == 401


@pytest.mark.parametrize("role", ["admin", "packer", "rider"])
def test_non_customer_access(role):
    user = User.objects.create_user(
        email=f"{role}@carttest.example.com",
        password="TestPass123!",
        role=role,
    )

    client = APIClient()
    client.force_authenticate(user=user)

    list_response = client.get(reverse("cart-items-list"))
    summary_response = client.get(reverse("cart-summary"))

    assert list_response.status_code == 403
    assert summary_response.status_code == 403


# ========================================
# Cart Ownership Tests
# ========================================


def test_customer_cannot_access_other_cart(cart_client, product):
    other_customer = User.objects.create_user(
        email="other@example.com",
        password="TestPass123!",
        role="customer",
    )

    other_cart = Cart.objects.create(customer=other_customer)

    other_item = CartItem.objects.create(
        cart=other_cart,
        product=product,
        quantity=2,
    )

    url = reverse("cart-items-detail", args=[other_item.pk])

    list_response = cart_client.get(reverse("cart-items-list"))
    summary_response = cart_client.get(reverse("cart-summary"))

    update_response = cart_client.patch(
        url,
        {"quantity": 10},
        format="json",
    )

    delete_response = cart_client.delete(url)

    assert list_response.status_code == 200
    assert list_response.data == []

    assert summary_response.status_code == 200
    assert summary_response.data["items"] == []
    assert summary_response.data["subtotal"] == "0.00"

    assert update_response.status_code == 404
    assert delete_response.status_code == 404

    other_item.refresh_from_db()
    assert other_item.quantity == 2


# ========================================
# Database Constraint Tests
# ========================================


def test_customer_cannot_have_multiple_carts(cart):
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Cart.objects.create(
                customer=cart.customer,
            )


def test_duplicate_cart_product_constraint(cart_item):
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            CartItem.objects.create(
                cart=cart_item.cart,
                product=cart_item.product,
                quantity=5,
            )


def test_zero_quantity_constraint(cart, product):
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            CartItem.objects.create(
                cart=cart,
                product=product,
                quantity=0,
            )


# ========================================
# Service Layer Tests
# ========================================


@pytest.mark.parametrize("quantity", [-1, 0, 51])
def test_service_rejects_invalid_quantity(
    customer,
    cart_item,
    second_product,
    quantity,
):
    with pytest.raises(CartError):
        add_item_to_cart(
            customer=customer,
            product=second_product,
            quantity=quantity,
        )

    with pytest.raises(CartError):
        update_cart_item(
            customer=customer,
            item_id=cart_item.pk,
            quantity=quantity,
        )

    cart_item.refresh_from_db()

    assert cart_item.quantity == 2
    assert CartItem.objects.count() == 1


def test_service_rejects_inactive_products(
    customer,
    cart_item,
    second_product,
):
    second_product.is_active = False
    second_product.save(update_fields=["is_active"])

    with pytest.raises(CartError):
        add_item_to_cart(
            customer=customer,
            product=second_product,
            quantity=2,
        )

    product = cart_item.product
    product.is_active = False
    product.save(update_fields=["is_active"])

    with pytest.raises(CartError):
        update_cart_item(
            customer=customer,
            item_id=cart_item.pk,
            quantity=5,
        )

    cart_item.refresh_from_db()

    assert cart_item.quantity == 2
    assert CartItem.objects.count() == 1


def test_service_item_not_found(customer, cart):
    with pytest.raises(CartItemNotFoundError):
        update_cart_item(
            customer=customer,
            item_id=1,
            quantity=5,
        )

    with pytest.raises(CartItemNotFoundError):
        remove_cart_item(
            customer=customer,
            item_id=1,
        )


def test_non_customer_cannot_use_cart_service(
    product,
    second_product,
):
    admin = User.objects.create_user(
        email="cartadmin@example.com",
        password="TestPass123!",
        role="admin",
    )

    cart = Cart.objects.create(customer=admin)

    item = CartItem.objects.create(
        cart=cart,
        product=product,
        quantity=2,
    )

    with pytest.raises(CartError):
        add_item_to_cart(
            customer=admin,
            product=second_product,
            quantity=2,
        )

    with pytest.raises(CartError):
        update_cart_item(
            customer=admin,
            item_id=item.pk,
            quantity=5,
        )

    with pytest.raises(CartError):
        remove_cart_item(
            customer=admin,
            item_id=item.pk,
        )

    with pytest.raises(CartError):
        get_cart_summary(customer=admin)

    item.refresh_from_db()

    assert item.quantity == 2


# ========================================
# Inventory Integrity Tests
# ========================================


def test_cart_operations_do_not_change_inventory(
    cart_client,
    product,
):
    warehouse = Warehouse.objects.create(
        name="Cart Test Warehouse",
        area="Kathmandu",
    )

    inventory = Inventory.objects.create(
        warehouse=warehouse,
        product=product,
        available=100,
        reserved=10,
    )

    initial_movement_count = StockMovement.objects.count()

    def assert_inventory_unchanged():
        inventory.refresh_from_db()

        assert inventory.available == 100
        assert inventory.reserved == 10
        assert StockMovement.objects.count() == initial_movement_count
        assert Inventory.objects.filter(product=product).count() == 1

    response = cart_client.post(
        reverse("cart-items-list"),
        {
            "product": product.pk,
            "quantity": 5,
        },
        format="json",
    )

    assert response.status_code == 201
    assert_inventory_unchanged()

    item_id = response.data["id"]
    detail_url = reverse("cart-items-detail", args=[item_id])

    response = cart_client.patch(
        detail_url,
        {"quantity": 10},
        format="json",
    )

    assert response.status_code == 200
    assert_inventory_unchanged()

    response = cart_client.get(reverse("cart-summary"))

    assert response.status_code == 200
    assert response.data["subtotal"] == "12000.00"
    assert_inventory_unchanged()

    response = cart_client.delete(detail_url)

    assert response.status_code == 204
    assert_inventory_unchanged()

    response = cart_client.get(reverse("cart-summary"))

    assert response.status_code == 200
    assert response.data["subtotal"] == "0.00"
    assert response.data["items"] == []


# ========================================
# Concurrency Tests
# ========================================


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("existing_cart", [False, True])
def test_concurrent_add_same_product(
    customer,
    product,
    existing_cart,
):
    if existing_cart:
        Cart.objects.create(customer=customer)

    customer_id = customer.pk
    product_id = product.pk
    barrier = Barrier(2)

    def add_product():
        try:
            user = User.objects.get(pk=customer_id)

            client = APIClient()
            client.force_authenticate(user=user)

            barrier.wait(timeout=10)

            response = client.post(
                reverse("cart-items-list"),
                {
                    "product": product_id,
                    "quantity": 2,
                },
                format="json",
            )

            return response.status_code

        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(add_product)
        second = executor.submit(add_product)

        results = [
            first.result(),
            second.result(),
        ]

    assert sorted(results) == [201, 400]

    assert (
        Cart.objects.filter(
            customer_id=customer_id,
        ).count()
        == 1
    )

    items = CartItem.objects.filter(
        cart__customer_id=customer_id,
    )

    assert items.count() == 1
    assert items.get().quantity == 2
