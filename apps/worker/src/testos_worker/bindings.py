from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import HttpUrl
from testos_contracts import DatasetInput, PerformanceScenario, Slo, TestCaseInput


def bind_test_inputs(
    scenario: PerformanceScenario, snapshot: dict[str, Any]
) -> PerformanceScenario:
    """Apply frozen query inputs and case checks before authorization and execution."""
    slos = list(scenario.slo)
    keys = {(s.metric, s.expression) for s in slos}
    for asset in snapshot["cases"]:
        case = TestCaseInput.model_validate(asset["content"])
        for check in case.checks:
            if (check.metric, check.expression) not in keys:
                slos.append(Slo(metric=check.metric, expression=check.expression))
                keys.add((check.metric, check.expression))
    target_url = scenario.target_url
    if snapshot.get("dataset"):
        dataset = DatasetInput.model_validate(snapshot["dataset"]["content"])
        parsed = urlsplit(str(target_url))
        query = parse_qsl(parsed.query, keep_blank_values=True)
        if {key for key, _ in query} & dataset.parameters.keys():
            raise ValueError("dataset parameters conflict with target URL parameters")
        query.extend(sorted(dataset.parameters.items()))
        target_url = HttpUrl(urlunsplit(parsed._replace(query=urlencode(query))))
    return scenario.model_copy(update={"slo": slos, "target_url": target_url})
