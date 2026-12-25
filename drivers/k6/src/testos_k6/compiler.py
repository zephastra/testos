import json

from testos_contracts import PerformanceScenario

from .operations import operation_urls, operations_for


def compile_scenario(scenario: PerformanceScenario) -> str:
    stages = [{"duration": stage.duration, "target": stage.target} for stage in scenario.stages]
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
        receipt = (
            ", testos_sample: String(__VU) + '-' + String(__ITER)"
            if scenario.driver_options.get("receipt_clock")
            else ""
        )
        policy = (
            " responseCallback: http.expectedStatuses({min: 200, max: 299})," if receipt else ""
        )
        vu_tag = (
            ", {testos_vu: String(__VU)" + receipt + "}"
            if scenario.driver_options.get("min_participating_vus")
            else ""
        )
        # With the stages shortcut k6 reads the initial count from top-level vus.
        options["vus"] = scenario.stages[0].target
        steps = [
            {"id": operation.id, "url": url, "contains": operation.contains}
            for operation, url in zip(operations, operation_urls(scenario, operations), strict=True)
        ]
        return f"""import http from 'k6/http';
import {{ sleep }} from 'k6';
import {{ Gauge, Rate }} from 'k6/metrics';

export const options = {json.dumps(options, indent=2)};
const steps = {json.dumps(steps)};
const sessionField = {json.dumps(scenario.driver_options.get("session_field"))};
const operationResult = new Gauge('testos_operation_result');
const workflowFailed = new Rate('testos_workflow_failed');

export default function () {{
  let identity;
  for (let index = 0; index < steps.length; index++) {{
    const step = steps[index];
    const response = http.get(step.url, {{
      timeout: '5s', redirects: 0,{policy} tags: {{ name: step.id, operation: step.id{receipt} }},
    }});
    const statusOk = response.status >= 200 && response.status < 300;
    const assertionOk = statusOk && String(response.body || '').includes(step.contains);
    let consistent = true;
    if (assertionOk && sessionField) {{
      try {{
        const obj = response.json();
        const value = obj[sessionField];
        consistent = Object.prototype.hasOwnProperty.call(obj, sessionField)
          && ((typeof value === 'string' && value.trim().length > 0)
            || Number.isSafeInteger(value));
        if (index === 0) identity = value;
        else consistent = consistent && value === identity;
      }} catch (_) {{ consistent = false; }}
    }}
    const result = !statusOk ? 1 : !assertionOk ? 2 : !consistent ? 3 : 0;
    operationResult.add(result, {{ operation: step.id{receipt} }});
    if (result !== 0 || index === steps.length - 1) {{
      workflowFailed.add(result !== 0{vu_tag});
    }}
    // Space request starts within each VU, including the next iteration.
    sleep(1);
    if (result !== 0) {{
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
