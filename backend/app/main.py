from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from starlette.responses import Response

from app.api.routes import api, health
from app.core.config import get_settings

UPLOAD_PATH = "/api/v1/packages"


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title=f"{s.app_name} API", version=s.app_version,
                  description="Test the tests. Trust the results. Independent quality assurance for AI benchmarks, datasets and verifiers.")
    app.add_middleware(
        CORSMiddleware, allow_origins=s.cors_origin_list, allow_methods=["GET", "POST"], allow_headers=["*"]
    )

    @app.middleware("http")
    async def limit_upload_size(request: Request, call_next):
        """Reject oversized/unsized uploads before the multipart parser spools them to disk."""
        if request.method == "POST" and request.url.path == UPLOAD_PATH:
            cl = request.headers.get("content-length")
            if cl is None:
                return JSONResponse({"detail": {"code": "LENGTH_REQUIRED", "violations": [
                    {"code": "LENGTH_REQUIRED", "message": "Content-Length header is required", "path": None}]}}, status_code=411)
            if not cl.isdigit() or int(cl) > s.max_upload_bytes + 64 * 1024:
                return JSONResponse({"detail": {"code": "ARC_TOO_LARGE", "violations": [
                    {"code": "ARC_TOO_LARGE", "message": f"request exceeds the {s.max_upload_bytes} byte upload limit", "path": None}]}}, status_code=413)
        return await call_next(request)

    from app.api.intel import router as intel_router  # before `api`: /versions/compare must win over /versions/{version_id}
    app.include_router(intel_router)
    app.include_router(health)
    app.include_router(api)
    from app.api.execution import router as execution_router
    app.include_router(execution_router)
    from app.api.evaluation import router as evaluation_router
    app.include_router(evaluation_router)

    @app.get("/metrics", include_in_schema=False)
    def metrics():
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    return app


app = create_app()
