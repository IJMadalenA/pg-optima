"""Dashboard views."""

import json
from datetime import date
from typing import Any

from django.contrib import admin, messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.paginator import Paginator
from django.db import connection
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.html import format_html
from django.utils.text import Truncator

from pg_optima.composition import executor_scope
from pg_optima.config.env import get_settings
from pg_optima.core.contracts import AuditStatus, RouteDecision, SchemaSnapshot
from pg_optima.features.audit_sql.models import AuditRun

from .forms import SystemSettingsForm
from .models import SystemSettings
from .services import (
    dashboard_summary,
    error_rows,
    run_metrics,
    schema_mermaid,
    sql_diff,
    top_slow_runs,
)


def _render(request: HttpRequest, template: str, **extra: Any) -> HttpResponse:
    context = admin.site.each_context(request)
    context.update(extra)
    return render(request, template, context)


def _health() -> dict[str, str]:
    app_db = "ok"
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:
        app_db = "error"

    sandbox_db = "ok"
    try:
        with executor_scope() as executor:
            if not executor.ping():
                sandbox_db = "error"
    except Exception:
        sandbox_db = "error"

    return {"app_db": app_db, "sandbox_db": sandbox_db}


def _recent_runs_table(runs: list[AuditRun]) -> dict[str, Any]:
    return {
        "headers": ["Fecha", "Estado", "Ruta", "SQL"],
        "rows": [
            [
                run.created_at,
                run.status,
                run.route or "—",
                format_html(
                    '<a href="{}">{}</a>',
                    reverse("dashboard:run_detail", args=[run.pk]),
                    Truncator(run.original_sql).chars(80),
                ),
            ]
            for run in runs
        ],
    }


def _trend_chart(trend: list[dict[str, Any]]) -> str:
    return json.dumps(
        {
            "labels": [entry["day"].isoformat() for entry in trend],
            "datasets": [{"label": "Runs", "data": [entry["total"] for entry in trend]}],
        }
    )


@staff_member_required
def home(request: HttpRequest) -> HttpResponse:
    summary = dashboard_summary()
    return _render(
        request,
        "dashboard/home.html",
        summary=summary,
        top_slow=top_slow_runs(),
        health=_health(),
        recent_runs_table=_recent_runs_table(summary["recent_runs"]),
        trend_chart=_trend_chart(summary["trend"]),
    )


def _parse_date(value: str) -> date | None:
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


@staff_member_required
def run_list(request: HttpRequest) -> HttpResponse:
    filters = {
        "status": request.GET.get("status", ""),
        "route": request.GET.get("route", ""),
        "failure_code": request.GET.get("failure_code", ""),
        "q": request.GET.get("q", ""),
        "date_from": request.GET.get("date_from", ""),
        "date_to": request.GET.get("date_to", ""),
    }
    runs = AuditRun.objects.all()  # ty: ignore[missing-attribute]

    if filters["status"]:
        runs = runs.filter(status=filters["status"])
    if filters["route"]:
        runs = runs.filter(route=filters["route"])
    if filters["failure_code"]:
        runs = runs.filter(iterations__failure_code=filters["failure_code"]).distinct()
    if filters["q"]:
        runs = runs.filter(original_sql__icontains=filters["q"])
    date_from = _parse_date(filters["date_from"])
    if date_from is not None:
        runs = runs.filter(created_at__date__gte=date_from)
    date_to = _parse_date(filters["date_to"])
    if date_to is not None:
        runs = runs.filter(created_at__date__lte=date_to)

    page_obj = Paginator(runs.order_by("-created_at"), 25).get_page(request.GET.get("page"))
    return _render(
        request,
        "dashboard/run_list.html",
        page_obj=page_obj,
        status_choices=list(AuditStatus),
        route_choices=list(RouteDecision),
        filters=filters,
    )


@staff_member_required
def run_detail(request: HttpRequest, run_id: Any) -> HttpResponse:
    run = get_object_or_404(
        AuditRun.objects.prefetch_related("iterations"),  # ty: ignore[missing-attribute]
        pk=run_id,
    )
    diff_lines = (
        sql_diff(run.original_sql, run.best_candidate_sql) if run.best_candidate_sql else []
    )
    return _render(
        request,
        "dashboard/run_detail.html",
        run=run,
        diff_lines=diff_lines,
        metrics=run_metrics(run),
    )


@staff_member_required
def error_list(request: HttpRequest) -> HttpResponse:
    rows = error_rows()
    return _render(
        request,
        "dashboard/error_list.html",
        runs=rows["runs"],
        iterations=rows["iterations"],
    )


@staff_member_required
def settings_view(request: HttpRequest) -> HttpResponse:
    row = SystemSettings.load()
    if request.method == "POST":
        form = SystemSettingsForm(request.POST, instance=row)
        if form.is_valid():
            form.save()
            messages.success(request, "Configuración guardada.")
            return redirect("dashboard:settings")
    else:
        form = SystemSettingsForm(instance=row)
    return _render(
        request,
        "dashboard/settings.html",
        form=form,
        api_key_configured=get_settings().llm_api_key is not None,
    )


@staff_member_required
def schema_view(request: HttpRequest) -> HttpResponse:
    tables: list[str] = []
    selected: str | None = None
    snapshot: SchemaSnapshot | None = None
    mermaid_source = ""
    schema_error: str | None = None
    try:
        with executor_scope() as executor:
            tables = executor.list_tables()
            requested = request.GET.get("table") or None
            if requested is not None and requested not in tables:
                schema_error = f"Tabla no encontrada: {requested}"
            else:
                selected = requested
            snapshot = executor.introspect_tables([selected] if selected else tables)
            mermaid_source = schema_mermaid(snapshot)
    except Exception as exc:
        tables = []
        selected = None
        snapshot = None
        mermaid_source = ""
        schema_error = str(exc)

    return _render(
        request,
        "dashboard/schema.html",
        tables=tables,
        selected=selected,
        snapshot=snapshot,
        mermaid_source=mermaid_source,
        schema_error=schema_error,
    )
