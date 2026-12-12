"""Settings from backend/.env: payment credentials, production safety, and clear validation."""
import pytest

from app import config


def test_razorpay_requires_credentials(monkeypatch):
    monkeypatch.setenv("PAYMENT_MODE", "razorpay")
    monkeypatch.setenv("RAZORPAY_KEY_ID", "")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "")
    with pytest.raises(RuntimeError, match="RAZORPAY_KEY_ID"):
        config.load_settings()


def test_razorpay_configuration_accepts_test_credentials(monkeypatch):
    monkeypatch.setenv("PAYMENT_MODE", "razorpay")
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_example")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "test-only-secret")
    assert config.load_settings().payment_mode == "razorpay"


@pytest.mark.parametrize(
    ("name", "value", "message"),
    [
        ("RENT_DUE_DAY", "31", "between 1 and 28"),
        ("SESSION_DAYS", "0", "between 1 and 90"),
        ("SESSION_DAYS", "seven", "whole number"),
    ],
)
def test_bad_numbers_stop_with_a_message_naming_the_setting(monkeypatch, name, value, message):
    monkeypatch.setenv(name, value)
    with pytest.raises(RuntimeError, match=message) as error:
        config.load_settings()
    assert name in str(error.value)


def test_placeholder_secret_is_replaced_by_a_temporary_one(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", config.PLACEHOLDER_SECRET)
    with pytest.warns(UserWarning, match="SECRET_KEY"):
        settings = config.load_settings()
    assert settings.secret_key != config.PLACEHOLDER_SECRET and len(settings.secret_key) > 40


def test_production_requires_secure_cookie_https_and_explicit_hosts(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", "a-long-random-production-secret-value-with-entropy")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://sgl.example")
    monkeypatch.setenv("ALLOWED_HOSTS", "sgl.example")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    with pytest.raises(RuntimeError, match="COOKIE_SECURE"):
        config.load_settings()
    monkeypatch.setenv("COOKIE_SECURE", "true")
    settings = config.load_settings()
    assert settings.app_env == "production" and settings.cookie_secure
