import pytest
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from apps.accounts.models import User

REGISTER_URL = "/api/v1/auth/register/"
LOGIN_URL = "/api/v1/auth/token/"
REFRESH_URL = "/api/v1/auth/token/refresh/"

PASSWORD = "QuickCart@2026Test"

LOGIN_EMAILS = [
    "customer@example.com",
    "CUSTOMER@EXAMPLE.COM",
    "Customer@Example.Com",
]


# ==========================================
# REGISTRATION TESTS
# ==========================================


@pytest.mark.django_db
def test_register_customer(client):
    response = client.post(
        REGISTER_URL,
        {
            "email": "test@example.com",
            "password": PASSWORD,
        },
        format="json",
    )

    assert response.status_code == 201

    user = User.objects.get(email="test@example.com")

    assert user.role == "customer"
    assert user.check_password(PASSWORD)
    assert user.password != PASSWORD
    assert "password" not in response.data


@pytest.mark.django_db
def test_register_ignores_role(client):
    response = client.post(
        REGISTER_URL,
        {
            "email": "security@example.com",
            "password": PASSWORD,
            "role": "admin",
            "is_staff": True,
            "is_superuser": True,
        },
        format="json",
    )

    assert response.status_code == 201

    user = User.objects.get(email="security@example.com")

    assert user.role == "customer"
    assert user.is_staff is False
    assert user.is_superuser is False


@pytest.mark.django_db
def test_register_duplicate_email(client, customer):
    response = client.post(
        REGISTER_URL,
        {
            "email": customer.email,
            "password": PASSWORD,
        },
        format="json",
    )

    assert response.status_code == 400
    assert "email" in response.data
    assert User.objects.count() == 1


@pytest.mark.django_db
def test_register_case_insensitive_email(client, customer):
    response = client.post(
        REGISTER_URL,
        {
            "email": customer.email.upper(),
            "password": PASSWORD,
        },
        format="json",
    )

    assert response.status_code == 400
    assert "email" in response.data
    assert User.objects.count() == 1


@pytest.mark.django_db
def test_register_normalizes_email(client):
    response = client.post(
        REGISTER_URL,
        {
            "email": "NEWUSER@EXAMPLE.COM",
            "password": PASSWORD,
        },
        format="json",
    )

    assert response.status_code == 201
    assert User.objects.filter(email="newuser@example.com").exists()


@pytest.mark.django_db
def test_register_invalid_email(client):
    response = client.post(
        REGISTER_URL,
        {
            "email": "invalid-email",
            "password": PASSWORD,
        },
        format="json",
    )

    assert response.status_code == 400
    assert "email" in response.data
    assert User.objects.count() == 0


@pytest.mark.django_db
def test_register_weak_password(client):
    response = client.post(
        REGISTER_URL,
        {
            "email": "weak@example.com",
            "password": "123",
        },
        format="json",
    )

    assert response.status_code == 400
    assert "password" in response.data
    assert User.objects.count() == 0


@pytest.mark.django_db
def test_register_missing_password(client):
    response = client.post(
        REGISTER_URL,
        {"email": "test@example.com"},
        format="json",
    )

    assert response.status_code == 400
    assert "password" in response.data


@pytest.mark.django_db
def test_register_missing_email(client):
    response = client.post(
        REGISTER_URL,
        {"password": PASSWORD},
        format="json",
    )

    assert response.status_code == 400
    assert "email" in response.data


# ==========================================
# JWT LOGIN TESTS
# ==========================================
@pytest.mark.parametrize("email", LOGIN_EMAILS)
def test_login_success(client, customer, email):
    response = client.post(
        LOGIN_URL,
        {
            "email": email,
            "password": PASSWORD,
        },
        format="json",
    )

    assert response.status_code == 200
    assert "access" in response.data
    assert "refresh" in response.data

    access = AccessToken(response.data["access"])
    refresh = RefreshToken(response.data["refresh"])

    assert str(access["user_id"]) == str(customer.id)
    assert str(refresh["user_id"]) == str(customer.id)


@pytest.mark.parametrize("email", LOGIN_EMAILS)
def test_login_wrong_password(client, customer, email):
    response = client.post(
        LOGIN_URL,
        {
            "email": email,
            "password": "wrongpassword",
        },
        format="json",
    )

    assert response.status_code == 401
    assert "access" not in response.data
    assert "refresh" not in response.data


@pytest.mark.django_db
def test_login_nonexistent_user(client):
    response = client.post(
        LOGIN_URL,
        {
            "email": "unknown@example.com",
            "password": PASSWORD,
        },
        format="json",
    )

    assert response.status_code == 401


@pytest.mark.parametrize("email", LOGIN_EMAILS)
def test_inactive_user_cannot_login(client, customer, email):
    customer.is_active = False
    customer.save(update_fields=["is_active"])

    response = client.post(
        LOGIN_URL,
        {
            "email": email,
            "password": PASSWORD,
        },
        format="json",
    )

    assert response.status_code == 401


# ==========================================
# TOKEN REFRESH TESTS
# ==========================================


def test_refresh_token_success(client, customer):
    refresh = RefreshToken.for_user(customer)

    response = client.post(
        REFRESH_URL,
        {"refresh": str(refresh)},
        format="json",
    )

    assert response.status_code == 200
    assert "access" in response.data

    access = AccessToken(response.data["access"])

    assert str(access["user_id"]) == str(customer.id)


def test_access_token_cannot_refresh(client, customer):
    access = AccessToken.for_user(customer)

    response = client.post(
        REFRESH_URL,
        {"refresh": str(access)},
        format="json",
    )

    assert response.status_code == 401


@pytest.mark.django_db
def test_invalid_refresh_token(client):
    response = client.post(
        REFRESH_URL,
        {"refresh": "invalid-token"},
        format="json",
    )

    assert response.status_code == 401


def test_expired_refresh_token(client, customer):
    refresh = RefreshToken.for_user(customer)

    refresh["exp"] = refresh["iat"] - 1

    response = client.post(
        REFRESH_URL,
        {"refresh": str(refresh)},
        format="json",
    )

    assert response.status_code == 401


# ==========================================
# TOKEN AUTHENTICATION TESTS
# ==========================================


def test_access_token_authenticates_user(customer):
    access = AccessToken.for_user(customer)

    auth = JWTAuthentication()

    validated_token = auth.get_validated_token(str(access))
    user = auth.get_user(validated_token)

    assert user.id == customer.id
    assert user.email == customer.email


def test_access_token_lifetime(customer):
    access = AccessToken.for_user(customer)

    lifetime = access["exp"] - access["iat"]

    assert lifetime == 30 * 60


# ==========================================
# THROTTLING TEST
# ==========================================


def test_login_throttling(client, customer):
    data = {
        "email": customer.email,
        "password": "wrongpassword",
    }

    for _ in range(10):
        response = client.post(
            LOGIN_URL,
            data,
            format="json",
        )

        assert response.status_code == 401

    response = client.post(
        LOGIN_URL,
        data,
        format="json",
    )

    assert response.status_code == 429


def test_refresh_throttling(client, customer):
    data = {"refresh": str(RefreshToken.for_user(customer))}

    # Allow the first 30 refresh requests.
    for _ in range(30):
        response = client.post(REFRESH_URL, data, format="json")
        assert response.status_code == 200
        assert "access" in response.data

    # Block the 31st request.
    blocked = client.post(REFRESH_URL, data, format="json")
    assert blocked.status_code == 429
    assert int(blocked["Retry-After"]) > 0

    # A different IP has its own refresh limit.
    other = client.post(REFRESH_URL, data, format="json", REMOTE_ADDR="192.0.2.10")
    assert other.status_code == 200

    # The original IP can still log in.
    credentials = {"email": customer.email, "password": PASSWORD}
    assert client.post(LOGIN_URL, credentials, format="json").status_code == 200
