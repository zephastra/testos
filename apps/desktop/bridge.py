"""Offline TestOS desktop adapter. One typed JSON operation per process."""

import json
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from typing import Any

RESOURCES = Path(__file__).resolve().parent
BASE = RESOURCES.parent if RESOURCES.name=="resources" else RESOURCES
sys.path.insert(0, str(BASE / "modules"))
from testos_cli import desk_ai, project_engine, project_suite, runtime_review  # noqa:E402
from testos_cli.model_lab import fixture, implementation  # noqa:E402
from testos_cli.project_center import inspect, recent  # noqa:E402
from testos_cli.project_history import home  # noqa:E402
from testos_cli.project_scan import fingerprint, scan  # noqa:E402
from testos_cli.watch_repair import follow  # noqa:E402
from testos_kernel.machines import compare, validate  # noqa:E402

Record = dict[str, Any]


# Native self-checks keep evidence beside the unpacked executable. Deep
# installation paths can exceed MAX_PATH once plan and report IDs are added.
_SMOKE_DIR = BASE / "smoke-state"
_SMOKE = os.getenv("TESTOS_PROJECT_HOME") == str(_SMOKE_DIR)
if _SMOKE and os.name == "nt":
    folder = str(_SMOKE_DIR)
    if not folder.startswith("\\\\?\\"):
        if folder.startswith("\\\\"):
            folder = "UNC\\" + folder[2:]
        os.environ["TESTOS_PROJECT_HOME"] = "\\\\?\\" + folder


def history_file() -> Path:
    if _SMOKE:
        return _SMOKE_DIR / "history.db"
    return Path(os.getenv("LOCALAPPDATA", str(Path.home()))) / "TestOS" / "model-history.db"


def history(label: str = "", result: Record | None = None) -> list[Record]:
    path = history_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY, stamp TEXT, "
            "label TEXT, result TEXT)"
        )
        if result:
            db.execute(
                "INSERT INTO runs(stamp,label,result) VALUES(datetime('now','localtime'),?,?)",
                (label, json.dumps(result)),
            )
            db.commit()
        return [
            dict(time=t, label=name, result=json.loads(body))
            for t, name, body in db.execute(
                "SELECT stamp,label,result FROM runs ORDER BY id DESC LIMIT 60"
            )
        ]


def model(path: Path) -> Record:
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 500000:
        raise ValueError("请选择 500 KB 以内的 JSON 模型")
    return validate(json.loads(path.read_text(encoding="utf-8-sig")))


def evidence(root: Path, path: Path, report: Record) -> Record:
    view = {**report, "projectName": root.name, "path": str(path)}
    if path.parent.parent != home(root) / "suites":
        return view
    try:
        plan_file = path.parent / "plan.json"
        if plan_file.is_symlink():
            return view
        plan = json.loads(plan_file.read_text(encoding="utf8"))
        if (
            fingerprint(plan) == report["plan"] == path.parent.name
            and plan["project"] == fingerprint(str(root))
            and plan["snapshot"] == report["snapshot"]
        ):
            view["pinned"] = plan
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return view


def dispatch(req: Record) -> Any:
    op = req["op"]
    if op=="professional" and req.get("action")=="form_suggest":
        from testos_cli.form_suggest import AdviceError, AnonymousForm, suggest
        sys.path.insert(0,str(RESOURCES))
        import local_models

        folder=history_file().parent
        active=local_models.profiles({"op":"models"},folder)["active"]
        if not active:
            raise ValueError("请先在设置中添加默认模型")
        provider=local_models.profiles({"op":"assistant","id":active},folder)
        try:
            public_form=AnonymousForm.model_validate(req["form"])
            return suggest(public_form,provider,req.get("approved",""))
        except AdviceError as exc:
            return dict(status="INVALID", category=exc.category, execution="NOT_RUN")
    if op == "professional":
        if (BASE / "modules" / "browsers").is_dir():
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(BASE / "modules" / "browsers")
        from testos_cli.professional import dispatch as professional

        folder = history_file().parent
        if req.get("action") == "text_propose" or (
            req.get("action") in ("verify_preview", "verify_run")
            and str(req.get("ref", "")).startswith("text:")
        ):
            sys.path.insert(0, str(RESOURCES))
            import local_models

            active = local_models.profiles({"op": "models"}, folder)["active"]
            if not active:
                raise ValueError("请先在设置中添加默认模型")
            provider = local_models.profiles({"op": "assistant", "id": active}, folder)
            return professional(folder, req, provider)
        return professional(folder, req)
    if op in ("quick_preview", "quick_run"):
        from testos_cli.quick_performance import dispatch as measure
        return measure(history_file().parent, req)
    if op == "scan_status":
        from testos_cli.scan_session import poll
        return poll(history_file().parent, req["token"], req.get("stop") is True)
    if op == "workspace_ask":
        from testos_kernel.assistant import SYSTEM, parse_answer, prepare

        sys.path.insert(0, str(RESOURCES))
        import local_models

        folder = history_file().parent
        active = req.get("profile") or local_models.profiles({"op": "models"}, folder)["active"]
        if not active:
            raise ValueError("请先在设置中添加默认模型")
        model_config = local_models.profiles({"op": "assistant", "id": active}, folder)
        data = req.get("payload")
        if not isinstance(data, dict):
            raise ValueError("Invalid assistant request")
        preview = prepare(data, model_config, active)
        if req.get("digest") is None:
            return preview
        if preview["digest"] != req["digest"]:
            raise ValueError("内容或模型已改变，请重新确认")
        return parse_answer(local_models.chat(model_config, SYSTEM, data), data)
    if op == "agent_link":
        if str(req.get("action", "")).startswith("mcp_"):
            from testos_cli.client_manager import desktop

            return desktop(Path(req["root"]), req)
        from testos_cli.studio import agents

        return agents(Path(req["root"]), req)
    if op == "ui_tour":
        from testos_cli.ui_client import dispatch as ui_dispatch

        if str(req.get("action")).startswith("engine_"):
            from testos_cli.engine_store import packages

            return packages(history_file().parent / "engines" / "k6", req)

        if (BASE/"modules"/"browsers").is_dir():
            os.environ["PLAYWRIGHT_BROWSERS_PATH"]=str(BASE/"modules"/"browsers")
        if str(req.get("action")).startswith("job_"):
            from testos_cli.flow_worker import control as control_workflow

            return control_workflow(history_file().parent/"ui-runs", req, desktop=True)
        if req.get("action") == "browser_info":
            from testos_cli.studio import browser_info

            return browser_info()
        if req.get("action") == "driver_check":
            from testos_cli.studio import check_browser

            return check_browser()
        if req.get("action") in ("provider", "vision", "flow_provider", "flow_plan"):
            from testos_cli.ui_vision import vision
            sys.path.insert(0,str(RESOURCES))
            import local_models
            folder=history_file().parent
            active=req.get("profile") or local_models.profiles({"op":"models"},folder)["active"]
            provider=local_models.profiles({"op":"assistant","id":active},folder)
            return vision(folder/"ui-runs",req,provider)
        return ui_dispatch(history_file().parent/"ui-runs",req)
    if op in ("models", "probe", "assistant", "ai") and (op != "ai" or req.get("id")):
        sys.path.insert(0, str(RESOURCES))
        import local_models

        provider = local_models.profiles(req, history_file().parent)
        if op in ("models", "probe"):
            return provider
        if op == "assistant":
            task = req["task"]
            if task not in {"plan", "diagnose"}:
                raise ValueError("Unknown task")
            return local_models.generate(provider, task, req["payload"], req.get("digest"))
    if op in ("progress", "suite") and req.get("ticket"):
        import uuid

        log = history_file().parent / "activity" / (uuid.UUID(req["ticket"]).hex + ".json")
        if op == "progress":
            return json.loads(log.read_text(encoding="utf8")) if log.exists() else {}
        log.parent.mkdir(parents=True, exist_ok=True)
    if op == "cloud":
        sys.path.insert(0, str(RESOURCES))
        from cloud import cloud

        return cloud(req)
    if op == "startup":
        samples = {}
        if req["smoke"]:
            fixtures=Path(os.environ["TESTOS_SMOKE_FIXTURES"]).resolve(strict=True)
            samples=dict(projects=str(fixtures/"project-example"),probe=str(fixtures/"mutation-example"))
        return dict(
            recent=recent(),
            smoke=req["smoke"],
            testPort=os.getenv("TESTOS_SMOKE_PORT") if req["smoke"] else None,
            history=history()[:5],
            url=os.environ.get("TESTOS_API_URL", "http://localhost:8000"),
            **samples,
        )
    if op == "history":
        return history()
    if op == "compare":
        rule = validate(req["frozen"]) if "frozen" in req else model(Path(req["rule"]))
        result = compare(rule, model(Path(req["candidate"])))
        history("JSON", result)
        return {**result, "replay": {"frozen": rule, "candidate": str(req["candidate"])}}
    if op == "benchmark":
        from testos_cli.model_lab import save

        path = save(history_file().parent / "benchmarks")
        report = json.loads(path.read_text(encoding="utf8"))
        summary = {k: v for k, v in report.items() if k != "rows"}
        result = {"gate": "REVIEW_ONLY", "benchmark": summary, "path": str(path)}
        history("Benchmark", result)
        return result
    if op == "lab":
        kind = req["kind"]
        rule, versions, _ = fixture(kind)
        name = "late_dispatch" if kind == "refund" else "double_booking"
        control = bool(req.get("control"))
        result = compare(rule, implementation(kind) if control else versions[name])
        history(kind + (" · control" if control else " · candidate"), result)
        return result
    root = Path(req["root"]).resolve(strict=True)
    if op == "workflow_check":
        from testos_cli import project_checks
        check_plan, check_files = project_checks.prepare(root, req)
        if req.get("action") == "draft" and check_plan["method"] == "examples":
            sys.path.insert(0, str(RESOURCES))
            import local_models
            folder = history_file().parent
            active = local_models.profiles({"op":"models"}, folder)["active"]
            if not active:
                raise ValueError("请先在设置中配置默认模型，或手动补充样本")
            profile = local_models.profiles({"op":"assistant","id":active}, folder)
            return project_checks.model_draft(check_plan,
                lambda payload, digest: local_models.generate(profile,"cases",payload,digest),
                req.get("digest"))
        if check_plan["method"] == "examples" and not check_plan.get("cases"):
            raise ValueError("缺少待核对的样本")
        if req.get("action") == "preview":
            return {"key":fingerprint(check_plan)}
        if req.get("action") == "run":
            return project_checks.run(root,check_plan,check_files,req["approved"])
        raise ValueError("Unknown workflow operation")
    if op == "inspect":
        if not req.get("review") and all(
            (root / p).is_file() for p in ("rule.json", "candidate.json")
        ):
            return {
                "comparison": dispatch(
                    dict(op="compare", rule=root / "rule.json", candidate=root / "candidate.json")
                )
            }
        from testos_cli.scan_session import session
        with session(history_file().parent, req.get("scanId")) as tick:
            files: dict[str, bytes] = {}
            http: list[dict[str, str]] = []
            data = scan(root, inventory=files, progress=tick, http=http)
            if tick:
                tick("dependencies", len(files), data["skipped"])
            center = inspect(root, inventory=files, data=data, python=req.get("python") or None)
            if tick:
                tick("plan", len(files), data["skipped"])
            plan = project_engine.save_scan(root, data)
            center["exampleKey"] = plan.parent.name
            center["targets"] = desk_ai.candidates(data)
            center["mutation"] = data["mutation"]
            center["suitePlan"] = (
                project_suite.checked_suite(root, center["suite"]["id"])
                if center["suite"]["cases"]
                else None
            )
            center["examplePlan"] = json.loads(plan.read_text(encoding="utf8"))
            if req.get("review") is True:
                from testos_cli import project_checks
                from testos_cli.guided import Reads, review_files
                if tick:
                    tick("syntax", len(files), data["skipped"])
                center["workflowChecks"] = project_checks.describe(root, data, files)
                from testos_cli.api_inventory import routes
                center["workflowChecks"]["inventory"] = {**routes(files), "http": http}
                center["workflowChecks"]["projectKey"] = fingerprint(
                    [str(root.resolve()), data["snapshot"]]
                )
                from testos_cli.static_hints import advisory
                try:
                    center["workflowChecks"]["staticHints"] = advisory(
                        files, history_file().parent, tick
                    )
                except (sqlite3.Error, PermissionError):
                    center["workflowChecks"]["staticHints"] = None
                missing = data["missing_signals"][:20]
                reads = Reads(history_file().parent, {"review_files": lambda: review_files(files),
                    "discover_tests": lambda: {"missing": missing,
                        "tests":len(center["tests"]), "runnable":center["suite"]["test_files"],
                        "unmatchedNode":center["suite"]["unmatched_node"],
                        "frameworks":[t for t in center["tools"] if t in ("jest", "vitest")]}})
                center["review"] = {**reads.read("review_files"), **reads.read("discover_tests"),
                                    "audit":reads.id}
            return center
    if op == "static":
        data = scan(root)
        if not data["mutation"]:
            raise ValueError("未找到可分析的单参数整数断言")
        key = project_engine.save_scan(root, data, mutation=True).parent.name
        result, path = project_engine.run(root, key)
    elif op in ("suite", "examples", "watch", "extra"):
        if op == "examples" and "snapshot" in req and scan(root)["snapshot"] != req["snapshot"]:
            raise ValueError("项目已变化，请重新扫描")
        runner: Any = {
            "suite": project_suite.execute,
            "examples": project_engine.run,
            "watch": follow,
            "extra": runtime_review.run_runtime,
        }[op]
        if op == "suite" and req.get("ticket"):

            def publish(event: Record) -> None:
                tmp = log.with_suffix(".tmp")
                try:
                    tmp.write_text(json.dumps(event), encoding="utf8")
                    tmp.replace(log)
                except OSError:
                    pass

            try:
                result, path = project_suite.execute(root, req["key"], progress=publish)
            finally:
                try:
                    log.unlink(missing_ok=True)
                except OSError:
                    pass
        else:
            result, path = runner(root, req["key"])
    elif op == "ai":
        data = inspect(root)
        if data["snapshot"] != req["snapshot"]:
            raise ValueError("项目已变化，请刷新")
        target = req["target"]
        if target not in desk_ai.candidates(scan(root)):
            raise ValueError("该缺口已变化，请刷新项目")
        if req.get("id"):
            response = local_models.generate(
                provider,
                "cases",
                dict(requirement=req["text"], operator=target["operator"], probes=target["probes"]),
                req.get("digest"),
            )
        else:
            url = req["url"].strip()
            token = req["token"].strip()
            if url.rstrip("/") == os.getenv("TESTOS_API_URL", "http://localhost:8000").rstrip("/"):
                token = token or os.getenv("TESTOS_ACCESS_TOKEN", "")
            response = desk_ai.request(url, token, req["text"], target, req.get("digest"))
        if not req.get("digest"):
            return {
                k: response[k] for k in ("digest", "endpoint", "model", "payload") if k in response
            }
        draft, code = desk_ai.prepare(root, data, target, req["text"], response)
        return dict(
            key=draft.parent.name, code=code, plan=json.loads(draft.read_text(encoding="utf8"))
        )
    elif op == "report":
        path = Path(req["path"]).resolve(strict=True)
        if (
            not path.is_relative_to(home(root))
            or not path.name.startswith(("run-", "runtime-"))
            or path.suffix != ".json"
        ):
            raise ValueError("无效的证据路径")
        return evidence(root, path, json.loads(path.read_text(encoding="utf8")))
    else:
        raise ValueError("Unknown operation")
    history(
        root.name + " · " + op,
        dict(gate=result["gate"], counts=result["counts"], root=str(root), path=str(path)),
    )
    return evidence(root, path, result)


if __name__ == "__main__":
    try:
        output = {"data": dispatch(json.load(sys.stdin))}
    except Exception as error:
        output = {
            "error": str(error)[:250]
            if type(error) is ValueError
            else "操作未完成 · " + type(error).__name__
        }
    print(json.dumps(output, ensure_ascii=False))
