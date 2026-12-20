"""Shared diagnostic result model."""

from typing import Literal

from pydantic import BaseModel


class CheckResult(BaseModel):
    """Structured outcome for a single diagnostic check."""

    name: str
    status: Literal["pass", "warn", "fail"]
    detail: str
