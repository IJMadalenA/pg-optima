"""Unit tests for deterministic audit service rules (phase 3, T5)."""

import pytest

from pg_optima.features.audit_sql.service import clamp_max_iterations


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (0, 1),
        (1, 1),
        (5, 5),
        (6, 5),
        (99, 5),
        (-3, 1),
    ],
)
def test_clamp_max_iterations(value: int, expected: int) -> None:
    assert clamp_max_iterations(value) == expected


def test_clamp_max_iterations_returns_int() -> None:
    result = clamp_max_iterations(3)

    assert result == 3
    assert isinstance(result, int)
