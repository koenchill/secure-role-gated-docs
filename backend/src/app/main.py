"""App factory. Run: uvicorn app.main:create_app --factory --host 127.0.0.1"""

import logging
import os
import uuid
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .audit import AuditError, AuditLog
from .policy import is_blocked, query_terms
from .schemas import AskRequest, AskResponse, ErrorResponse, Excerpt, ValidationErrorResponse
from .store import DocStore

BACKEND_ROOT = Path(__file__).resolve().parents[2]
NO_MATCH = "No matching documents found."
BAD_REQUEST = "Request cannot be processed."
UNAVAILABLE = "Service temporarily unavailable."
INTERNAL = "Internal server error."
TOO_LARGE = "Request too large."
MAX_BODY_BYTES = 8192  # declared Content-Length cap; also enforce at the reverse proxy
REQUEST_ID_HEADER = {
    "X-Request-ID": {
        "description": "Matches request_id in the audit log.",
        "schema": {"type": "string"},
    }
}

log = logging.getLogger("app")


def _flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes"}


def create_app(
    docs_path: Path | str | None = None,
    audit_path: Path | str | None = None,
    enable_docs: bool | None = None,
    cors_origins: list[str] | None = None,
) -> FastAPI:
    """Build the app. Env fallbacks: DOCS_PATH, AUDIT_PATH, DISABLE_DOCS=1, CORS_ORIGINS."""
    if cors_origins is None:
        cors_origins = [o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",")]
    cors_origins = [o for o in cors_origins if o and o != "*"]  # explicit origins only
    docs_path = Path(
        docs_path or os.environ.get("DOCS_PATH") or BACKEND_ROOT / "data" / "docs.json"
    )
    audit_path = Path(
        audit_path or os.environ.get("AUDIT_PATH") or BACKEND_ROOT / "logs" / "audit.jsonl"
    )
    if enable_docs is None:
        enable_docs = not _flag("DISABLE_DOCS")
    store = DocStore.from_file(docs_path)  # fail fast on bad data
    audit = AuditLog(audit_path)

    app = FastAPI(
        title="Document Access & Redaction API",
        version="0.1.0",
        docs_url="/docs" if enable_docs else None,
        redoc_url="/redoc" if enable_docs else None,
        openapi_url="/openapi.json" if enable_docs else None,
    )

    @app.middleware("http")
    async def _request_id(request: Request, call_next):
        request.state.request_id = uuid.uuid4().hex
        length = request.headers.get("content-length", "")
        if length.isdigit() and int(length) > MAX_BODY_BYTES:
            response = JSONResponse(status_code=413, content={"detail": TOO_LARGE})
        else:
            response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["Cache-Control"] = "no-store"  # role-gated content must not be cached
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    if cors_origins:  # added last so it is outermost and answers preflights
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_methods=["GET", "POST"],
            allow_headers=["content-type"],
            expose_headers=["X-Request-ID"],
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_handler(request: Request, exc: RequestValidationError):
        # Field names and error types only; never echo submitted values.
        errors = [
            {"field": ".".join(str(p) for p in e["loc"][1:]) or "body", "type": e["type"]}
            for e in exc.errors()
        ]
        return JSONResponse(
            status_code=422, content={"detail": "Invalid request.", "errors": errors}
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        request_id = getattr(request.state, "request_id", uuid.uuid4().hex)
        log.error("unhandled %s for request %s", type(exc).__name__, request_id)
        return JSONResponse(
            status_code=500, content={"detail": INTERNAL}, headers={"X-Request-ID": request_id}
        )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready", responses={503: {"model": ErrorResponse}})
    def ready():
        """Readiness: the audit log location is writable (without creating it)."""
        if audit.writable():
            return {"status": "ready"}
        return JSONResponse(status_code=503, content={"detail": UNAVAILABLE})

    @app.post(
        "/ask",
        response_model=AskResponse,
        responses={
            200: {"headers": REQUEST_ID_HEADER},
            400: {"model": ErrorResponse, "headers": REQUEST_ID_HEADER},
            413: {"model": ErrorResponse, "headers": REQUEST_ID_HEADER},
            422: {"model": ValidationErrorResponse, "description": "Validation Error"},
            503: {"model": ErrorResponse, "headers": REQUEST_ID_HEADER},
        },
    )
    def ask(body: AskRequest, request: Request):
        request_id = request.state.request_id
        role = body.role.value
        hits = []

        if not body.question.strip():
            outcome, status = "blank", 400
        elif is_blocked(body.question):
            outcome, status = "blocked", 400
        else:
            hits = store.search(query_terms(body.question), role)
            outcome, status = ("ok" if hits else "no_match"), 200

        try:
            audit.write(request_id=request_id, role=role, outcome=outcome, result_count=len(hits))
        except AuditError:
            log.error("audit write failed for request %s", request_id)
            return JSONResponse(status_code=503, content={"detail": UNAVAILABLE})

        if status == 400:
            return JSONResponse(status_code=400, content={"detail": BAD_REQUEST})

        payload = AskResponse(
            answer=f"Found {len(hits)} matching document(s)." if hits else NO_MATCH,
            excerpts=[Excerpt(doc_id=h.doc.id, title=h.doc.title, excerpt=h.excerpt) for h in hits],
            cited_doc_ids=[h.doc.id for h in hits],
        )
        return JSONResponse(content=payload.model_dump())

    return app
