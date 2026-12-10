from pg_optima.config.env import Settings


def test_budget_defaults_match_spec() -> None:
    assert Settings.model_fields["max_tokens_per_run"].default == 16000
    assert str(Settings.model_fields["max_cost_usd"].default) == "0.15"


def test_sandbox_equivalence_row_limit_default() -> None:
    settings = Settings(_env_file=None)
    assert settings.max_equivalence_rows == 100000
