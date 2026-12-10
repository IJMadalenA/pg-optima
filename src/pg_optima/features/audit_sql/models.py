from decimal import Decimal
from typing import ClassVar
from uuid import uuid4

from django.db import models


class AuditRun(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    original_sql = models.TextField()
    route = models.CharField(max_length=32, blank=True)
    status = models.CharField(max_length=32)
    baseline_metrics = models.JSONField(null=True)
    best_candidate_sql = models.TextField(blank=True)
    best_proposed_indexes = models.JSONField(default=list)
    best_metrics = models.JSONField(null=True)
    buffer_reduction_pct = models.FloatField(null=True)
    time_reduction_pct = models.FloatField(null=True)
    total_prompt_tokens = models.IntegerField(default=0)
    total_completion_tokens = models.IntegerField(default=0)
    estimated_cost_usd = models.DecimalField(max_digits=10, decimal_places=6, default=Decimal("0"))
    total_latency_ms = models.IntegerField(default=0)
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class AuditIteration(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    run = models.ForeignKey(AuditRun, on_delete=models.CASCADE, related_name="iterations")
    iteration_number = models.PositiveSmallIntegerField()
    candidate_sql = models.TextField()
    proposed_indexes = models.JSONField(default=list)
    explanation = models.TextField()
    equivalence_passed = models.BooleanField(default=False)
    performance_passed = models.BooleanField(default=False)
    failure_code = models.CharField(blank=True)
    feedback_detail = models.TextField(blank=True)
    candidate_metrics = models.JSONField(null=True)
    prompt_tokens = models.IntegerField(default=0)
    completion_tokens = models.IntegerField(default=0)
    latency_ms = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering: ClassVar[list[str]] = ["iteration_number"]
