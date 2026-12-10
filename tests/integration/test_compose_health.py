"""Startup contract for the docker compose stack.

Only renders the compose file; it must never start or stop containers.
"""

import json
import re
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[2]

_DURATION_PART = re.compile(r"(?P<value>\d+(?:\.\d+)?)(?P<unit>h|m|s|ms)")
_DURATION_FACTORS = {"h": 3600, "m": 60, "s": 1, "ms": 0.001}


def _compose_config() -> dict:
    completed = subprocess.run(
        ["docker", "compose", "config", "--format", "json"],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(completed.stdout)


def _duration_seconds(value: str | None) -> float | None:
    if value is None:
        return None
    if value.isdigit():
        return float(value)
    total = 0.0
    matches = list(_DURATION_PART.finditer(value))
    assert matches, f"unrecognized duration: {value!r}"
    for match in matches:
        total += float(match.group("value")) * _DURATION_FACTORS[match.group("unit")]
    return total


def _healthcheck_test_text(healthcheck: dict) -> str:
    test = healthcheck["test"]
    if isinstance(test, str):
        return test
    return " ".join(str(part) for part in test)


def test_sandbox_db_healthcheck_waits_for_seed() -> None:
    healthcheck = _compose_config()["services"]["sandbox_db"]["healthcheck"]

    assert _duration_seconds(healthcheck.get("start_period")) == 120
    assert healthcheck["retries"] == 30
    assert "seed_complete" in _healthcheck_test_text(healthcheck)


def test_app_healthcheck_checks_http_health_endpoint() -> None:
    healthcheck = _compose_config()["services"]["app"].get("healthcheck")

    assert healthcheck is not None
    text = _healthcheck_test_text(healthcheck)
    assert "python" in text
    assert "-c" in text
    assert "import urllib.request" in text
    assert "http://127.0.0.1:8000/api/v1/health" in text
    assert _duration_seconds(healthcheck.get("start_period")) == 30
    assert _duration_seconds(healthcheck.get("interval")) == 5
    assert _duration_seconds(healthcheck.get("timeout")) == 3
    assert healthcheck["retries"] == 12
