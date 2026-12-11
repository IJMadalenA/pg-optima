"""Dashboard database models."""

from decimal import Decimal
from typing import Any

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from pg_optima.config.env import get_settings
from pg_optima.infra.llm.pricing import UnknownModelError, get_price


class SystemSettings(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    router_model = models.CharField(max_length=100, default="gpt-4o-mini")
    diagnosis_model = models.CharField(max_length=100, default="gpt-4o-mini")
    synthesis_model = models.CharField(max_length=100, default="gpt-4o-mini")
    llm_base_url = models.URLField(default="https://api.openai.com/v1")
    max_iterations = models.PositiveSmallIntegerField(
        default=3,
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )
    max_tokens_per_run = models.PositiveIntegerField(
        default=16000,
        validators=[MinValueValidator(1)],
    )
    max_cost_usd = models.DecimalField(
        max_digits=10,
        decimal_places=6,
        default=Decimal("0.15"),
        validators=[MinValueValidator(Decimal("0.000001"))],
    )
    llm_timeout_s = models.FloatField(default=30.0, validators=[MinValueValidator(0.1)])
    run_timeout_s = models.PositiveIntegerField(default=90, validators=[MinValueValidator(1)])
    sandbox_statement_timeout_ms = models.PositiveIntegerField(
        default=5000,
        validators=[MinValueValidator(1)],
    )
    sandbox_index_timeout_ms = models.PositiveIntegerField(
        default=10000,
        validators=[MinValueValidator(1)],
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "System settings"
        verbose_name_plural = "System settings"

    def save(self, *args: Any, **kwargs: Any) -> None:
        self.pk = 1  # ty: ignore[invalid-assignment]
        super().save(*args, **kwargs)

    def clean(self) -> None:
        super().clean()
        for field in ("router_model", "diagnosis_model", "synthesis_model"):
            try:
                get_price(getattr(self, field))
            except UnknownModelError as exc:
                raise ValidationError({field: str(exc)}) from None

    @classmethod
    def load(cls) -> "SystemSettings":
        base = get_settings()
        row, _ = cls.objects.get_or_create(  # ty: ignore[missing-attribute]
            pk=1,
            defaults={
                "router_model": base.llm_router_model,
                "diagnosis_model": base.llm_diagnosis_model,
                "synthesis_model": base.llm_synthesis_model,
                "llm_base_url": base.llm_base_url,
                "max_iterations": base.max_iterations,
                "max_tokens_per_run": base.max_tokens_per_run,
                "max_cost_usd": base.max_cost_usd,
                "llm_timeout_s": base.llm_timeout_s,
                "run_timeout_s": base.run_timeout_s,
                "sandbox_statement_timeout_ms": base.sandbox_statement_timeout_ms,
                "sandbox_index_timeout_ms": base.sandbox_index_timeout_ms,
            },
        )
        return row

    def __str__(self) -> str:
        return "System settings"
