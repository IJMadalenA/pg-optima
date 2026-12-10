from pg_optima.config.env import Settings


def test_budget_defaults_match_spec() -> None:
    assert Settings.model_fields["max_tokens_per_run"].default == 16000
    assert str(Settings.model_fields["max_cost_usd"].default) == "0.15"
