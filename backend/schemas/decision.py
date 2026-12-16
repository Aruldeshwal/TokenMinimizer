"""Pydantic request and response schemas for owner accept/reject decisions."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class DecisionRequest(BaseModel):
    """Request body for POST /recommendations/{id}/decision."""

    decision: Literal["accepted", "rejected"]
    owner: str = Field(default="local-user", min_length=1, max_length=64)
    note: str | None = Field(default=None, max_length=500)


class DecisionResponse(BaseModel):
    """Response payload for POST /recommendations/{id}/decision."""

    id: str
    status: Literal["accepted", "rejected"]
    owner: str
    note: str | None = None
    updated_at: str
    accepted_monthly_savings: float
