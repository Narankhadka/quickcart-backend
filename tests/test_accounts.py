from datetime import timedelta

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from apps.accounts.models import User

REGISTER_URL = "/api/v1/auth/register/"
LOGIN_URL = "/api/v1/auth/login/"
LOGOUT_URL = "/api/v1/auth/logout/"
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


@pytest.mark.django_db
def test_register_rejects_password_similar_to_email(client):
    data = {
        "email": "shopperdemo42@example.com",
        "password": "ShopperDemo42@",
    }

    response = client.post(REGISTER_URL, data, format="json")

    assert response.status_code == 400
    assert "password" in response.data
    assert not User.objects.filter(email=data["email"]).exists()
    assert "too similar" in str(response.data["password"]).lower()


@pytest.mark.django_db
@pytest.mark.parametrize(
    "password, expected_error",
    [
        ("quickcart@2026", "uppercase"),
        ("QUICKCART@2026", "lowercase"),
        ("QuickCart@Demo", "digit"),
        ("QuickCart2026", "special character"),
    ],
)
def test_register_password_complexity(client, password, expected_error):
    data = {
        "email": "shopper@example.com",
        "password": password,
    }

    response = client.post(REGISTER_URL, data, format="json")

    assert response.status_code == 400
    assert "password" in response.data
    assert expected_error in str(response.data["password"]).lower()
    assert not User.objects.filter(email=data["email"]).exists()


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

    assert lifetime == 5 * 60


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

        # Use the newly rotated refresh token for the next request.
        data["refresh"] = response.data["refresh"]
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


def test_refresh_token_lifetime(customer):
    refresh = RefreshToken.for_user(customer)

    lifetime = refresh["exp"] - refresh["iat"]

    assert lifetime == 24 * 60 * 60


# ==========================================
# JWT LOGOUT TESTS
# ==========================================


def logout(client, access, refresh):
    return client.post(
        LOGOUT_URL,
        {"refresh": refresh},
        format="json",
        HTTP_AUTHORIZATION=f"Bearer {access}",
    )


def test_logout_two_devices(client, customer):
    data = {
        "email": customer.email,
        "password": PASSWORD,
    }

    # Simulate two separate device logins.
    phone = client.post(LOGIN_URL, data, format="json").json()
    laptop = client.post(LOGIN_URL, data, format="json").json()

    assert phone["refresh"] != laptop["refresh"]

    # Logout from the phone.
    response = logout(
        client,
        phone["access"],
        phone["refresh"],
    )

    assert response.status_code == 204
    assert response.content == b""

    # Repeated logout must not create duplicate records.
    assert (
        logout(
            client,
            phone["access"],
            phone["refresh"],
        ).status_code
        == 400
    )

    assert BlacklistedToken.objects.count() == 1

    # The laptop refresh token must remain valid.
    for device, expected in [(phone, 401), (laptop, 200)]:
        body = {"refresh": device["refresh"]}

        assert (
            client.post(
                REFRESH_URL,
                body,
                format="json",
            ).status_code
            == expected
        )

    # V1 keeps existing access tokens valid until expiry.
    header = "Bearer " + phone["access"]

    assert (
        client.get(
            "/api/v1/cart/",
            HTTP_AUTHORIZATION=header,
        ).status_code
        == 200
    )


def test_logout_wrong_owner(client, customer):
    other = User.objects.create_user("other@example.com")

    refresh = str(RefreshToken.for_user(other))
    access = AccessToken.for_user(customer)

    # A customer cannot revoke another customer's token.
    assert logout(client, access, refresh).status_code == 400

    assert not BlacklistedToken.objects.exists()

    # The original owner's token must still work.
    assert (
        client.post(
            REFRESH_URL,
            {"refresh": refresh},
            format="json",
        ).status_code
        == 200
    )


@pytest.mark.parametrize(
    "case",
    ["missing", "invalid", "expired", "inactive"],
)
def test_logout_authentication(client, customer, case):
    refresh = RefreshToken.for_user(customer)
    access = refresh.access_token

    if case == "expired":
        access["exp"] = 0

    if case == "inactive":
        customer.is_active = False
        customer.save(update_fields=["is_active"])

    if case == "missing":
        response = client.post(
            LOGOUT_URL,
            {"refresh": str(refresh)},
            format="json",
        )
    else:
        response = logout(
            client,
            "bad" if case == "invalid" else access,
            str(refresh),
        )

    assert response.status_code == 401
    assert not BlacklistedToken.objects.exists()


@pytest.mark.parametrize(
    "case",
    ["missing", "blank", "null", "invalid", "access", "expired"],
)
def test_logout_bad_refresh(client, customer, case):
    refresh = RefreshToken.for_user(customer)
    access = refresh.access_token

    # Simulate an expired refresh token.
    refresh["exp"] = 0

    bodies = {
        "missing": {},
        "blank": {"refresh": " "},
        "null": {"refresh": None},
        "invalid": {"refresh": "bad"},
        "access": {"refresh": str(access)},
        "expired": {"refresh": str(refresh)},
    }

    response = client.post(
        LOGOUT_URL,
        bodies[case],
        format="json",
        HTTP_AUTHORIZATION=f"Bearer {access}",
    )

    assert response.status_code == 400
    assert not BlacklistedToken.objects.exists()


def test_refresh_rotation(client, customer):
    old = str(RefreshToken.for_user(customer))

    response = client.post(
        REFRESH_URL,
        {"refresh": old},
        format="json",
    )

    assert response.status_code == 200

    new = response.data["refresh"]

    assert new != old

    # Old refresh token must be rejected.
    assert (
        client.post(
            REFRESH_URL,
            {"refresh": old},
            format="json",
        ).status_code
        == 401
    )

    # Newly issued refresh token must work.
    assert (
        client.post(
            REFRESH_URL,
            {"refresh": new},
            format="json",
        ).status_code
        == 200
    )


@pytest.mark.django_db
@pytest.mark.parametrize("blacklisted", [True, False])
def test_expired_token_cleanup(customer, blacklisted):
    expired_token = RefreshToken.for_user(customer)
    valid_token = RefreshToken.for_user(customer)

    if blacklisted:
        expired_token.blacklist()
        valid_token.blacklist()

    expired = OutstandingToken.objects.get(jti=expired_token["jti"])
    valid = OutstandingToken.objects.get(jti=valid_token["jti"])

    # Simulate an expired database record without waiting 24 hours.
    expired.expires_at = timezone.now() - timedelta(days=1)
    expired.save(update_fields=["expires_at"])

    call_command("flushexpiredtokens")

    # Expired records must be removed.
    assert not OutstandingToken.objects.filter(pk=expired.pk).exists()
    assert not BlacklistedToken.objects.filter(token_id=expired.pk).exists()

    # Unexpired records must remain unchanged.
    assert OutstandingToken.objects.filter(pk=valid.pk).exists()
    assert BlacklistedToken.objects.filter(token_id=valid.pk).exists() == blacklisted


@pytest.mark.django_db
def test_admin_email_normalization(admin_client, client):
    response = admin_client.post(
        reverse("admin:accounts_user_add"),
        {
            "email": "First.Shop@Example.com",
            "password1": PASSWORD,
            "password2": PASSWORD,
            "role": "customer",
            "_save": "Save",
        },
    )

    assert response.status_code == 302

    # Verify email normalization during account creation.
    user = User.objects.get(email="first.shop@example.com")

    response = admin_client.post(
        reverse("admin:accounts_user_change", args=[user.pk]),
        {
            "email": "Customer@Example.COM",
            "role": user.role,
            "is_active": "on",
            "_save": "Save",
        },
    )

    assert response.status_code == 302

    user.refresh_from_db()
    assert user.email == "customer@example.com"

    # Verify login with different email casing.
    for email in LOGIN_EMAILS:
        response = client.post(
            LOGIN_URL,
            {"email": email, "password": PASSWORD},
            format="json",
        )

        assert response.status_code == 200


@pytest.mark.django_db
def test_admin_rejects_legacy_email_duplicate(admin_client, customer):
    # Simulate an existing mixed-case email.
    User.objects.filter(pk=customer.pk).update(email="Customer@Example.com")

    other = User.objects.create_user("buyer@example.com")

    response = admin_client.post(
        reverse("admin:accounts_user_change", args=[other.pk]),
        {
            "email": "CUSTOMER@EXAMPLE.COM",
            "role": other.role,
            "is_active": "on",
            "_save": "Save",
        },
    )

    assert response.status_code == 200
    assert "email" in response.context["adminform"].form.errors

    other.refresh_from_db()
    assert other.email == "buyer@example.com"


@pytest.mark.django_db
def test_legacy_email_login_rejects_ambiguous_matches(client, customer):
    User.objects.filter(pk=customer.pk).update(email="Customer@Example.com")

    data = {
        "email": customer.email,
        "password": PASSWORD,
    }

    assert client.post(LOGIN_URL, data, format="json").status_code == 200

    # Prevent login when multiple accounts match the same email.
    User.objects.create_user(
        email=customer.email,
        password=PASSWORD,
    )

    assert client.post(LOGIN_URL, data, format="json").status_code == 401
