import asyncio
import json
import os
from pathlib import Path
from typing import Annotated

import httpx
import typer
import yaml

from .accept import register_accept
from .agent_commands import register_agent
from .agent_guide import project_profile
from .agent_handoff import handoff
from .agent_kit import agent_kit, agent_retest, agent_serve
from .agent_memory import history as agent_history
from .agent_memory import regression as agent_regression
from .agent_proposal import draft_plan, review_plan
from .agent_relay import relay
from .agent_review import review_next
from .assist import assist
from .async_observation import setup_redis
from .autonomous import register_flow
from .brokers import setup_broker
from .browser_case import (
    browser_history,
    browser_plan,
    browser_repair,
    browser_result,
    browser_run,
    browser_survey,
)
from .browser_setup import browser_bind, browser_setup
from .ci_check import ci_check
from .client_link import link_client
from .connection import approve, draft_export, link_serve, recheck, setup
from .data_agent import data_agent
from .data_check import data_check, data_result
from .delivery_draft import delivery_labels, draft_delivery
from .delivery_setup import delivery_plan
from .file_checks import file_check, file_plugins
from .flow_observer import confirm_recovery, setup_observer
from .form_check import form_check, form_result
from .form_planner import form_discover, form_plan
from .journey_bundle import export_journey, verify_journey
from .link_check import check_connection
from .live_delivery import capture_delivery, join_delivery
from .load_history import performance_result
from .local_api import api_check
from .local_check import register
from .local_fixture import fixture_copy, fixture_reset
from .local_load import performance
from .local_plan import plan_local
from .local_retest import approve_retest, retest_local, retest_status
from .local_series import series_result
from .local_verification import verification_result, verify_local
from .monitors import setup_monitor
from .observer_plugins import plugins
from .project_commands import register_center
from .project_scope import plan_project
from .relational_snapshot import snapshot_sql
from .repair_context import repair_context
from .resource_trace import sample_process
from .review import register_review
from .runtime_commands import register_runtime
from .schema_samples import schema_samples
from .spa import spa_result
from .spa_attach import spa_attach
from .spa_flow import spa_config
from .spa_policy import spa_policy
from .spa_scope import spa_scope
from .spa_setup import spa_draft
from .spa_start import spa_agent, spa_start
from .start import register_start
from .state_check import state_check, state_result
from .trace_check import trace_plan
from .ui_agent import ui_agent
from .ui_connect import connect as connect_ui
from .ui_explore import ui_explore
from .ui_inspect import ui_inspect
from .ui_map import ui_map
from .ui_tour import ui_tour
from .web_boundaries import boundaries, boundary_asset
from .web_check import app as web_check
from .web_draft import form_draft
from .web_exercise import register as register_web_exercise
from .web_flow import register as register_web_flow
from .web_session import register as register_web_session

app = typer.Typer(help="TestOS command line interface")
app.add_typer(web_check, name="web-check")
register_web_session(web_check)
register_web_exercise(web_check)
register_web_flow(web_check)
web_check.command("boundaries")(boundaries)
web_check.command("boundary-asset")(boundary_asset)
web_check.command("form-draft")(form_draft)
register(app)
register_agent(app)
register_start(app)
register_accept(app)
register_review(app)
register_center(app)
register_runtime(app)
register_flow(app)
app.command("ui-inspect")(ui_inspect)
app.command("ui-tour")(ui_tour)
app.command("ui-map")(ui_map)
app.command("ui-explore")(ui_explore)
app.command("ui-agent")(ui_agent)
app.command("ui-connect")(connect_ui)
app.command("performance")(performance)
app.command("performance-result")(performance_result)
app.command("performance-series")(series_result)
app.command("plan-local")(plan_local)
app.command("api-check")(api_check)
app.command("approve-retest")(approve_retest)
app.command("retest-local")(retest_local)
app.command("retest-status")(retest_status)
app.command("form-discover")(form_discover)
app.command("form-plan")(form_plan)
app.command("browser-survey")(browser_survey)
app.command("browser-setup")(browser_setup)
app.command("browser-bind")(browser_bind)
app.command("browser-plan")(browser_plan)
app.command("browser-run")(browser_run)
app.command("browser-result")(browser_result)
app.command("spa-result")(spa_result)
app.command("spa-attach")(spa_attach)
app.command("spa-policy")(spa_policy)
app.command("spa-scope")(spa_scope)
app.command("spa-start")(spa_start)
app.command("spa-agent")(spa_agent)
app.command("file-plugins")(file_plugins)
app.command("plugins")(plugins)
app.command("data-check")(data_check)
app.command("data-agent")(data_agent)
app.command("data-result")(data_result)
app.command("state-check")(state_check)
app.command("snapshot-sql")(snapshot_sql)
app.command("sample-process")(sample_process)
app.command("trace-plan")(trace_plan)
app.command("capture-delivery")(capture_delivery)
app.command("join-delivery")(join_delivery)
app.command("draft-delivery")(draft_delivery)
app.command("delivery-labels")(delivery_labels)
app.command("delivery-plan")(delivery_plan)
app.command("state-result")(state_result)
app.command("agent-kit")(agent_kit)
app.command("setup")(setup)
app.command("assist")(assist)
app.command("link-client")(link_client)
app.command("check-connection")(check_connection)
app.command("draft-export")(draft_export)
app.command("draft-plan")(draft_plan)
app.command("plan-project")(plan_project)
app.command("repair-context")(repair_context)
app.command("export-journey")(export_journey)
app.command("verify-journey")(verify_journey)
app.command("review-plan")(review_plan)
app.command("review-next")(review_next)
app.command("project-profile")(project_profile)
app.command("relay")(relay)
app.command("handoff")(handoff)
app.command("ci-check")(ci_check)
app.command("schema-samples")(schema_samples)
app.command("project-history")(agent_history)
app.command("run-regression")(agent_regression)
app.command("approve")(approve)
app.command("recheck")(recheck)
app.command("agent-link-serve", hidden=True)(link_serve)
app.command("agent-retest")(agent_retest)
app.command("agent-serve", hidden=True)(agent_serve)
app.command("file-check")(file_check)
app.command("spa-config")(spa_config)
app.command("spa-draft")(spa_draft)
app.command("browser-repair")(browser_repair)
app.command("browser-history")(browser_history)
app.command("form-check")(form_check)
app.command("form-result")(form_result)
app.command("confirm-recovery")(confirm_recovery)
app.command("setup-redis")(setup_redis)
app.command("setup-monitor")(setup_monitor)
app.command("setup-broker")(setup_broker)
app.command("setup-observer")(setup_observer)
app.command("fixture-copy")(fixture_copy)
app.command("fixture-reset")(fixture_reset)
app.command("verify-local")(verify_local)
app.command("verification-result")(verification_result)


@app.command("performance-compare")
def performance_compare(
    regression_id: str,
    baseline_run_id: str = typer.Option(..., "--baseline"),
    repository: str = typer.Option(..., "--repository"),
) -> None:
    """Compare existing performance runs. Does not submit tests or deploy code."""
    from .integrations import IntegrationClient

    try:
        report = IntegrationClient().performance_comparison(
            regression_id, baseline_run_id, repository
        )
        typer.echo(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
        gate = report["gate"]
    except (httpx.HTTPError, RuntimeError, ValueError, KeyError, TypeError) as exc:
        typer.echo(f"INCONCLUSIVE: {type(exc).__name__}", err=True)
        raise typer.Exit(2) from exc
    raise typer.Exit({"PASS": 0, "BLOCK": 1}.get(gate, 2))


@app.command("performance-lab")
def performance_lab(
    rounds: int = typer.Option(3, "--rounds", min=2, max=10),
    output_dir: Path = typer.Option(Path("testos-results"), "--output-dir"),
) -> None:
    """Compare two synthetic builds on loopback. A detected slowdown exits 1."""
    from uuid import uuid4

    from .performance_lab import run_lab

    folder = output_dir / ("orders-" + uuid4().hex)
    try:
        result = run_lab(folder, rounds)
    except (OSError, ValueError, ImportError, RuntimeError) as exc:
        typer.echo(f"INCONCLUSIVE: {exc}", err=True)
        raise typer.Exit(2) from exc
    typer.echo(
        json.dumps(
            {
                "gate": result["gate"],
                "regressions": result["regressions"],
                "warnings": result["warnings"],
                "report": str((folder / "report.html").resolve()),
            },
            ensure_ascii=False,
        )
    )
    raise typer.Exit({"PASS": 0, "BLOCK": 1, "INCONCLUSIVE": 2}[result["gate"]])


@app.command("benchmark")
def calibration(output: Path = Path("testos-results")) -> None:
    """Run the offline synthetic model comparison, not an Agent benchmark."""
    from .model_lab import save

    path = save(output)
    report = json.loads(path.read_text(encoding="utf8"))
    del report["rows"]
    typer.echo(json.dumps(report))
    typer.echo(str(path))


def _api_url() -> str:
    return os.getenv("TESTOS_API_URL", "http://localhost:8000").rstrip("/")


def _access_headers() -> dict[str, str]:
    token = os.getenv("TESTOS_ACCESS_TOKEN")
    if token:
        return {"Authorization": f"Bearer {token}"}
    if os.getenv("TESTOS_AUTH_MODE", "development") != "trusted_headers":
        return {}
    tenant_id = os.getenv("TESTOS_TENANT_ID")
    principal_id = os.getenv("TESTOS_PRINCIPAL_ID")
    roles = os.getenv("TESTOS_ROLES")
    if not tenant_id or not principal_id or not roles:
        raise typer.BadParameter(
            "trusted header mode requires TESTOS_TENANT_ID, TESTOS_PRINCIPAL_ID and TESTOS_ROLES"
        )
    return {
        "X-TestOS-Tenant-ID": tenant_id,
        "X-TestOS-Principal-ID": principal_id,
        "X-TestOS-Principal-Kind": os.getenv("TESTOS_PRINCIPAL_KIND", "HUMAN"),
        "X-TestOS-Roles": roles,
    }


@app.command()
def run(
    scenario_file: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    api: str = typer.Option(_api_url, "--api", help="TestOS API URL"),
    target_url: str | None = typer.Option(None, "--target-url", help="Override target URL"),
    idempotency_key: str | None = typer.Option(None, "--idempotency-key"),
) -> None:
    data = yaml.safe_load(scenario_file.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise typer.BadParameter("scenario file must contain a YAML object")
    if target_url:
        data["target_url"] = target_url

    headers = _access_headers()
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    with httpx.Client(timeout=30) as client:
        response = client.post(f"{api}/runs", json=data, headers=headers)
        response.raise_for_status()
        typer.echo(json.dumps(response.json(), indent=2, ensure_ascii=False))


@app.command()
def status(
    run_id: str = typer.Argument(...),
    api: str = typer.Option(_api_url, "--api", help="TestOS API URL"),
) -> None:
    with httpx.Client(timeout=30) as client:
        response = client.get(f"{api}/runs/{run_id}", headers=_access_headers())
        response.raise_for_status()
        typer.echo(json.dumps(response.json(), indent=2, ensure_ascii=False))


@app.command()
def report(
    run_id: str = typer.Argument(...),
    api: str = typer.Option(_api_url, "--api", help="TestOS API URL"),
) -> None:
    with httpx.Client(timeout=30) as client:
        response = client.get(f"{api}/runs/{run_id}/report", headers=_access_headers())
        response.raise_for_status()
        typer.echo(json.dumps(response.json(), indent=2, ensure_ascii=False))


@app.command()
def bootstrap_owner(
    email: str = typer.Option(..., "--email", envvar="TESTOS_BOOTSTRAP_EMAIL"),
    display_name: str = typer.Option(..., "--display-name", envvar="TESTOS_BOOTSTRAP_NAME"),
) -> None:
    """Create the first local owner in the default tenant (one-time setup)."""
    from testos_storage import bootstrap_owner as create_owner

    password = os.getenv("TESTOS_BOOTSTRAP_PASSWORD")
    if not password:
        raise typer.BadParameter("set TESTOS_BOOTSTRAP_PASSWORD before bootstrapping")
    try:
        user_id = create_owner(email, display_name, password)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    typer.echo(json.dumps({"user_id": user_id, "tenant_id": "default"}, indent=2))


@app.command()
def audit_verify(
    tenant_id: str = typer.Option("default", "--tenant-id", envvar="TESTOS_TENANT_ID"),
) -> None:
    """Recompute the tenant audit chain; suitable for an external scheduler."""
    from testos_storage import verify_audit_chain

    result = verify_audit_chain(tenant_id)
    typer.echo(json.dumps(result, indent=2, ensure_ascii=False))
    if not result["valid"]:
        raise typer.Exit(code=1)


@app.command()
def audit_anchor(
    tenant_id: str = typer.Option("default", "--tenant-id", envvar="TESTOS_TENANT_ID"),
    external_reference: str | None = typer.Option(None, "--external-reference"),
) -> None:
    from testos_storage import anchor_audit_head

    typer.echo(json.dumps(anchor_audit_head(tenant_id, external_reference), indent=2))


@app.command()
def faults(
    latency_ms: float = typer.Option(0.0, "--latency-ms"),
    error_rate: float = typer.Option(0.0, "--error-rate", min=0.0, max=1.0),
    error_status: int = typer.Option(500, "--error-status", min=400, max=599),
    target: str = typer.Option("http://127.0.0.1:9001", "--target"),
) -> None:
    payload = {
        "latency_ms": latency_ms,
        "error_rate": error_rate,
        "error_status": error_status,
        "empty_response": False,
    }
    with httpx.Client(timeout=30) as client:
        response = client.post(f"{target.rstrip('/')}/faults", json=payload)
        response.raise_for_status()
        typer.echo(json.dumps(response.json(), indent=2, ensure_ascii=False))


@app.command("gui-run")
def gui_run(
    scenario_file: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    allow_local_execution: bool = typer.Option(False, "--allow-local-execution"),
    evidence_dir: Annotated[Path, typer.Option("--evidence-dir")] = Path("artifacts"),
    timeout_seconds: float = typer.Option(300, "--timeout-seconds", min=1),
) -> None:
    """Execute a trusted local GUI scenario and retain step evidence and a report."""
    from testos_contracts import GuiScenario, Outcome

    from testos_cli.local_gui import run_gui

    if not allow_local_execution:
        raise typer.BadParameter("GUI execution requires --allow-local-execution")
    scenario = GuiScenario.model_validate(yaml.safe_load(scenario_file.read_text(encoding="utf-8")))
    result = asyncio.run(
        run_gui(
            scenario,
            scenario_dir=scenario_file.parent,
            evidence_dir=evidence_dir,
            timeout_seconds=timeout_seconds,
        )
    )
    typer.echo(result.model_dump_json(indent=2))
    if result.outcome != Outcome.PASS:
        raise typer.Exit(code=1)


@app.command("ci")
def ci_regression(
    regression_id: str = typer.Argument(...),
    request_id: str = typer.Option(..., "--request-id"),
    build_ref: str = typer.Option(..., "--build-ref"),
    commit_sha: str = typer.Option("", "--commit-sha"),
    confirm_data_effects: bool = typer.Option(False, "--confirm-data-effects"),
    timeout: float = typer.Option(600, "--timeout", min=1, max=7200),
    output_dir: Path = typer.Option(Path("testos-results"), "--output-dir"),
) -> None:
    """Submit an approved regression, await evidence, export JSON/JUnit and enforce its gate.

    Exit codes: 0=PASS, 1=BLOCK, 2=INCONCLUSIVE / timeout / request failure.
    """
    import time
    import xml.etree.ElementTree as ET

    from testos_cli.integrations import IntegrationClient

    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        client = IntegrationClient()
        submitted = client.submit(
            regression_id, request_id, build_ref, commit_sha, confirm_data_effects
        )
        run_id = submitted["run"]["id"]
        (output_dir / "submission.json").write_text(
            json.dumps(submitted, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        deadline = time.monotonic() + timeout
        while True:
            result = client.result(regression_id, run_id)
            state = result["report"]["run"]["execution_status"]
            if state not in {"PENDING", "RUNNING"}:
                break
            if time.monotonic() >= deadline:
                result["comparison"].update(
                    gate="INCONCLUSIVE", warnings=["client_wait_timeout_run_not_cancelled"]
                )
                break
            time.sleep(min(2, max(0.01, deadline - time.monotonic())))
        (output_dir / "result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        gate = result["comparison"]["gate"]
        suite = ET.Element(
            "testsuite",
            name="TestOS regression",
            tests="1",
            failures="1" if gate == "BLOCK" else "0",
            errors="1" if gate == "INCONCLUSIVE" else "0",
        )
        case = ET.SubElement(suite, "testcase", name=regression_id, classname="testos.regression")
        if gate != "PASS":
            ET.SubElement(
                case, "failure" if gate == "BLOCK" else "error", message=gate
            ).text = json.dumps(result["comparison"], ensure_ascii=False)
        ET.SubElement(
            case, "system-out"
        ).text = f"run_id={run_id}; build_ref={build_ref}; gate={gate}"
        ET.ElementTree(suite).write(
            output_dir / "junit.xml", encoding="utf-8", xml_declaration=True
        )
        typer.echo(json.dumps({"run_id": run_id, "gate": gate, "output_dir": str(output_dir)}))
    except (ValueError, RuntimeError, httpx.HTTPError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    raise typer.Exit({"PASS": 0, "BLOCK": 1}.get(gate, 2))


@app.command("impact-gate")
def impact_gate(repository: str, pr: int, expected_head: str) -> None:
    """Recalculate the live PR gate for a pinned revision using an authorized user session."""
    from urllib.parse import urlsplit

    url = _api_url().rstrip("/")
    token = os.getenv("TESTOS_ACCESS_TOKEN")
    try:
        parsed = urlsplit(url)
        if (
            not token
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or (
                parsed.scheme != "https"
                and not (
                    parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
                )
            )
        ):
            raise ValueError("Set TESTOS_ACCESS_TOKEN and a trusted TESTOS_API_URL")
        with httpx.Client(timeout=90, follow_redirects=False, trust_env=False) as client:
            response = client.post(
                url + "/change-impact",
                headers={"Authorization": "Bearer " + token},
                json={"repository": repository.lower(), "number": pr},
            )
            response.raise_for_status()
            report = response.json()
        if (
            report["head"] != expected_head.lower()
            or report["repository"] != repository.lower()
            or report["pull_number"] != pr
        ):
            raise ValueError("PR changed. Recheck the reviewed revision.")
        code = {"PASS": 0, "BLOCK": 1, "INCONCLUSIVE": 2}[report["gate"]]
    except (ValueError, KeyError, TypeError, httpx.HTTPError) as exc:
        typer.echo("Could not verify the pinned PR. " + str(exc), err=True)
        raise typer.Exit(2) from exc
    typer.echo(json.dumps(report, ensure_ascii=False))
    raise typer.Exit(code)


@app.command("test-strength")
def test_strength(source: Path, contract: Path) -> None:
    """Check an integer predicate and measure the supplied examples against operator mutants."""
    from testos_kernel.strength import Contract, strength

    try:
        report = strength(
            source.read_text(encoding="utf8"), Contract.model_validate_json(contract.read_bytes())
        )
    except (OSError, ValueError, SyntaxError, TypeError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    typer.echo(json.dumps(report, ensure_ascii=False))
    raise typer.Exit({"PASS": 0, "BLOCK": 1, "INCONCLUSIVE": 2}[report["gate"]])


@app.command("mcp")
def mcp_stdio(
    project: Path | None = typer.Option(
        None,
        "--project",
        exists=True,
        file_okay=False,
        help="Bind one trusted Git root for check status or an approved retest.",
    ),
    verification: str = typer.Option("", help="Expose one pinned local verification for review."),
    verification_sha: str = typer.Option("", "--verification-sha"),
    local_only: bool = typer.Option(
        False, "--local-only", help="Project counts, one source or one result. No execution tools."
    ),
    measurement: str = typer.Option(
        "",
        help="Use --local-only with source:SHA, load/series/ui/browser/setup/form:ID:SHA "
        "or session:TOUR:SHA:RUN:REPORT_SHA.",
    ),
    retest_grant: str = typer.Option("", help="Only expose one local result and its fixed retest."),
) -> None:
    """Expose scoped regression tools to external Agents over MCP stdio."""
    try:
        from testos_cli.mcp_server import run as serve

        serve(
            project=project,
            verification=verification,
            verification_sha=verification_sha,
            retest_grant=retest_grant,
            local_only=local_only,
            measurement=measurement,
        )
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    except ImportError as exc:
        raise typer.BadParameter("Install the testos-cli[mcp] optional dependency") from exc


if __name__ == "__main__":
    app()
