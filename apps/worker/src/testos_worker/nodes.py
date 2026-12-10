import logging
import platform
from threading import Event, Thread

from testos_contracts import DriverManifest, EngineProbe
from testos_driver_sdk import DriverRegistry
from testos_storage.driver_lifecycle import (
    complete_installation_check,
    get_installation,
    refresh_node_installations,
)
from testos_storage.drivers import finish_driver_task, pending_driver_tasks, publish_node

logger = logging.getLogger(__name__)


class NodeRuntime:
    def __init__(self, node_id: str, registry: DriverRegistry) -> None:
        self.node_id = node_id
        self.registry = registry
        self.stop = Event()
        self._checks: dict[str, EngineProbe] = {}

    def publish(self) -> None:
        drivers = []
        for name in self.registry.list():
            try:
                probe = self.registry.create(name).probe()
                previous = self._checks.get(name)
                if (
                    previous
                    and not previous.available
                    and previous.fingerprint == probe.fingerprint
                ):
                    probe = previous
            except Exception as exc:
                probe = EngineProbe(
                    available=False, reason=f"engine probe failed: {type(exc).__name__}"
                )
            drivers.append(
                {
                    "manifest": self.registry.manifest(name).model_dump(mode="json"),
                    "probe": probe.model_dump(mode="json"),
                }
            )
        for name, error in self.registry.errors.items():
            drivers.append(
                {
                    "manifest": DriverManifest(
                        id=name, name=name, version="unknown", engine="unknown", kinds=[]
                    ).model_dump(mode="json"),
                    "probe": EngineProbe(available=False, reason=error).model_dump(mode="json"),
                }
            )
        refresh_node_installations(self.node_id, self.registry)
        publish_node(self.node_id, platform.system().lower(), drivers)

    def _heartbeat(self) -> None:
        while not self.stop.wait(5):
            try:
                self.publish()
            except Exception:
                logger.exception("node heartbeat failed")

    def _self_checks(self) -> None:
        while not self.stop.wait(1):
            try:
                for task in pending_driver_tasks(self.node_id):
                    try:
                        payload = task.get("payload") or {}
                        installation = (
                            get_installation(task["tenant_id"], payload["installation_id"])
                            if payload.get("installation_id")
                            else None
                        )
                        if payload.get("installation_id"):
                            if (
                                not installation
                                or installation["status"] != "CHECKING"
                                or installation["revision"] != payload["revision"]
                            ):
                                raise ValueError(
                                    "self-check configuration was superseded or removed"
                                )
                            if (
                                self.registry.manifest(task["driver_id"]).version
                                != installation["version"]
                            ):
                                raise ValueError(
                                    "requested adapter version is not installed on this node"
                                )
                        probe = self.registry.create(
                            task["driver_id"],
                            installation["configuration"] if installation else None,
                        ).self_test()
                    except Exception as exc:
                        probe = EngineProbe(
                            available=False, reason=f"self-check failed: {type(exc).__name__}"
                        )
                    if (task.get("payload") or {}).get("installation_id"):
                        complete_installation_check(
                            task["tenant_id"],
                            task["payload"]["installation_id"],
                            task["payload"]["revision"],
                            probe.model_dump(mode="json"),
                        )
                    else:
                        self._checks[task["driver_id"]] = probe
                    finish_driver_task(task["tenant_id"], task["id"], probe.model_dump(mode="json"))
                    self.publish()
            except Exception:
                logger.exception("driver self-check loop failed")

    def start(self) -> None:
        self.publish()
        Thread(target=self._heartbeat, daemon=True, name="driver-heartbeat").start()
        Thread(target=self._self_checks, daemon=True, name="driver-self-checks").start()
