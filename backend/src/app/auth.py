"""Optional bearer-token auth. A token identifies a principal and grants a maximum role."""

import hmac
from dataclasses import dataclass

from .policy import ROLE_RANK

MIN_TOKEN_LEN = 16


class AuthConfigError(ValueError):
    """Raised when API_TOKENS is malformed or required but missing."""


class AuthError(Exception):
    """Missing or invalid credentials."""


@dataclass(frozen=True)
class Principal:
    label: str  # safe to log; the token itself is never logged
    token: str
    role: str  # maximum role this token may request


def load_principals(spec: str | None) -> list[Principal]:
    """Parse 'label:token:role,label:token:role'. Errors never echo token values."""
    principals: list[Principal] = []
    for entry in (spec or "").split(","):
        if not entry.strip():
            continue
        parts = [p.strip() for p in entry.split(":", 2)]
        if len(parts) != 3:
            raise AuthConfigError("API_TOKENS entries must look like label:token:role")
        label, token, role = parts
        if not label or role not in ROLE_RANK or len(token) < MIN_TOKEN_LEN:
            raise AuthConfigError(
                f"invalid API_TOKENS entry '{label}' (need a label, a valid role, "
                f"and a token of at least {MIN_TOKEN_LEN} characters)"
            )
        if any(p.label == label or p.token == token for p in principals):
            raise AuthConfigError(f"duplicate label or token in API_TOKENS ('{label}')")
        principals.append(Principal(label, token, role))
    return principals


def authenticate(principals: list[Principal], supplied: str) -> Principal | None:
    found = None
    for p in principals:  # compare against all tokens; no early exit
        if hmac.compare_digest(p.token.encode(), supplied.encode()):
            found = p
    return found
