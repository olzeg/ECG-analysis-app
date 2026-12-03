"""Rejestr modułów analitycznych wczytywany z ``modules.yaml``."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from ecg_backend.core.errors import ValidationFailed

DEFAULT_REGISTRY_PATH = Path(__file__).with_name("modules.yaml")


class ModuleSpec(BaseModel):
    name: str
    description: str = ""
    task: str
    queue: str
    timeout_s: float = 60
    depends_on: list[str] = Field(default_factory=list)
    signal_source: str = "raw"
    default_method: str | None = None
    methods: dict[str, dict[str, Any]] = Field(default_factory=dict)

    def resolve_method(self, method: str | None, params: dict[str, Any] | None) -> tuple[str | None, dict[str, Any]]:
        method = method or self.default_method
        if self.methods:
            if method not in self.methods:
                raise ValidationFailed(
                    "UNKNOWN_METHOD",
                    f"Moduł {self.name} nie ma metody {method!r}",
                    details={"module": self.name, "available": sorted(self.methods)},
                )
            merged = {**self.methods[method], **(params or {})}
        else:
            merged = dict(params or {})
        return method, merged


class ModuleRegistry:
    def __init__(self, specs: dict[str, ModuleSpec]) -> None:
        self._specs = specs
        for spec in specs.values():
            for dep in spec.depends_on:
                if dep not in specs:
                    raise ValueError(f"{spec.name} zależy od nieznanego modułu {dep}")
        self.topological_order()  # wykrywa cykle

    @classmethod
    def from_yaml(cls, path: Path = DEFAULT_REGISTRY_PATH) -> ModuleRegistry:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        specs = {
            name: ModuleSpec(name=name, **cfg) for name, cfg in (data.get("modules") or {}).items()
        }
        return cls(specs)

    def __contains__(self, name: str) -> bool:
        return name in self._specs

    def get(self, name: str) -> ModuleSpec:
        try:
            return self._specs[name]
        except KeyError:
            raise ValidationFailed(
                "UNKNOWN_MODULE",
                f"Nieznany moduł {name!r}",
                details={"available": sorted(self._specs)},
            ) from None

    def all(self) -> list[ModuleSpec]:
        return [self._specs[n] for n in self.topological_order()]

    def topological_order(self) -> list[str]:
        order: list[str] = []
        state: dict[str, int] = {}

        def visit(name: str) -> None:
            if state.get(name) == 2:
                return
            if state.get(name) == 1:
                raise ValueError(f"Cykl zależności przy module {name}")
            state[name] = 1
            for dep in self._specs[name].depends_on:
                visit(dep)
            state[name] = 2
            order.append(name)

        for name in self._specs:
            visit(name)
        return order

    def with_dependencies(self, names: list[str]) -> list[str]:
        """Zwraca wybrane moduły + wszystkie ich zależności, w kolejności wykonania."""
        needed: set[str] = set()

        def add(name: str) -> None:
            spec = self.get(name)
            if name in needed:
                return
            needed.add(name)
            for dep in spec.depends_on:
                add(dep)

        for n in names:
            add(n)
        return [n for n in self.topological_order() if n in needed]


@lru_cache
def get_registry() -> ModuleRegistry:
    return ModuleRegistry.from_yaml()
