"""Unit tests for blank LLM credentials and fail-closed provider composition."""

import pytest
from pydantic import SecretStr

from pg_optima.composition import ConfigError, build_provider
from pg_optima.config.env import Settings


@pytest.mark.parametrize("value", ["", "   ", "\n\t "])
def test_blank_llm_api_key_is_normalized_to_none(value: str) -> None:
    settings = Settings(_env_file=None, llm_api_key=value)

    assert settings.llm_api_key is None


def test_empty_secretstr_llm_api_key_is_normalized_to_none() -> None:
    settings = Settings(_env_file=None, llm_api_key=SecretStr(""))

    assert settings.llm_api_key is None


def test_build_provider_fails_closed_when_api_key_is_empty() -> None:
    settings = Settings(_env_file=None, llm_api_key="")

    with pytest.raises(ConfigError):
        build_provider(settings)
