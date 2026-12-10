"""Unit tests for the SystemSettings singleton model (phase 6, task 2)."""

import importlib
import importlib.util
from decimal import Decimal
from typing import Any

import pytest
from django.core.exceptions import ValidationError

from pg_optima.config.env import Settings

pytestmark = pytest.mark.django_db


def _dashboard_models() -> Any:
    assert importlib.util.find_spec("pg_optima.features.dashboard.models") is not None, (
        "dashboard models missing"
    )
    return importlib.import_module("pg_optima.features.dashboard.models")


def test_load_creates_one_row_with_settings_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    models = _dashboard_models()
    settings = Settings(
        _env_file=None,
        llm_router_model="gpt-4o",
        llm_diagnosis_model="gpt-4o-mini",
        llm_synthesis_model="gpt-4o",
        llm_base_url="http://127.0.0.1:9000/v1",
        max_tokens_per_run=321,
        max_cost_usd=Decimal("0.02"),
        llm_timeout_s=9.5,
        run_timeout_s=33,
        sandbox_statement_timeout_ms=1111,
        sandbox_index_timeout_ms=2222,
    )
    monkeypatch.setattr(models, "get_settings", lambda: settings)

    row = models.SystemSettings.load()

    assert row.pk == 1
    assert models.SystemSettings.objects.count() == 1
    assert row.router_model == "gpt-4o"
    assert row.diagnosis_model == "gpt-4o-mini"
    assert row.synthesis_model == "gpt-4o"
    assert row.llm_base_url == "http://127.0.0.1:9000/v1"
    assert row.max_iterations == settings.max_iterations
    assert row.max_tokens_per_run == 321
    assert row.max_cost_usd == Decimal("0.02")
    assert row.llm_timeout_s == 9.5
    assert row.run_timeout_s == 33
    assert row.sandbox_statement_timeout_ms == 1111
    assert row.sandbox_index_timeout_ms == 2222

    again = models.SystemSettings.load()

    assert again.pk == 1
    assert models.SystemSettings.objects.count() == 1


def test_save_forces_primary_key_to_one() -> None:
    models = _dashboard_models()
    row = models.SystemSettings(pk=99)

    row.save()

    assert row.pk == 1
    assert models.SystemSettings.objects.count() == 1


def test_full_clean_accepts_max_iterations_bounds() -> None:
    models = _dashboard_models()

    for value in (0, 6):
        with pytest.raises(ValidationError):
            models.SystemSettings(max_iterations=value).full_clean()

    for value in (1, 5):
        models.SystemSettings(max_iterations=value).full_clean()


def test_full_clean_rejects_models_outside_pricing() -> None:
    models = _dashboard_models()

    for field in ("router_model", "diagnosis_model", "synthesis_model"):
        with pytest.raises(ValidationError) as exc_info:
            models.SystemSettings(**{field: "modelo-inexistente"}).full_clean()
        error = exc_info.value
        fields = set(error.message_dict)
        messages = [str(message) for message in error.messages]
        assert field in fields or any(field in message for message in messages), (
            field,
            fields,
            messages,
        )

    row = models.SystemSettings(
        router_model="gpt-4o",
        diagnosis_model="gpt-4o-mini",
        synthesis_model="gpt-4o",
    )
    row.full_clean()


def test_model_has_no_api_key_or_secret_field() -> None:
    models = _dashboard_models()
    field_names = [field.name for field in models.SystemSettings._meta.get_fields()]

    leaked = [name for name in field_names if "api_key" in name.lower() or "secret" in name.lower()]

    assert leaked == [], field_names


def test_str_is_not_empty() -> None:
    models = _dashboard_models()
    row = models.SystemSettings.load()

    assert str(row).strip() != ""
