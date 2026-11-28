"""Request/response models."""

from enum import StrEnum

from pydantic import BaseModel, Field, field_validator


class Role(StrEnum):
    guest = "guest"
    staff = "staff"
    admin = "admin"


class AskRequest(BaseModel):
    user_id: str = Field(max_length=64)
    role: Role
    # Blank questions are a 400 (policy), not a 422, so no min_length here.
    question: str = Field(max_length=500)

    @field_validator("user_id")
    @classmethod
    def _user_id_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value


class Excerpt(BaseModel):
    doc_id: str
    title: str
    excerpt: str


class AskResponse(BaseModel):
    answer: str
    excerpts: list[Excerpt]
    cited_doc_ids: list[str]


class ErrorResponse(BaseModel):
    detail: str


class MeResponse(BaseModel):
    auth_required: bool
    principal: str | None
    max_role: Role


class FieldError(BaseModel):
    field: str
    type: str


class ValidationErrorResponse(BaseModel):
    detail: str
    errors: list[FieldError]
