import math
from dataclasses import dataclass, field
from threading import RLock


@dataclass(frozen=True)
class Quota:
    max_parallel_runs: int
    max_cost: float
    max_duration_seconds: float = 3600.0
    max_virtual_users: int = 1000
    current_parallel_runs: int = 0
    current_cost: float = 0.0

    def __post_init__(self) -> None:
        if self.max_parallel_runs < 1 or self.max_virtual_users < 1:
            raise ValueError("parallel run and virtual user limits must be positive")
        if not math.isfinite(self.max_duration_seconds) or self.max_duration_seconds <= 0:
            raise ValueError("maximum duration must be finite and positive")
        if any(
            not math.isfinite(value) or value < 0
            for value in (self.max_cost, self.current_cost)
        ):
            raise ValueError("quota costs must be finite and non-negative")
        if self.current_parallel_runs < 0:
            raise ValueError("current parallel runs cannot be negative")

    def allows(
        self,
        *,
        parallel_runs: int = 1,
        cost: float = 0.0,
        duration_seconds: float = 0.0,
        virtual_users: int = 0,
    ) -> bool:
        return (
            parallel_runs >= 0
            and cost >= 0
            and duration_seconds >= 0
            and virtual_users >= 0
            and self.current_parallel_runs + parallel_runs <= self.max_parallel_runs
            and self.current_cost + cost <= self.max_cost
            and duration_seconds <= self.max_duration_seconds
            and virtual_users <= self.max_virtual_users
        )


@dataclass(frozen=True)
class RunAdmission:
    allowed: bool
    reasons: tuple[str, ...] = ()
    policy_version: str = "scheduling-quota-v1"

    def require_allowed(self) -> None:
        if not self.allowed:
            raise PermissionError("; ".join(self.reasons))


def validate_run_admission(
    *,
    tenant_active: bool,
    principal_active: bool,
    duration_seconds: float,
    virtual_users: int,
    estimated_cost: float,
    quota: Quota,
) -> RunAdmission:
    reasons: list[str] = []
    if not tenant_active:
        reasons.append("tenant is suspended")
    if not principal_active:
        reasons.append("principal is disabled")
    if not math.isfinite(duration_seconds) or duration_seconds <= 0:
        reasons.append("run duration must be finite and positive")
    elif duration_seconds > quota.max_duration_seconds:
        reasons.append("run duration exceeds scheduling quota")
    if virtual_users < 1:
        reasons.append("run must request at least one virtual user")
    elif virtual_users > quota.max_virtual_users:
        reasons.append("virtual users exceed scheduling quota")
    if not math.isfinite(estimated_cost) or estimated_cost < 0:
        reasons.append("estimated cost must be finite and non-negative")
    elif not quota.allows(cost=estimated_cost):
        reasons.append("estimated cost exceeds remaining quota")
    if quota.current_parallel_runs >= quota.max_parallel_runs:
        reasons.append("parallel run quota exhausted")
    return RunAdmission(not reasons, tuple(reasons))


@dataclass
class SchedulerQuotas:
    """Process-local admission guard; distributed enforcement needs a shared store."""

    quotas: dict[str, Quota] = field(default_factory=dict)
    principal_runs: dict[tuple[str, str], int] = field(default_factory=dict)
    max_runs_per_principal: int = 2
    _active: dict[str, tuple[str, str]] = field(default_factory=dict)
    _estimates: dict[str, float] = field(default_factory=dict)
    _lock: RLock = field(default_factory=RLock, repr=False)

    def admit(
        self,
        *,
        run_id: str,
        tenant_id: str,
        principal_id: str,
        duration_seconds: float,
        virtual_users: int,
        estimated_cost: float,
        tenant_active: bool = True,
        principal_active: bool = True,
    ) -> RunAdmission:
        with self._lock:
            if run_id in self._active:
                return RunAdmission(False, ("run has already been admitted",))
            quota = self.quotas.get(tenant_id)
            if quota is None:
                return RunAdmission(False, ("no scheduling quota configured for tenant",))
            admission = validate_run_admission(
                tenant_active=tenant_active,
                principal_active=principal_active,
                duration_seconds=duration_seconds,
                virtual_users=virtual_users,
                estimated_cost=estimated_cost,
                quota=quota,
            )
            key = (tenant_id, principal_id)
            if self.principal_runs.get(key, 0) >= self.max_runs_per_principal:
                admission = RunAdmission(
                    False, (*admission.reasons, "principal parallel run quota exhausted")
                )
            if admission.allowed:
                self.quotas[tenant_id] = Quota(
                    max_parallel_runs=quota.max_parallel_runs,
                    max_cost=quota.max_cost,
                    max_duration_seconds=quota.max_duration_seconds,
                    max_virtual_users=quota.max_virtual_users,
                    current_parallel_runs=quota.current_parallel_runs + 1,
                    current_cost=quota.current_cost + estimated_cost,
                )
                self.principal_runs[key] = self.principal_runs.get(key, 0) + 1
                self._active[run_id] = key
                self._estimates[run_id] = estimated_cost
            return admission

    def release(self, run_id: str, *, actual_cost: float | None = None) -> bool:
        """Release a slot and optionally replace its estimate with actual cost."""
        if actual_cost is not None and (not math.isfinite(actual_cost) or actual_cost < 0):
            raise ValueError("actual cost must be finite and non-negative")
        with self._lock:
            key = self._active.pop(run_id, None)
            if key is None:
                return False
            estimate = self._estimates.pop(run_id, 0.0)
            settled_cost = estimate if actual_cost is None else actual_cost
            quota = self.quotas[key[0]]
            self.quotas[key[0]] = Quota(
                max_parallel_runs=quota.max_parallel_runs,
                max_cost=quota.max_cost,
                max_duration_seconds=quota.max_duration_seconds,
                max_virtual_users=quota.max_virtual_users,
                current_parallel_runs=max(0, quota.current_parallel_runs - 1),
                current_cost=max(0.0, quota.current_cost - estimate + settled_cost),
            )
            remaining = self.principal_runs[key] - 1
            if remaining:
                self.principal_runs[key] = remaining
            else:
                self.principal_runs.pop(key, None)
            return True
