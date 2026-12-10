from ninja import NinjaAPI

from pg_optima.features.audit_sql.api import router as audit_router
from pg_optima.features.health.api import router as health_router

api = NinjaAPI(title="pg-optima", version="0.1.0")
api.add_router("/health", health_router)
api.add_router("/audits", audit_router)
