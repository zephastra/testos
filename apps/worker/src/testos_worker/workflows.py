from dbos import DBOS

from .service import RunService

service = RunService()


@DBOS.step()
def execute_run_step(run_id: str) -> str:
    run = service.execute(run_id)
    return run.id


@DBOS.workflow()
def execute_run_workflow(run_id: str) -> str:
    return execute_run_step(run_id)
