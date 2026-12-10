import json

from testos_contracts import PerformanceScenario


def compile_scenario(scenario: PerformanceScenario) -> str:
    stages = [
        {"duration": stage.duration, "target": stage.target} for stage in scenario.stages
    ]
    thresholds: dict[str, list[str]] = {}
    for slo in scenario.slo:
        thresholds.setdefault(slo.metric, []).append(slo.expression)

    options = {
        "stages": stages,
        "thresholds": thresholds,
        "summaryTrendStats": ["avg", "min", "med", "max", "p(90)", "p(95)", "p(99)"],
    }

    return f"""import http from 'k6/http';
import {{ check }} from 'k6';

export const options = {json.dumps(options, indent=2)};

export default function () {{
  const response = http.get(__ENV.TARGET_URL, {{
    timeout: '{scenario.total_duration_seconds}s',
    redirects: 0,
  }});
  check(response, {{
    'status is 2xx': (r) => r.status >= 200 && r.status < 300,
  }});
}}
"""
