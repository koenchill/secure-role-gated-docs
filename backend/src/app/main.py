"""App factory. Run: uvicorn app.main:create_app --factory --host 127.0.0.1"""

import logging
import os
import uuid
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .audit import AuditError, AuditLog
from .auth import AuthConfigError, AuthError, Principal, authenticate, load_principals
from .policy import ROLE_RANK, is_blocked, query_terms
from .schemas import (
    AskRequest,
    AskResponse,
    ErrorResponse,
    Excerpt,
    MeResponse,
    Role,
    ValidationErrorResponse,
)
from .store import DocStore

BACKEND_ROOT = Path(__file__).resolve().parents[2]
NO_MATCH = "No matching documents found."
BAD_REQUEST = "Request cannot be processed."
UNAVAILABLE = "Service temporarily unavailable."
INTERNAL = "Internal server error."
TOO_LARGE = "Request too large."
UNAUTHORIZED = "Authentication required."
FORBIDDEN = "Forbidden."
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
    api_tokens: str | None = None,
    require_auth: bool | None = None,
) -> FastAPI:
    """Build the app.

    Env fallbacks: DOCS_PATH, AUDIT_PATH, DISABLE_DOCS=1, CORS_ORIGINS,
    API_TOKENS ('label:token:role,...'), REQUIRE_AUTH=1 (refuse to start without tokens).
    """
    principals = load_principals(
        api_tokens if api_tokens is not None else os.environ.get("API_TOKENS")
    )
    if require_auth is None:
        require_auth = _flag("REQUIRE_AUTH")
    if require_auth and not principals:
        raise AuthConfigError("REQUIRE_AUTH is set but no API_TOKENS are configured")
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
            allow_headers=["content-type", "authorization"],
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

    bearer = HTTPBearer(auto_error=False)

    def current_principal(
        creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    ) -> Principal | None:
        """Runs before body validation. No-op unless API_TOKENS is configured."""
        if not principals:
            return None
        found = authenticate(principals, creds.credentials) if creds else None
        if found is None:
            raise AuthError
        return found

    @app.exception_handler(AuthError)
    async def _auth_handler(request: Request, exc: AuthError):
        try:
            audit.write(
                request_id=request.state.request_id,
                role=None,
                outcome="unauthorized",
                result_count=0,
            )
        except AuditError:
            return JSONResponse(status_code=503, content={"detail": UNAVAILABLE})
        return JSONResponse(
            status_code=401,
            content={"detail": UNAUTHORIZED},
            headers={"WWW-Authenticate": "Bearer"},
        )

    @app.get(
        "/me",
        response_model=MeResponse,
        responses={401: {"model": ErrorResponse, "headers": REQUEST_ID_HEADER}},
    )
    def me(principal: Principal | None = Depends(current_principal)):
        """Who am I? Used by the UI to sign in. Without API_TOKENS the server is in demo mode."""
        if principal is None:
            return MeResponse(auth_required=False, principal=None, max_role=Role.admin)
        return MeResponse(auth_required=True, principal=principal.label, max_role=principal.role)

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
            401: {"model": ErrorResponse, "headers": REQUEST_ID_HEADER},
            403: {"model": ErrorResponse, "headers": REQUEST_ID_HEADER},
            413: {"model": ErrorResponse, "headers": REQUEST_ID_HEADER},
            422: {"model": ValidationErrorResponse, "description": "Validation Error"},
            503: {"model": ErrorResponse, "headers": REQUEST_ID_HEADER},
        },
    )
    def ask(
        body: AskRequest,
        request: Request,
        principal: Principal | None = Depends(current_principal),
    ):
        """Bearer token is required only when the server has API_TOKENS configured.

        A token grants a *maximum* role; requesting a higher role returns 403.
        """
        request_id = request.state.request_id
        role = body.role.value
        hits = []

        if principal and ROLE_RANK[role] > ROLE_RANK[principal.role]:
            outcome, status = "forbidden", 403
        elif not body.question.strip():
            outcome, status = "blank", 400
        elif is_blocked(body.question):
            outcome, status = "blocked", 400
        else:
            hits = store.search(query_terms(body.question), role)
            outcome, status = ("ok" if hits else "no_match"), 200

        try:
            audit.write(
                request_id=request_id,
                role=role,
                outcome=outcome,
                result_count=len(hits),
                principal=principal.label if principal else None,
            )
        except AuditError:
            log.error("audit write failed for request %s", request_id)
            return JSONResponse(status_code=503, content={"detail": UNAVAILABLE})

        if status != 200:
            detail = FORBIDDEN if status == 403 else BAD_REQUEST
            return JSONResponse(status_code=status, content={"detail": detail})

        payload = AskResponse(
            answer=f"Found {len(hits)} matching document(s)." if hits else NO_MATCH,
            excerpts=[Excerpt(doc_id=h.doc.id, title=h.doc.title, excerpt=h.excerpt) for h in hits],
            cited_doc_ids=[h.doc.id for h in hits],
        )
        return JSONResponse(content=payload.model_dump())

    return app
