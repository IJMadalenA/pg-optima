"""Health endpoint backed by the app database and the sandbox pool."""

from typing import Literal

from django.db import connection
from django.http import HttpRequest
from ninja import Router, Status
from pydantic import BaseModel

from pg_optima.composition import executor_scope

router = Router(tags=["health"])


class HealthOut(BaseModel):
    status: Literal["ok", "degraded"]
    app_db: Literal["ok", "error"]
    sandbox_db: Literal["ok", "error"]


@router.get("", response={200: HealthOut, 503: HealthOut})
def health(request: HttpRequest) -> Status[HealthOut]:
    app_db: Literal["ok", "error"] = "ok"
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:
        app_db = "error"

    sandbox_db: Literal["ok", "error"] = "ok"
    try:
        with executor_scope() as executor:
            if not executor.ping():
                sandbox_db = "error"
    except Exception:
        sandbox_db = "error"

    ok = app_db == "ok" and sandbox_db == "ok"
    payload = HealthOut(
        status="ok" if ok else "degraded",
        app_db=app_db,
        sandbox_db=sandbox_db,
    )
    return Status(200 if ok else 503, payload)
