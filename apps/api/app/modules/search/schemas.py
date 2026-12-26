"""Global search API schemas."""

import uuid

from pydantic import BaseModel


class SearchItem(BaseModel):
    id: uuid.UUID
    title: str
    subtitle: str | None
    href: str


class SearchGroup(BaseModel):
    kind: str
    label: str
    items: list[SearchItem]


class SearchResponse(BaseModel):
    query: str
    limit: int
    groups: list[SearchGroup]
