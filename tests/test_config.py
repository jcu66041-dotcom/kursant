"""Tests for application settings parsing."""

from app.core.config import Settings


def test_superadmin_ids_parsed_from_csv():
    settings = Settings(superadmin_ids="111, 222 ,333", _env_file=None)
    assert settings.superadmin_ids == [111, 222, 333]


def test_superadmin_ids_empty():
    settings = Settings(superadmin_ids="", _env_file=None)
    assert settings.superadmin_ids == []


def test_module_override_set():
    settings = Settings(modules_enabled_override="duties, schedule", _env_file=None)
    assert settings.module_override_set == {"duties", "schedule"}


def test_module_override_none_when_empty():
    settings = Settings(modules_enabled_override="", _env_file=None)
    assert settings.module_override_set is None


def test_timezone_property():
    settings = Settings(app_timezone="Europe/Moscow", _env_file=None)
    assert str(settings.tz) == "Europe/Moscow"
