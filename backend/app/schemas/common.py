"""Shared schema helpers."""

from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


class ReasonIn(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)


class UserRef(ORMModel):
    id: int
    username: str
    full_name: str


class Message(BaseModel):
    detail: str
