"""Trusted local scenario adapters. Keep historic plan IDs and native evidence intact."""

import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from testos_contracts.verification import VerificationPlan

from . import order_lab as lab
from . import payment
from .agent_hook import digest
from .local_acceptance import assess

Record = dict[str, Any]
INTEGER = "integer-predicate/v1"
MACHINE = "state-equivalence/v1"


@dataclass(frozen=True)
class Context:
    root: Path
    folder: Path
    policy: Record | None


@dataclass(frozen=True)
class Adapter:
    target: str
    objective: str
    methods: tuple[str, ...]
    drivers: tuple[str, ...]
    metrics: tuple[str, ...]
    prepare: Callable[[Context], Record]
    execute: Callable[[Context, bool], Record]
    observed_only: tuple[str, ...] = ()
    control: bool = False

    def describe(self, identifier: str) -> VerificationPlan:
        return VerificationPlan(
            origin="local",
            plan_ref=identifier,
            target_kind=self.target,
            objective=self.objective,
            methods=self.methods,
            drivers=self.drivers,
            metrics=self.metrics,
            observed_only=self.observed_only,
        )

    def replay(self, context: Context, plan: Record, fixed: bool) -> Record:
        if fixed and not self.control:
            raise ValueError("该场景不提供预置修复对照。")
        expected = self.prepare(context)
        if self.prepare is predicate:
            expected_driver = MACHINE if "machine" in expected["rule"] else INTEGER
            if plan["driver"] != expected_driver:
                raise ValueError("规则与执行器不匹配")
        pinned = {key: plan[key] for key in expected if key in plan}
        if digest(pinned) != digest(expected):
            raise ValueError("规则、样本、环境或负载脚本已改变，请重新确认。")
        return self.execute(context, fixed)


def erp(context: Context) -> Record:
    payment.checksum(context.folder / "erp.py")
    return {
        "rule": lab.RULE,
        "conditions": lab.PLAN,
        "load_hash": payment.checksum(context.folder / "load.js"),
        "database": "PostgreSQL" if os.getenv("TESTOS_LAB_PG_PORT") else "SQLite",
        "cache": "Redis" if os.getenv("TESTOS_LAB_REDIS") else "Memory",
    }


def callbacks(context: Context) -> Record:
    payment.checksum(context.folder / "payment.py")
    return {"rule": payment.RULE, "cases": payment.CASES, "initial_stock": 10, "ack": 200}


def predicate(context: Context) -> Record:
    if not context.policy:
        raise ValueError("缺少固定验收规则。")
    return {"rule": context.policy["rule"], "policy": digest(context.policy)}


def evaluate(context: Context, fixed: bool) -> Record:
    result = assess(context.root, context.policy) or {"gate": "INCONCLUSIVE"}
    is_machine = context.policy and "machine" in context.policy["rule"]
    return {**result, "driver": MACHINE if is_machine else INTEGER}


ADAPTERS = {
    lab.DRIVER: Adapter(
        "erp",
        "consistency",
        ("scenario", "load", "reconciliation"),
        lab.TOOLS,
        ("stock", "difference_cents", "affected_orders"),
        erp,
        lambda ctx, fixed: lab.run_lab(ctx.folder, fixed),
        ("p95_ms",),
        control=True,
    ),
    payment.DRIVER: Adapter(
        "payment",
        "idempotency",
        ("scenario", "reconciliation"),
        ("python", "sqlite"),
        ("status", "stock", "shipments"),
        callbacks,
        lambda ctx, _: payment.replay(ctx.folder / "payment.py"),
    ),
    MACHINE: Adapter(
        "state-model",
        "equivalence",
        ("differential", "breadth-first"),
        ("json-state-machine",),
        ("observable-values",),
        predicate,
        evaluate,
    ),
    INTEGER: Adapter(
        "code",
        "predicate",
        ("boundary", "operator-mutation"),
        ("python-ast",),
        ("counterexamples", "mutants"),
        predicate,
        evaluate,
    ),
}


def adapter_for(driver: str) -> Adapter:
    if driver not in ADAPTERS:
        raise ValueError("缺少可核对的规则、驱动或数据。请人工确认，不能自动放行。")
    return ADAPTERS[driver]
