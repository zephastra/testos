import logging
import os
import time

from dbos import DBOS, DBOSConfig
from testos_observability import configure_observability
from testos_storage import list_pending_runs
from testos_storage.drivers import acquire_node_lease, reconcile_node_runs

from .nodes import NodeRuntime

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("testos-worker")

database_url = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://testos:testos@localhost:5432/testos",
).replace("postgresql+psycopg://", "postgresql://")

config: DBOSConfig = {
    "name": "testos-worker",
    "application_version": "0.3.0-ai",
    "system_database_url": database_url,
}
DBOS(config=config)
configure_observability("testos-worker")

from .workflows import execute_run_workflow, service  # noqa: E402


def main() -> None:
    _lease = acquire_node_lease(service.node_id)
    reconcile_node_runs(service.node_id)
    from testos_storage.ai import reconcile_planning

    from .fixtures import recover_data_leases
    recover_data_leases(service.node_id)
    reconcile_planning(service.node_id)
    runtime = NodeRuntime(service.node_id, service.drivers)
    runtime.start()
    DBOS.launch()
    next_cleanup=time.monotonic()+30
    while True:
        try:
            if time.monotonic()>=next_cleanup:
                recover_data_leases(service.node_id)
                next_cleanup=time.monotonic()+30
            from .ai_planner import process_one
            process_one(service.node_id)
            pending = list_pending_runs()
            for run in pending:
                if run.execution_binding and run.execution_binding.node_id != service.node_id:
                    continue
                logger.info("executing run %s", run.id)
                execute_run_workflow(run.id)
        except Exception:
            logger.exception("worker iteration failed")
        time.sleep(1)


if __name__ == "__main__":
    main()
