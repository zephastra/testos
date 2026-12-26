"""Bounded two-axis physics. Only the host constructs the world and reads its state."""

from __future__ import annotations

import hashlib
import importlib
import math
import random
from pathlib import Path
from types import ModuleType

from pydantic import Field, model_validator

from .project_scan import fingerprint
from .trace_check import Row, Strict


class Arena(Strict):
    seed: int = Field(ge=0, le=2**32 - 1)
    jitter_mm: int = Field(ge=0, le=20)
    target_x_mm: int = Field(ge=-5000, le=5000)
    target_y_mm: int = Field(ge=-5000, le=5000)
    obstacle_x_mm: int = Field(ge=-5000, le=5000)
    obstacle_y_mm: int = Field(ge=-5000, le=5000)
    radius_mm: int = Field(ge=20, le=500)
    ticks: int = Field(ge=1, le=1000)
    max_speed_mm_s: int = Field(ge=1, le=2500)
    stop_mm_s: int = Field(ge=0, le=50)


class Force(Strict):
    ticks: int = Field(ge=1, le=1000)
    x_mn: int = Field(ge=-5000, le=5000)
    y_mn: int = Field(ge=-5000, le=5000)


class Program(Strict):
    forces: list[Force] = Field(min_length=1, max_length=100)


def runtime() -> ModuleType:
    try:
        engine = importlib.import_module("mujoco")
        if engine.__version__ == "3.3.7" and engine.mj_versionString() == "3.3.7":
            return engine
    except (ImportError, OSError, AttributeError) as exc:
        raise ValueError("Install optional mujoco 3.3.7") from exc
    raise ValueError("Unsupported MuJoCo version")


def pin() -> str:
    # Inspect metadata and bytes without initializing native code during an MCP preview.
    from importlib.metadata import PackageNotFoundError, version
    from importlib.util import find_spec

    try:
        installed = version("mujoco")
    except PackageNotFoundError as exc:
        raise ValueError("Install optional mujoco 3.3.7") from exc
    spec = find_spec("mujoco")
    if installed != "3.3.7" or not spec or not spec.origin:
        raise ValueError("Unsupported MuJoCo runtime")
    root = Path(spec.origin).parent
    native = sorted(
        p
        for p in root.iterdir()
        if p.is_file()
        and (p.suffix in (".pyd", ".dll", ".so", ".dylib") or p.name.startswith("libmujoco."))
    )
    if not any(p.name.startswith(("mujoco.dll", "libmujoco.")) for p in native) or not any(
        p.name.startswith("_functions.") for p in native
    ):
        raise ValueError("Missing native runtime")
    return fingerprint(
        [
            installed,
            [
                (p.name, hashlib.sha256(p.read_bytes()).hexdigest())
                for p in [Path(spec.origin), *native]
            ],
        ]
    )


class Region(Strict):
    x_mm: int = Field(ge=-5000, le=5000)
    y_mm: int = Field(ge=-5000, le=5000)
    radius_mm: int = Field(ge=10, le=500)


class Barrier(Region):
    end_x_mm: int = Field(ge=-5000, le=5000)
    end_y_mm: int = Field(ge=-5000, le=5000)

    def at(self, phase: float) -> tuple[float, float]:
        return (
            self.x_mm + (self.end_x_mm - self.x_mm) * phase,
            self.y_mm + (self.end_y_mm - self.y_mm) * phase,
        )


class Checkpoint(Region):
    deadline: int = Field(gt=0, le=1000)
    dwell_ticks: int = Field(default=1, ge=1, le=1000)


class Course(Arena):
    barriers: list[Barrier] = Field(min_length=1, max_length=6)
    checkpoints: list[Checkpoint] = Field(min_length=1, max_length=12)
    mass_g: int = Field(ge=250, le=5000)
    latency_ticks: int = Field(default=0, ge=0, le=100)
    drift_x_mn: int = Field(default=0, ge=-500, le=500)
    drift_y_mn: int = Field(default=0, ge=-500, le=500)

    @model_validator(mode="after")
    def order(self) -> Course:
        deadlines = [c.deadline for c in self.checkpoints]
        if self.latency_ticks >= self.ticks or any(
            sum(c.dwell_ticks for c in self.checkpoints[:i]) > d
            for i, d in enumerate(deadlines, 1)
        ):
            raise ValueError("Impossible delay or dwell time")
        if deadlines != sorted(set(deadlines)) or deadlines[-1] > self.ticks:
            raise ValueError("Use increasing checkpoint deadlines")
        for b in self.barriers:
            if (
                math.hypot(b.end_x_mm - self.target_x_mm, b.end_y_mm - self.target_y_mm)
                <= 50 + b.radius_mm
            ):
                raise ValueError("Target obstructed at end")
        return self


def simulate(arena: Arena, program: Program) -> Row:
    mj = runtime()
    barriers = arena.barriers if isinstance(arena, Course) else []
    gates = arena.checkpoints if isinstance(arena, Course) else []
    mass = arena.mass_g / 1000 if isinstance(arena, Course) else 1
    passed: list[int] = []
    dynamic = "".join(
        f'<body mocap="true" pos="{b.x_mm / 1000} {b.y_mm / 1000} 0">'
        f'<geom type="sphere" size="{b.radius_mm / 1000}"/></body>'
        for b in barriers
    )
    world = f"""<mujoco><option timestep="0.01" gravity="0 0 0" integrator="Euler"/>
    <worldbody><geom type="sphere" size="{arena.radius_mm / 1000}"
        pos="{arena.obstacle_x_mm / 1000} {arena.obstacle_y_mm / 1000} 0"/>
    {dynamic}<body><joint type="slide" axis="1 0 0"/><joint type="slide" axis="0 1 0"/>
    <geom type="sphere" size="0.05" mass="{mass}"/></body></worldbody></mujoco>"""
    model = mj.MjModel.from_xml_string(world)
    data = mj.MjData(model)
    data.qpos[1] = random.Random(arena.seed).randint(-arena.jitter_mm, arena.jitter_mm) / 1000
    mj.mj_forward(model, data)
    if (
        data.ncon
        or math.hypot(
            arena.target_x_mm - arena.obstacle_x_mm, arena.target_y_mm - arena.obstacle_y_mm
        )
        <= arena.radius_mm + 50
    ):
        raise ValueError("Invalid world")
    trace: list[list[float]] = []
    contacts = peak = 0
    first = None
    dwell = 0
    delay = arena.latency_ticks if isinstance(arena, Course) else 0
    drift = (arena.drift_x_mn, arena.drift_y_mn) if isinstance(arena, Course) else (0, 0)
    commands = [(0, 0)] * delay
    for force in program.forces:
        for _ in range(force.ticks):
            commands.append((force.x_mn, force.y_mn))
            fx, fy = commands[len(trace)]
            data.qfrc_applied[:] = [(fx + drift[0]) / 1000, (fy + drift[1]) / 1000]
            x0, y0 = data.qpos * 1000
            tick = len(trace) + 1
            for j, b in enumerate(barriers):
                bx, by = b.at(tick / arena.ticks)
                data.mocap_pos[j, :2] = [bx / 1000, by / 1000]
            mj.mj_step(model, data)
            mj.mj_forward(model, data)
            x, y = data.qpos * 1000
            speed = math.hypot(*data.qvel) * 1000
            peak = max(peak, math.ceil(speed - 1e-8))
            # Check the swept segment too, including tangential contact between steps.
            dx, dy = x - x0, y - y0
            ox, oy = arena.obstacle_x_mm - x0, arena.obstacle_y_mm - y0
            t = max(0.0, min(1.0, (ox * dx + oy * dy) / (dx * dx + dy * dy or 1.0)))
            hit = bool(data.ncon or math.hypot(ox - t * dx, oy - t * dy) <= arena.radius_mm + 50)
            # Use relative displacement to catch two bodies crossing between ticks.
            for b in barriers:
                u, v = b.at((tick - 1) / arena.ticks)
                end_x, end_y = b.at(tick / arena.ticks)
                ax, ay = u - x0, v - y0
                vx, vy = dx - (end_x - u), dy - (end_y - v)
                f = max(0.0, min(1.0, (ax * vx + ay * vy) / (vx * vx + vy * vy or 1.0)))
                if math.hypot(ax - f * vx, ay - f * vy) <= b.radius_mm + 50:
                    hit = True
            if len(passed) < len(gates):
                gate = gates[len(passed)]
                if (
                    tick <= gate.deadline
                    and math.hypot(x - gate.x_mm, y - gate.y_mm) <= gate.radius_mm
                ):
                    dwell += 1
                    if dwell == gate.dwell_ticks:
                        passed.append(tick)
                        dwell = 0
                else:
                    dwell = 0
            trace.append([float(x), float(y), float(speed), hit])
            if hit:
                contacts += 1
                first = first or len(trace)
    if any(w.number for w in data.warning) or not math.isclose(data.time, arena.ticks * 0.01):
        raise ValueError("Invalid simulation")
    return dict(
        **(
            dict(
                checkpoint_ticks=passed,
                dwell_ticks=[gate.dwell_ticks for gate in gates],
                latency_ticks=delay,
                drift_mn=list(drift),
                required_checkpoints=len(gates),
                deadlines=[gate.deadline for gate in gates],
            )
            if gates
            else {}
        ),
        trajectory=fingerprint(trace),
        contacts=contacts,
        first_contact_tick=first,
        peak_mm_s=peak,
        final_mm_s=math.ceil(speed - 1e-8),
        ticks=len(trace),
        final_error_um=math.ceil(
            math.hypot(x - arena.target_x_mm, y - arena.target_y_mm) * 1000 - 1e-7
        ),
    )


def observe(reference: Row, candidate: Row, limit: int) -> Row:
    return replay(Arena.model_validate(reference), candidate, limit)


def route(reference: Row, candidate: Row, limit: int) -> Row:
    return replay(Course.model_validate(reference), candidate, limit)


def replay(arena: Arena, candidate: Row, limit: int) -> Row:
    program = Program.model_validate(candidate)
    if sum(f.ticks for f in program.forces) != arena.ticks:
        return {"complete": False}
    facts = simulate(arena, program)
    return dict(
        **facts,
        complete=facts == simulate(arena, program),
        engine="3.3.7",
        replays=2,
        speed_limit=arena.max_speed_mm_s,
        stop_limit=arena.stop_mm_s,
        seed=arena.seed,
        missed_deadline=facts["final_error_um"] > limit * 1000
        or facts["final_mm_s"] > arena.stop_mm_s,
    )
