from testos_policy import Quota, SchedulerQuotas, validate_run_admission


def _quota(
    *,
    max_parallel_runs: int = 2,
    max_cost: float = 10.0,
    max_duration_seconds: float = 300,
    max_virtual_users: int = 100,
) -> Quota:
    return Quota(
        max_parallel_runs=max_parallel_runs,
        max_cost=max_cost,
        max_duration_seconds=max_duration_seconds,
        max_virtual_users=max_virtual_users,
    )


def test_admission_checks_duration_vu_and_cost() -> None:
    result = validate_run_admission(
        tenant_active=True,
        principal_active=True,
        duration_seconds=301,
        virtual_users=101,
        estimated_cost=11,
        quota=_quota(),
    )
    assert not result.allowed
    assert len(result.reasons) == 3


def test_admission_rejects_disabled_identity_and_nan_cost() -> None:
    result = validate_run_admission(
        tenant_active=False,
        principal_active=False,
        duration_seconds=10,
        virtual_users=1,
        estimated_cost=float("nan"),
        quota=_quota(),
    )
    assert not result.allowed
    assert "tenant is suspended" in result.reasons
    assert "principal is disabled" in result.reasons
    assert "estimated cost must be finite and non-negative" in result.reasons


def test_scheduler_is_idempotent_and_releases_slots() -> None:
    scheduler = SchedulerQuotas(quotas={"tenant-a": _quota()})
    first = scheduler.admit(
        run_id="run-1",
        tenant_id="tenant-a",
        principal_id="user-1",
        duration_seconds=10,
        virtual_users=1,
        estimated_cost=2,
    )
    duplicate = scheduler.admit(
        run_id="run-1",
        tenant_id="tenant-a",
        principal_id="user-1",
        duration_seconds=10,
        virtual_users=1,
        estimated_cost=2,
    )
    assert first.allowed
    assert not duplicate.allowed
    assert scheduler.quotas["tenant-a"].current_parallel_runs == 1
    assert scheduler.release("run-1", actual_cost=3)
    assert scheduler.quotas["tenant-a"].current_parallel_runs == 0
    assert scheduler.quotas["tenant-a"].current_cost == 3
    assert not scheduler.release("run-1")


def test_unknown_tenant_fails_closed() -> None:
    scheduler = SchedulerQuotas()
    result = scheduler.admit(
        run_id="run-1",
        tenant_id="tenant-a",
        principal_id="user-1",
        duration_seconds=10,
        virtual_users=1,
        estimated_cost=1,
    )
    assert not result.allowed
    assert result.reasons == ("no scheduling quota configured for tenant",)


def test_principal_limit_is_enforced() -> None:
    scheduler = SchedulerQuotas(
        quotas={"tenant-a": _quota(max_parallel_runs=10)}, max_runs_per_principal=1
    )
    for run_id in ("run-1", "run-2"):
        result = scheduler.admit(
            run_id=run_id,
            tenant_id="tenant-a",
            principal_id="user-1",
            duration_seconds=10,
            virtual_users=1,
            estimated_cost=1,
        )
        assert result.allowed == (run_id == "run-1")
