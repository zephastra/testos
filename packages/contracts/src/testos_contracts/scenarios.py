from typing import Any

from pydantic import TypeAdapter

from .browser import BrowserScenario
from .scenario import PerformanceScenario

Scenario = PerformanceScenario | BrowserScenario


def parse_scenario(spec: dict[str, Any]) -> PerformanceScenario | BrowserScenario:
    return TypeAdapter(Scenario).validate_python(spec)
