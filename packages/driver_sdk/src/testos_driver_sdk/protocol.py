from typing import Protocol

from testos_contracts import (
    DriverManifest,
    DriverResult,
    EngineProbe,
    ExecutionRequest,
    ExecutionResources,
)

from .context import DriverContext


class TargetAdapter(Protocol):
    manifest: DriverManifest

    def probe(self) -> EngineProbe: ...

    def self_test(self) -> EngineProbe: ...

    def validate(self, request: ExecutionRequest) -> ExecutionResources: ...

    def prepare(self, context: DriverContext) -> None: ...

    def execute(self, context: DriverContext, request: ExecutionRequest) -> DriverResult: ...

    def cleanup(self, context: DriverContext) -> None: ...
