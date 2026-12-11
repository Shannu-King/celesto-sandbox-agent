"""Pydantic schemas and strict domain validators for the run ledger API."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

SANDBOX_NAME_PATTERN = re.compile(r"^sbx-[a-z0-9]{8,}$")
VALID_STATES = ("created", "ready", "running", "succeeded", "failed", "deleted")


class RunCreate(BaseModel):
    run_id: str = Field(..., min_length=1)
    sandbox_name: str
    problem_id: str = Field(..., min_length=1)
    state: Literal["created", "ready", "running", "succeeded", "failed", "deleted"]
    execution_target: Literal["celesto_sandbox"]

    @field_validator("run_id", "problem_id")
    @classmethod
    def _non_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("must be a non-empty string")
        return stripped

    @field_validator("sandbox_name")
    @classmethod
    def _valid_sandbox_name(cls, value: str) -> str:
        if not SANDBOX_NAME_PATTERN.match(value):
            raise ValueError("sandbox_name must match ^sbx-[a-z0-9]{8,}$")
        return value


class RunRecord(BaseModel):
    run_id: str
    sandbox_name: str
    problem_id: str
    state: str
    execution_target: str
    created_at: datetime | str | None = None
    updated_at: datetime | str | None = None


class HealthResponse(BaseModel):
    status: str = "ok"
