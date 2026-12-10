from testos_contracts import ExecutionStatus

_ALLOWED_TRANSITIONS: dict[ExecutionStatus, set[ExecutionStatus]] = {
    ExecutionStatus.PENDING: {
        ExecutionStatus.RUNNING,
        ExecutionStatus.CANCELLED,
        ExecutionStatus.ERROR,
    },
    ExecutionStatus.RUNNING: {
        ExecutionStatus.COMPLETED,
        ExecutionStatus.CANCELLED,
        ExecutionStatus.ERROR,
        ExecutionStatus.UNKNOWN,
    },
    ExecutionStatus.COMPLETED: set(),
    ExecutionStatus.CANCELLED: set(),
    ExecutionStatus.ERROR: set(),
    ExecutionStatus.UNKNOWN: set(),
}


def can_transition(current: ExecutionStatus, target: ExecutionStatus) -> bool:
    return target in _ALLOWED_TRANSITIONS[current]
