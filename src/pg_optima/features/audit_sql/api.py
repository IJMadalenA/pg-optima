"""HTTP endpoints for creating, retrieving and listing SQL audits."""

import logging
from typing import Any
from uuid import UUID

from django.http import HttpRequest
from ninja import Query, Router, Status

from pg_optima.composition import ConfigError, build_repository, orchestrator_scope
from pg_optima.core.contracts import AuditStatus, RouteDecision
from pg_optima.features.audit_sql.schemas import (
    AuditListItemOut,
    AuditListOut,
    AuditRequest,
    AuditRunDetailOut,
    AuditRunOut,
    ErrorOut,
)

router = Router(tags=["audits"])
logger = logging.getLogger("pg_optima.api")


def _detail_payload(run: dict[str, Any]) -> dict[str, Any]:
    payload = dict(run)
    payload["run_id"] = payload.pop("id")
    raw_route = payload.get("route")
    payload["route"] = RouteDecision(raw_route) if raw_route else None
    payload["iterations"] = sorted(
        payload.get("iterations", []), key=lambda item: item["iteration_number"]
    )
    return payload


def _list_item(run: dict[str, Any]) -> AuditListItemOut:
    raw_route = run["route"]
    return AuditListItemOut(
        run_id=run["id"],
        status=run["status"],
        route=RouteDecision(raw_route) if raw_route else None,
        original_sql=run["original_sql"],
        created_at=run["created_at"],
        estimated_cost_usd=run["estimated_cost_usd"],
    )


@router.post("", response={200: AuditRunOut, 503: ErrorOut})
def create_audit(request: HttpRequest, payload: AuditRequest) -> Status[Any]:
    try:
        with orchestrator_scope() as orchestrator:
            result = orchestrator.run(
                payload.sql,
                max_iterations=payload.max_iterations,
                allow_index_advisory=payload.allow_index_advisory,
                max_cost_usd=payload.max_cost_usd,
            )
    except ConfigError as exc:
        return Status(503, ErrorOut(detail=str(exc)))
    except Exception as exc:
        logger.warning("audit execution failed: %s", type(exc).__name__)
        return Status(503, ErrorOut(detail="audit execution failed"))
    return Status(200, AuditRunOut.model_validate(result))


@router.get(
    "/{run_id}",
    response={200: AuditRunDetailOut, 404: ErrorOut, 503: ErrorOut},
)
def get_audit(request: HttpRequest, run_id: UUID) -> Status[Any]:
    try:
        run = build_repository().get_run(run_id)
    except Exception as exc:
        logger.warning("audit retrieval failed: %s", type(exc).__name__)
        return Status(503, ErrorOut(detail="audit retrieval failed"))
    if run is None:
        return Status(404, ErrorOut(detail="audit run not found"))
    try:
        return Status(200, AuditRunDetailOut.model_validate(_detail_payload(dict(run))))
    except Exception as exc:
        logger.warning("audit retrieval failed: %s", type(exc).__name__)
        return Status(503, ErrorOut(detail="audit retrieval failed"))


@router.get("", response={200: AuditListOut, 503: ErrorOut})
def list_audits(
    request: HttpRequest,
    limit: int = Query(20, ge=1, le=100),  # ty: ignore[not-callable]
    offset: int = Query(0, ge=0),  # ty: ignore[not-callable]
    status: AuditStatus | None = None,
    route: RouteDecision | None = None,
) -> Status[Any]:
    try:
        runs, total = build_repository().list_runs(
            limit=limit,
            offset=offset,
            status=status.value if status is not None else None,
            route=route.value if route is not None else None,
        )
    except Exception as exc:
        logger.warning("audit listing failed: %s", type(exc).__name__)
        return Status(503, ErrorOut(detail="audit listing failed"))
    return Status(
        200,
        AuditListOut(
            items=[_list_item(dict(run)) for run in runs],
            total=total,
            limit=limit,
            offset=offset,
        ),
    )
