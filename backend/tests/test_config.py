import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_settings_error_does_not_print_secrets(monkeypatch):
    monkeypatch.delenv("SECRET_KEY")
    monkeypatch.setenv("POSTGRES_PASSWORD", "do-not-print-me")

    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None)

    assert "SECRET_KEY" in str(error.value)
    assert "do-not-print-me" not in str(error.value)
