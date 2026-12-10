from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from threading import Event


@dataclass(frozen=True)
class DriverContext:
    run_id: str
    workdir: Path
    deadline: datetime
    cancel_event: Event = field(default_factory=Event)
    metadata: dict[str, str] = field(default_factory=dict)
    authorize_url: Callable[[str], None] | None = None
