from runpy import run_module

import pytest
from django.core.exceptions import ImproperlyConfigured

MODULE = "config.settings.production"


def test_production_security(monkeypatch):
    monkeypatch.setenv("DEBUG", "True")
    monkeypatch.setenv("ALLOWED_HOSTS", "api.example.com")
    monkeypatch.delenv("SECURE_HSTS_SECONDS", raising=False)

    config = run_module(MODULE)

    assert config["DEBUG"] is False
    assert config["ALLOWED_HOSTS"] == ["api.example.com"]
    assert config["SESSION_COOKIE_SECURE"] is True
    assert config["CSRF_COOKIE_SECURE"] is True
    assert config["SECURE_SSL_REDIRECT"] is True
    assert config["SECURE_HSTS_SECONDS"] == 0


@pytest.mark.parametrize("hosts", [None, "", "*", "api.example.com,*"])
def test_invalid_hosts(monkeypatch, hosts):
    if hosts is None:
        monkeypatch.delenv("ALLOWED_HOSTS", raising=False)
    else:
        monkeypatch.setenv("ALLOWED_HOSTS", hosts)

    with pytest.raises(ImproperlyConfigured, match="ALLOWED_HOSTS"):
        run_module(MODULE)


def test_hsts_duration(monkeypatch):
    monkeypatch.setenv("ALLOWED_HOSTS", "api.example.com")
    monkeypatch.setenv("SECURE_HSTS_SECONDS", "300")

    assert run_module(MODULE)["SECURE_HSTS_SECONDS"] == 300
