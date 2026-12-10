from types import SimpleNamespace

import pytest
from django.contrib.auth.models import AnonymousUser

from apps.accounts.models import User
from apps.accounts.permissions import IsCustomer


def test_anonymous_denied():
    request = SimpleNamespace(user=AnonymousUser())

    assert IsCustomer().has_permission(request, None) is False


@pytest.mark.parametrize(
    "role, expected",
    [
        ("customer", True),
        ("admin", False),
        ("packer", False),
        ("rider", False),
    ],
)
def test_customer_permission(role, expected):
    user = User(role=role)
    request = SimpleNamespace(user=user)

    assert IsCustomer().has_permission(request, None) is expected
