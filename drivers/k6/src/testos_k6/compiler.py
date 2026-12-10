import json

from testos_contracts import PerformanceScenario

from .operations import operation_urls, operations_for


def compile_scenario(scenario: PerformanceScenario) -> str:
    stages = [
        {"duration": stage.duration, "target": stage.target} for stage in scenario.stages
    ]
    operations = operations_for(scenario)
    thresholds: dict[str, list[str]] = {}
    for slo in scenario.slo:
        if not operations or slo.metric.startswith("http_req_"):
            thresholds.setdefault(slo.metric, []).append(slo.expression)

    options: dict[str, object] = {
        "stages": stages,
        "thresholds": thresholds,
        "summaryTrendStats": ["avg", "min", "med", "max", "p(90)", "p(95)", "p(99)"],
    }

    if operations:
        options["startVUs"] = scenario.stages[0].target
        steps = [
            {"id": operation.id, "url": url, "contains": operation.contains}
            for operation, url in zip(operations, operation_urls(scenario, operations), strict=True)
        ]
        return f"""import http from 'k6/http';
import {{ sleep }} from 'k6';
import {{ Gauge, Rate }} from 'k6/metrics';

export const options = {json.dumps(options, indent=2)};
const steps = {json.dumps(steps)};
const operationResult = new Gauge('testos_operation_result');
const workflowFailed = new Rate('testos_workflow_failed');

export default function () {{
  for (let index = 0; index < steps.length; index++) {{
    const step = steps[index];
    const response = http.get(step.url, {{
      timeout: '5s', redirects: 0, tags: {{ name: step.id, operation: step.id }},
    }});
    const statusOk = response.status >= 200 && response.status < 300;
    const assertionOk = statusOk && String(response.body || '').includes(step.contains);
    operationResult.add(assertionOk ? 0 : statusOk ? 2 : 1, {{ operation: step.id }});
    if (!assertionOk || index === steps.length - 1) {{
      workflowFailed.add(!assertionOk);
    }}
    // Space request starts within each VU, including the next iteration.
    sleep(1);
    if (!assertionOk) {{
      break;
    }}
  }}
}}
"""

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
