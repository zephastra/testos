"""Metadata and dispatch for trusted, stateless observations and test methods.

Only the host composes a registry. No entry points, files or client-specified imports.
"""

from collections.abc import Callable
from dataclasses import dataclass
from importlib.util import find_spec
from pathlib import Path
from typing import Any, Literal

from .method_contract import MethodContract

Kind = Literal["observer", "method", "driver"]


@dataclass(frozen=True)
class Capability:
    id: str
    kind: Kind
    version: str
    objective: str | None
    # Existing plan stages and DriverRegistry drivers can advertise metadata only.
    factory: Callable[[], Any] | None = None
    dependency: str | None = None
    configured: Callable[[Path], bool] | None = None
    contract: MethodContract | None = None

    @property
    def installed(self) -> bool:
        return not self.dependency or find_spec(self.dependency) is not None


class CapabilityRegistry:
    def __init__(self, *entries: Capability) -> None:
        self._entries: dict[str, Capability] = {}
        for spec in entries:
            if not spec.id or not spec.version or spec.id in self._entries:
                raise ValueError("Missing or duplicate capability")
            self._entries[spec.id] = spec

    def entries(self) -> tuple[Capability, ...]:
        return tuple(self._entries.values())

    def spec(self, name: str) -> Capability:
        if name not in self._entries:
            raise ValueError("Unknown capability")
        return self._entries[name]

    def observer_manifest(self, name: str) -> dict[str, str | bool | None]:
        """Public compatibility information. Never instantiate a provider for discovery."""
        spec = self.spec(name)
        if spec.kind != "observer" or spec.factory is None:
            raise ValueError("Expected a bundled observer")
        return dict(
            id=spec.id,
            protocol="observer/1",
            version=spec.version,
            dependency=spec.dependency,
            available=spec.installed,
            objective=spec.objective,
        )

    def resolve(self, name: str, kind: Kind, version: str = "1") -> Any:
        spec = self.spec(name)
        if spec.version != version or spec.kind != kind or not spec.factory or not spec.installed:
            raise ValueError("Capability unavailable")
        return spec.factory()
