from decimal import Decimal
from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="PGOPTIMA_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    django_secret_key: SecretStr = SecretStr("dev-only-insecure-key")
    debug: bool = True
    allowed_hosts: list[str] = ["*"]

    app_db_name: str = "pgoptima"
    app_db_user: str = "pgoptima"
    app_db_password: SecretStr = SecretStr("pgoptima")
    app_db_host: str = "localhost"
    app_db_port: int = 5433

    sandbox_ro_dsn: str = "postgresql://sandbox_ro:sandbox_ro@localhost:5434/sandbox"
    sandbox_ddl_dsn: str = "postgresql://sandbox_ddl:sandbox_ddl@localhost:5434/sandbox"
    sandbox_statement_timeout_ms: int = 5000
    sandbox_index_timeout_ms: int = 10000
    max_equivalence_rows: int = 100000

    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: SecretStr | None = None
    llm_router_model: str = "gpt-4o-mini"
    llm_diagnosis_model: str = "gpt-4o-mini"
    llm_synthesis_model: str = "gpt-4o-mini"
    llm_timeout_s: float = 30.0

    max_iterations: int = Field(default=3, ge=1, le=5)
    max_tokens_per_run: int = 16000
    max_cost_usd: Decimal = Decimal("0.15")
    run_timeout_s: int = 90

    @field_validator("llm_api_key", mode="before")
    @classmethod
    def _blank_llm_api_key_to_none(cls, value: object) -> object:
        if isinstance(value, SecretStr):
            value = value.get_secret_value()
        if isinstance(value, str) and not value.strip():
            return None
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
