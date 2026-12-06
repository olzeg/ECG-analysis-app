"""Lista dostępnych modułów analitycznych."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from ecg_backend.api.deps import ContainerDep

router = APIRouter(prefix="/modules", tags=["modules"])


class MethodOut(BaseModel):
    name: str
    default_params: dict[str, Any]


class ModuleOut(BaseModel):
    name: str
    description: str
    depends_on: list[str]
    default_method: str | None
    methods: list[MethodOut]
    timeout_s: float


@router.get("", response_model=list[ModuleOut], summary="Moduły, ich metody i parametry domyślne")
def list_modules(container: ContainerDep) -> list[ModuleOut]:
    return [
        ModuleOut(
            name=m.name,
            description=m.description,
            depends_on=m.depends_on,
            default_method=m.default_method,
            methods=[MethodOut(name=k, default_params=v) for k, v in m.methods.items()],
            timeout_s=m.timeout_s,
        )
        for m in container.registry.all()
    ]
