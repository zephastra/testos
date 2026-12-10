from testos_contracts import ExecutionStatus
from testos_kernel import can_transition


def test_pending_can_start() -> None:
    assert can_transition(ExecutionStatus.PENDING, ExecutionStatus.RUNNING)


def test_completed_is_terminal() -> None:
    assert not can_transition(ExecutionStatus.COMPLETED, ExecutionStatus.RUNNING)
