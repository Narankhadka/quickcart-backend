from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.catalog.models import Category, Product

pytestmark = pytest.mark.django_db

CATEGORY_URL = "/api/v1/categories/"
PRODUCT_URL = "/api/v1/products/"


# ==================== FIXTURES ====================


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def admin_user():
    return User.objects.create_user(
        email="admin@example.com",
        password="TestPassword123!",
        role="admin",
    )


@pytest.fixture
def customer():
    return User.objects.create_user(
        email="customer@example.com",
        password="TestPassword123!",
        role="customer",
    )


@pytest.fixture
def category():
    return Category.objects.create(name="Grocery")


@pytest.fixture
def product(category):
    return Product.objects.create(
        sku="RICE-001",
        name="Rice",
        category=category,
        price=Decimal("150.00"),
    )


@pytest.fixture
def product_data(category):
    return {
        "sku": "MILK-001",
        "name": "Milk",
        "category": category.pk,
        "price": "80.00",
    }


# ==================== CATEGORY TESTS ====================


def test_category_list(client, category):
    response = client.get(CATEGORY_URL)

    assert response.status_code == 200
    assert response.data["count"] == 1
    assert response.data["results"][0]["name"] == "Grocery"


def test_category_create(client, admin_user):
    client.force_authenticate(user=admin_user)

    response = client.post(
        CATEGORY_URL,
        {"name": "Beverages"},
        format="json",
    )

    assert response.status_code == 201
    assert Category.objects.filter(name="Beverages").exists()


def test_category_detail(client, category):
    response = client.get(f"{CATEGORY_URL}{category.pk}/")

    assert response.status_code == 200
    assert response.data["name"] == category.name
    assert response.data["id"] == category.pk


def test_category_update(client, admin_user, category):
    client.force_authenticate(user=admin_user)

    response = client.patch(
        f"{CATEGORY_URL}{category.pk}/",
        {"name": "Food"},
        format="json",
    )

    assert response.status_code == 200

    category.refresh_from_db()
    assert category.name == "Food"


def test_category_not_found(client):
    response = client.get(f"{CATEGORY_URL}999999/")

    assert response.status_code == 404


def test_duplicate_category(client, admin_user, category):
    client.force_authenticate(user=admin_user)

    response = client.post(
        CATEGORY_URL,
        {"name": category.name},
        format="json",
    )

    assert response.status_code == 400
    assert "name" in response.data


@pytest.mark.parametrize(
    "name",
    ["", "   ", "A" * 81],
)
def test_invalid_category_name(client, admin_user, name):
    client.force_authenticate(user=admin_user)

    response = client.post(
        CATEGORY_URL,
        {"name": name},
        format="json",
    )

    assert response.status_code == 400
    assert "name" in response.data


# ==================== PRODUCT TESTS ====================


def test_product_list(client, product):
    response = client.get(PRODUCT_URL)

    assert response.status_code == 200
    assert response.data["count"] == 1
    assert response.data["results"][0]["name"] == "Rice"


def test_product_create(client, admin_user, product_data):
    client.force_authenticate(user=admin_user)

    response = client.post(
        PRODUCT_URL,
        product_data,
        format="json",
    )

    assert response.status_code == 201

    product = Product.objects.get(sku="MILK-001")

    assert product.price == Decimal("80.00")
    assert product.is_active is True
    assert product.category_id == product_data["category"]


def test_product_detail(client, product):
    response = client.get(f"{PRODUCT_URL}{product.pk}/")

    assert response.status_code == 200
    assert response.data["sku"] == product.sku
    assert response.data["category_name"] == "Grocery"
    assert response.data["price"] == "150.00"


def test_product_update(client, admin_user, product):
    client.force_authenticate(user=admin_user)

    response = client.patch(
        f"{PRODUCT_URL}{product.pk}/",
        {"price": "200.00"},
        format="json",
    )

    assert response.status_code == 200

    product.refresh_from_db()

    assert product.price == Decimal("200.00")
    assert product.name == "Rice"
    assert product.sku == "RICE-001"


def test_product_not_found(client):
    response = client.get(f"{PRODUCT_URL}999999/")

    assert response.status_code == 404


# ==================== SEARCH AND PAGINATION ====================


def test_product_search(client, product):
    response = client.get(
        PRODUCT_URL,
        {"search": "rice"},
    )

    assert response.status_code == 200
    assert response.data["count"] == 1
    assert response.data["results"][0]["name"] == "Rice"


def test_product_search_no_results(client, product):
    response = client.get(
        PRODUCT_URL,
        {"search": "unknown"},
    )

    assert response.status_code == 200
    assert response.data["count"] == 0
    assert response.data["results"] == []


def test_product_pagination(client, category):
    for i in range(25):
        Product.objects.create(
            sku=f"SKU-{i}",
            name=f"Product {i}",
            category=category,
            price=Decimal("100.00"),
        )

    response = client.get(PRODUCT_URL, {"page": 1})

    assert response.status_code == 200
    assert response.data["count"] == 25
    assert len(response.data["results"]) == 20
    assert response.data["next"] is not None

    response = client.get(PRODUCT_URL, {"page": 2})

    assert response.status_code == 200
    assert len(response.data["results"]) == 5


# ==================== PRODUCT VALIDATION ====================


@pytest.mark.parametrize(
    "price",
    ["0.00", "-100.00", "abc", "10.123", "100000000.00"],
)
def test_invalid_price(client, admin_user, product_data, price):
    client.force_authenticate(user=admin_user)

    product_data["price"] = price

    response = client.post(
        PRODUCT_URL,
        product_data,
        format="json",
    )

    assert response.status_code == 400
    assert "price" in response.data
    assert not Product.objects.filter(sku="MILK-001").exists()


def test_duplicate_sku(client, admin_user, product, product_data):
    client.force_authenticate(user=admin_user)

    product_data["sku"] = product.sku

    response = client.post(
        PRODUCT_URL,
        product_data,
        format="json",
    )

    assert response.status_code == 400
    assert "sku" in response.data


def test_invalid_category(client, admin_user, product_data):
    client.force_authenticate(user=admin_user)

    product_data["category"] = 999999

    response = client.post(
        PRODUCT_URL,
        product_data,
        format="json",
    )

    assert response.status_code == 400
    assert "category" in response.data


@pytest.mark.parametrize(
    "field",
    ["sku", "name", "category", "price"],
)
def test_missing_product_fields(client, admin_user, product_data, field):
    client.force_authenticate(user=admin_user)

    product_data.pop(field)

    response = client.post(
        PRODUCT_URL,
        product_data,
        format="json",
    )

    assert response.status_code == 400
    assert field in response.data


def test_category_name_read_only(client, admin_user, product_data):
    client.force_authenticate(user=admin_user)

    product_data["category_name"] = "Fake Category"

    response = client.post(
        PRODUCT_URL,
        product_data,
        format="json",
    )

    assert response.status_code == 201
    assert response.data["category_name"] == "Grocery"


# ==================== PERMISSION TESTS ====================


@pytest.mark.parametrize("url", [CATEGORY_URL, PRODUCT_URL])
def test_anonymous_cannot_create(client, url):
    response = client.post(url, {}, format="json")

    assert response.status_code == 401


@pytest.mark.parametrize("url", [CATEGORY_URL, PRODUCT_URL])
def test_customer_cannot_create(client, customer, url):
    client.force_authenticate(user=customer)

    response = client.post(url, {}, format="json")

    assert response.status_code == 403


def test_customer_cannot_update_product(client, customer, product):
    client.force_authenticate(user=customer)

    response = client.patch(
        f"{PRODUCT_URL}{product.pk}/",
        {"price": "200.00"},
        format="json",
    )

    assert response.status_code == 403

    product.refresh_from_db()
    assert product.price == Decimal("150.00")


def test_customer_cannot_update_category(client, customer, category):
    client.force_authenticate(user=customer)

    response = client.patch(
        f"{CATEGORY_URL}{category.pk}/",
        {"name": "Changed"},
        format="json",
    )

    assert response.status_code == 403


def test_admin_cannot_delete_product(client, admin_user, product):
    client.force_authenticate(user=admin_user)

    response = client.delete(f"{PRODUCT_URL}{product.pk}/")

    assert response.status_code == 405
    assert Product.objects.filter(pk=product.pk).exists()


def test_admin_cannot_delete_category(client, admin_user, category):
    client.force_authenticate(user=admin_user)

    response = client.delete(f"{CATEGORY_URL}{category.pk}/")

    assert response.status_code == 405
    assert Category.objects.filter(pk=category.pk).exists()


# ==================== PRODUCT DEACTIVATION ====================


def test_admin_can_deactivate_product(client, admin_user, product):
    client.force_authenticate(user=admin_user)

    response = client.patch(
        f"{PRODUCT_URL}{product.pk}/",
        {"is_active": False},
        format="json",
    )

    assert response.status_code == 200

    product.refresh_from_db()
    assert product.is_active is False


def test_inactive_product_hidden_from_public(client, product):
    product.is_active = False
    product.save()

    response = client.get(PRODUCT_URL)

    assert response.status_code == 200
    assert response.data["count"] == 0

    response = client.get(f"{PRODUCT_URL}{product.pk}/")

    assert response.status_code == 404


def test_inactive_product_hidden_from_customer(client, customer, product):
    client.force_authenticate(user=customer)

    product.is_active = False
    product.save()

    response = client.get(PRODUCT_URL)

    assert response.status_code == 200
    assert response.data["count"] == 0

    response = client.get(f"{PRODUCT_URL}{product.pk}/")

    assert response.status_code == 404


def test_admin_can_view_inactive_product(client, admin_user, product):
    client.force_authenticate(user=admin_user)

    product.is_active = False
    product.save()

    response = client.get(PRODUCT_URL)

    assert response.status_code == 200
    assert response.data["count"] == 1

    response = client.get(f"{PRODUCT_URL}{product.pk}/")

    assert response.status_code == 200


def test_admin_can_reactivate_product(client, admin_user, product):
    client.force_authenticate(user=admin_user)

    product.is_active = False
    product.save()

    response = client.patch(
        f"{PRODUCT_URL}{product.pk}/",
        {"is_active": True},
        format="json",
    )

    assert response.status_code == 200

    product.refresh_from_db()
    assert product.is_active is True
