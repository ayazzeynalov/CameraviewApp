import pytest
from pydantic import ValidationError

from sqlalchemy.engine import make_url

from app.core.config import Settings, get_settings
from app.db.session import engine
from app.services.startup_service import warn_about_example_values


def test_settings_error_does_not_print_secrets(monkeypatch):
    monkeypatch.delenv("SECRET_KEY")
    monkeypatch.setenv("POSTGRES_PASSWORD", "do-not-print-me")

    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None)

    assert "SECRET_KEY" in str(error.value)
    assert "do-not-print-me" not in str(error.value)


@pytest.mark.parametrize("password", ["simple", "a@b:c/d?e#f%20 g", "p\u00e4ss"])
def test_database_password_may_contain_special_characters(monkeypatch, password):
    monkeypatch.setenv("POSTGRES_PASSWORD", password)
    monkeypatch.setenv("POSTGRES_SERVER", "db")

    url = make_url(Settings(_env_file=None).database_url)

    assert (url.host, url.password) == ("db", password)


def test_database_errors_do_not_list_the_values():
    assert engine.hide_parameters


def test_example_values_are_reported(monkeypatch, caplog):
    warn_about_example_values()
    assert caplog.text == ""

    monkeypatch.setattr(get_settings(), "secret_key", "replace-with-a-long-random-secret")
    monkeypatch.setattr(get_settings(), "default_password", "change-me-now")
    warn_about_example_values()

    assert "SECRET_KEY" in caplog.text and "DEFAULT_PASSWORD" in caplog.text
    assert "replace-with" not in caplog.text
