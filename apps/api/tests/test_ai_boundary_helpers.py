import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from app.core.tenant_context import CurrentUser, TenantContext
from app.modules.ai.providers import AIResult, AISource


@dataclass
class FakeScalarResult:
    items: list[Any]

    def all(self) -> list[Any]:
        return list(self.items)

    def __iter__(self) -> Iterator[Any]:
        return iter(self.items)


@dataclass
class FakeProvider:
    result: AIResult
    name: str = "fake"
    model: str | None = "fake-v1"
    calls: list[tuple[str, list[AISource]]] = field(default_factory=list)

    async def generate(self, *, prompt: str, sources: Any) -> AIResult:
        self.calls.append((prompt, list(sources)))
        return self.result


def make_context(
    *,
    permissions: set[str],
    organization_id: uuid.UUID | None = None,
    membership_id: uuid.UUID | None = None,
) -> TenantContext:
    user_id = uuid.uuid4()
    return TenantContext(
        organization_id=organization_id or uuid.uuid4(),
        organization_name="Synthetic Test Organization",
        user=CurrentUser(
            id=user_id,
            subject="dev-synthetic-admin",
            email="admin@synthetic.test",
            display_name="Synthetic Administrator",
        ),
        membership_id=membership_id or uuid.uuid4(),
        role_ids=frozenset(),
        role_names=("Synthetic Role",),
        permissions=frozenset(permissions),
        request_id="test-request",
    )
