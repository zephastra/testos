"""Bounded native validation cases. Never compile a page-supplied pattern."""

import re
from decimal import Decimal

from testos_contracts.form_shape import FieldShape

Trial = tuple[str, str, int]
_CLASSES = {r"\d": "4", "[0-9]": "4", "[a-z]": "m", "[A-Z]": "M"}
_PART = re.compile(r"(\\d|\[0-9\]|\[a-z\]|\[A-Z\])\{([1-9][0-9]?)\}")


def format_cases(pattern: str, minimum: int, maximum: int) -> list[Trial]:
    if len(pattern) > 48:
        raise ValueError("Unsupported format")
    parts = _PART.findall(pattern)
    if not 1 <= len(parts) <= 4 or pattern != "".join(token + "{" + n + "}" for token, n in parts):
        raise ValueError("Only a bounded sequence of fixed ASCII groups is supported")
    sample = "".join(_CLASSES[c] * int(n) for c, n in parts)
    spec = FieldShape(
        kind="text", required=False, low=max(0, minimum), high=None if maximum < 0 else maximum
    )
    if len(sample) > 96 or not spec.accepts(sample):
        raise ValueError("Unsupported or inconsistent length")
    cases = [("format", sample, 0)]
    offset = 0
    for i, (_, size) in enumerate(parts):
        cases.append((f"group{i + 1}", sample[:offset] + "!" + sample[offset + 1 :], 6))
        offset += int(size)
    return cases


def stepped_cases(low: str, high: str, step: str) -> list[Trial]:
    numbers = (low, high, step or "1")
    if not all(re.fullmatch(r"-?[0-9]{1,5}(?:\.[0-9]{1,4})?", n) for n in numbers):
        raise ValueError("Unsupported numeric bounds")
    scale = 10 ** max(len(n.partition(".")[2]) for n in numbers)
    start, end, tick = (int(Decimal(n) * scale) for n in numbers)
    shape = FieldShape(kind="number", required=False, low=start, high=end, step=tick)
    if start >= end:
        raise ValueError("Expected an increasing interval")

    def render(n: int) -> str:
        return format(Decimal(n) / scale, "f")

    valid = shape.boundaries()
    cases = [("under", render(start - tick), 2), ("min", render(start), 0)]
    if len(valid) > 2:
        cases.append(("middle", render(valid[len(valid) // 2]), 0))
    if len(valid) > 1:
        cases.append(("last", render(valid[-1]), 0))
    if not shape.accepts(end):
        cases.append(("off_grid_max", render(end), 5))
    else:
        cases.append(
            ("off_grid", format(Decimal(start) / scale + Decimal(tick) / (scale * 2), "f"), 5)
        )
    cases.append(("over", render(valid[-1] + tick), 3))
    return cases
