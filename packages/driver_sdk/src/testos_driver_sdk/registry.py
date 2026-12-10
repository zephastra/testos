import weakref
from collections.abc import Callable
from dataclasses import dataclass
from importlib.metadata import entry_points
from threading import RLock

from testos_contracts import DriverManifest

from .protocol import TargetAdapter


@dataclass(frozen=True)
class DriverRegistration:
    manifest: DriverManifest
    factory: Callable[[], TargetAdapter]


class DriverRegistry:
    """A catalog of factories, never shared mutable execution instances."""

    def __init__(self) -> None:
        self._registrations: dict[str, DriverRegistration] = {}
        self._instances: weakref.WeakValueDictionary[int, TargetAdapter] = (
            weakref.WeakValueDictionary()
        )
        self.errors: dict[str, str] = {}
        self._lock = RLock()

    def register(self, manifest: DriverManifest, factory: Callable[[], TargetAdapter]) -> None:
        if manifest.id in self._registrations:
            raise ValueError(f"driver already registered: {manifest.id}")
        self._registrations[manifest.id] = DriverRegistration(manifest, factory)

    def create(self, name: str, configuration: dict[str, str] | None = None) -> TargetAdapter:
        with self._lock:
            driver = self._create(name)
            if configuration:
                configure = getattr(driver, "configure", None)
                if not callable(configure):
                    raise ValueError("driver does not support engine configuration")
                configure(configuration)
            return driver

    def _create(self, name: str) -> TargetAdapter:
        registration = self._registrations.get(name)
        if registration is None:
            raise KeyError(f"driver not registered: {name}")
        driver = registration.factory()
        if id(driver) in self._instances:
            raise ValueError("driver factories must create an independent instance for every run")
        if driver.manifest != registration.manifest:
            raise ValueError("driver instance manifest differs from registered manifest")
        self._instances[id(driver)] = driver
        return driver

    def get(self, name: str) -> TargetAdapter:
        return self.create(name)

    def list(self) -> list[str]:
        return sorted(self._registrations)

    def manifest(self, name: str) -> DriverManifest:
        return self._registrations[name].manifest


def discover_drivers() -> DriverRegistry:
    registry = DriverRegistry()
    for point in sorted(entry_points(group="testos.drivers"), key=lambda p: p.name):
        try:
            registration = point.load()()
            if not isinstance(registration, DriverRegistration):
                raise TypeError("entry point must return DriverRegistration")
            if point.name != registration.manifest.id:
                raise ValueError("entry point name must match driver ID")
            registry.register(registration.manifest, registration.factory)
        except Exception as exc:
            registry.errors[point.name] = f"{type(exc).__name__}: {exc}"
    return registry
