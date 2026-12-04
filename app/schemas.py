import uuid
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, field_validator

from .timeutil import local_today

DisplayName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


def check_birth_year(value: int | None) -> int | None:
    """Only a plausible year is stored: 1900 .. this year (Almaty)."""
    if value is not None and not 1900 <= value <= local_today().year:
        raise ValueError(f"birth_year must be between 1900 and {local_today().year}")
    return value


class PlayerCreate(BaseModel):
    display_name: DisplayName
    birth_year: int | None = None
    consent_version: int | None = None  # the privacy notice version the player agreed to (GET /privacy-notice)

    @field_validator("birth_year")
    @classmethod
    def _year(cls, value: int | None) -> int | None:
        return check_birth_year(value)


class PlayerUpdate(BaseModel):
    """PATCH /players/{id}: send only the fields to change; "birth_year": null clears it."""
    display_name: DisplayName | None = None
    birth_year: int | None = None

    @field_validator("birth_year")
    @classmethod
    def _year(cls, value: int | None) -> int | None:
        return check_birth_year(value)


class ConsentIn(BaseModel):
    version: int = Field(..., description="privacy notice version the player just agreed to")


class PlayerOut(BaseModel):
    id: uuid.UUID
    display_name: str
    currency_balance: int
    level: int

    class Config:
        from_attributes = True
