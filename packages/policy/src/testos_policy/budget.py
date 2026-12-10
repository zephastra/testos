import math
from dataclasses import dataclass, field
from datetime import datetime
from threading import RLock
from uuid import uuid4

from testos_contracts import BudgetReservation, ExecutionBudget


class BudgetExceeded(PermissionError):
    """Raised when an operation cannot be admitted within the remaining budget."""


@dataclass
class AgentBudget:
    limits: ExecutionBudget = field(default_factory=ExecutionBudget)
    started_at: datetime | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float = 0.0
    tool_calls: int = 0
    reservations: dict[str, BudgetReservation] = field(default_factory=dict)
    _lock: RLock = field(default_factory=RLock, repr=False)

    def __post_init__(self) -> None:
        if self.limits.reserved_input_tokens or self.limits.reserved_output_tokens:
            raise ValueError("budget limits cannot include existing reservations")
        if self.limits.reserved_cost or self.limits.reserved_tool_calls:
            raise ValueError("budget limits cannot include existing reservations")
        if self.started_at is not None and self.started_at.tzinfo is None:
            raise ValueError("budget start time must be timezone-aware")

    def start(self, now: datetime) -> None:
        if now.tzinfo is None:
            raise ValueError("budget start time must be timezone-aware")
        with self._lock:
            if self.started_at is None:
                self.started_at = now

    def remaining_wall_seconds(self, now: datetime) -> float:
        if now.tzinfo is None:
            raise ValueError("budget check time must be timezone-aware")
        if self.started_at is None:
            return self.limits.max_wall_seconds
        return self.limits.max_wall_seconds - (now - self.started_at).total_seconds()

    def _reserved(self) -> tuple[int, int, float, int]:
        return (
            sum(item.input_tokens for item in self.reservations.values()),
            sum(item.output_tokens for item in self.reservations.values()),
            sum(item.cost for item in self.reservations.values()),
            sum(item.tool_calls for item in self.reservations.values()),
        )

    def snapshot(self) -> ExecutionBudget:
        with self._lock:
            input_reserved, output_reserved, cost_reserved, calls_reserved = self._reserved()
            return ExecutionBudget(
                max_input_tokens=self.limits.max_input_tokens,
                max_output_tokens=self.limits.max_output_tokens,
                max_cost=self.limits.max_cost,
                max_wall_seconds=self.limits.max_wall_seconds,
                max_tool_calls=self.limits.max_tool_calls,
                reserved_input_tokens=input_reserved,
                reserved_output_tokens=output_reserved,
                reserved_cost=cost_reserved,
                reserved_tool_calls=calls_reserved,
            )

    def available(self, now: datetime) -> tuple[int, int, float, int, float]:
        snapshot = self.snapshot()
        return (
            snapshot.max_input_tokens - self.input_tokens - snapshot.reserved_input_tokens,
            snapshot.max_output_tokens - self.output_tokens - snapshot.reserved_output_tokens,
            snapshot.max_cost - self.cost - snapshot.reserved_cost,
            snapshot.max_tool_calls - self.tool_calls - snapshot.reserved_tool_calls,
            self.remaining_wall_seconds(now),
        )

    def reserve(
        self,
        *,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cost: float = 0.0,
        tool_calls: int = 0,
        wall_seconds: float = 0.0,
        now: datetime,
    ) -> BudgetReservation:
        values = (input_tokens, output_tokens, tool_calls)
        if any(
            not isinstance(value, int) or isinstance(value, bool) or value < 0
            for value in values
        ):
            raise ValueError("token and call reservations must be non-negative integers")
        if any(
            isinstance(value, bool) or not math.isfinite(value) or value < 0
            for value in (cost, wall_seconds)
        ):
            raise ValueError("cost and wall reservations must be finite and non-negative")
        available = self.available(now)
        labels = ("input tokens", "output tokens", "cost", "tool calls", "wall time")
        requested = (input_tokens, output_tokens, cost, tool_calls, wall_seconds)
        reasons = [
            f"insufficient {label} budget"
            for label, requested_value, available_value in zip(
                labels, requested, available, strict=True
            )
            if requested_value > available_value + 1e-9
        ]
        if reasons:
            raise BudgetExceeded("; ".join(reasons))
        reservation = BudgetReservation(
            reservation_id=f"budget-{uuid4().hex}",
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost=cost,
            tool_calls=tool_calls,
            wall_seconds=wall_seconds,
        )
        with self._lock:
            # Recheck under lock so concurrent callers cannot over-reserve.
            available = self.available(now)
            if any(
                requested_value > available_value + 1e-9
                for requested_value, available_value in zip(requested, available, strict=True)
            ):
                raise BudgetExceeded("budget changed concurrently; reservation rejected")
            self.reservations[reservation.reservation_id] = reservation
        return reservation

    def settle(self, reservation_id: str, *, actual_cost: float | None = None) -> None:
        """Settle at the reserved maximum unless an actual cost is supplied."""
        if actual_cost is not None and (not math.isfinite(actual_cost) or actual_cost < 0):
            raise ValueError("actual cost must be finite and non-negative")
        with self._lock:
            reservation = self.reservations.get(reservation_id)
            if reservation is None:
                raise KeyError("budget reservation not found")
            cost = reservation.cost if actual_cost is None else actual_cost
            if cost > reservation.cost + 1e-9:
                raise BudgetExceeded("actual cost exceeds the reserved cost")
            self.reservations.pop(reservation_id)
            self.input_tokens += reservation.input_tokens
            self.output_tokens += reservation.output_tokens
            self.tool_calls += reservation.tool_calls
            self.cost += cost

    def release(self, reservation_id: str) -> bool:
        with self._lock:
            return self.reservations.pop(reservation_id, None) is not None

    def exhausted(self, now: datetime) -> bool:
        return any(value <= 0 for value in self.available(now))
