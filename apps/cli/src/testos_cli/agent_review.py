"""Operator handoff. An audited suggestion has no execution authority."""

from __future__ import annotations

import csv
import json
import os
import re
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

import typer

from . import agent_kit, agent_proposal, connection
from .local_retest import read, write
from .project_history import publish_pointer
from .project_scan import fingerprint

Row = dict[str, Any]


def context(link: connection.Connection) -> list[str | None]:
    current = link.active()
    return [link.pin, current.grant if current else None]


def remember(link: connection.Connection, tool: str, args: Row, result: Row, audit: Path) -> None:
    """After a successful tool audit, record only bounded choices and their digest."""
    delivery = args.get("objective") == "delivery_sources"
    if delivery and result.get("status") != "CONFIG_PREVIEW":
        (link.root / "delivery-suggestion.json").unlink(missing_ok=True)
        return
    if tool not in {"propose_test_plan", "propose_retest"}:
        return
    if tool == "propose_retest" and "original" not in result:
        return
    if "recipe" in args and result.get("status") != "DRAFT":
        # Invalidate an earlier pending suggestion without persisting rejected input.
        args = {}
    temp = link.root / (uuid4().hex + ".tmp")
    write(
        temp,
        dict(
            tool=tool,
            args=args,
            reply=fingerprint(result),
            created=int(time.time()),
            binding=context(link),
            audit=str(audit.relative_to(link.root)),
        ),
    )
    publish_pointer(
        temp, link.root / ("delivery-suggestion.json" if delivery else "suggestion.json")
    )


def current_request(link: connection.Connection, *, delivery: bool = False) -> tuple[Row, Row, Row]:
    from testos_policy.tools import tool_result_digest

    file = link.root / ("delivery-suggestion.json" if delivery else "suggestion.json")
    if not delivery and not file.exists():
        raise typer.BadParameter("还没有待审核建议。请让助手先提出测试计划或申请复测。")
    item = read(file)
    if (item["args"].get("objective") == "delivery_sources") != delivery:
        raise ValueError("Mismatched suggestion type")
    if (
        item["binding"] != context(link)
        or not 0 <= time.time() - item["created"] <= 1800
        or not re.fullmatch(
            r"agent-audit/[0-9a-f]{32}/[0-9a-f]{32}\.json", Path(item["audit"]).as_posix()
        )
    ):
        raise ValueError("Stale suggestion")
    plan: Row
    from .guided import audit_path

    record = read(audit_path(link.root / item["audit"]))["record"]
    if item["tool"] == "propose_retest" and (
        item["args"] == {}
        or (
            set(item["args"]) == {"include_result"} and type(item["args"]["include_result"]) is bool
        )
    ):
        reply, plan = link.propose_retest(**item["args"]), {}
    elif item["tool"] == "propose_test_plan":
        reply, plan = agent_proposal.selection(link, **item["args"])
    else:
        raise ValueError("Unknown suggestion")
    if (
        record["status"] != "SUCCEEDED"
        or record["tool_name"] != item["tool"]
        or record["result_digest"] != tool_result_digest(reply)
        or fingerprint(reply) != item["reply"]
    ):
        raise ValueError("Request or scope changed")
    return item, reply, plan


def complete(link: connection.Connection, request: Row, reply: Row) -> Row:
    objective = reply["objective"]
    if "loopback_origin" in reply["missing"] and objective in {
        "flow",
        "journey",
        "contract",
        "sequence",
        "discover",
        "expand",
        "interact",
    }:
        from .quick_performance import local_path

        origin = typer.prompt("绑定到本连接的本机服务地址（不含路径）", type=str)
        local_path(origin)
        if "/" in origin.removeprefix("http://"):
            raise ValueError("Use a public loopback origin")
        typer.confirm(f"将 {origin} 设为本机目标？不会授权执行", default=False, abort=True)
        write(link.root / "target.json", dict(connection=link.pin, origin=origin))
        typer.echo("已绑定本机目标，请让助手重新提出计划。")
        raise typer.Exit()
    if objective == "journey":
        from .journey import complete as complete_journey

        return complete_journey(
            link, reply, request["args"].get("recipe"), request["args"].get("asset")
        )
    if objective == "contract":
        raise ValueError("Complete the local rule proposal first")
    if objective == "examples":
        from .example_plan import complete as complete_examples

        return complete_examples(link.project, reply)
    if objective in ("queue", "eventual"):
        typer.echo("请先配置本机只读观察，运行 testos setup-redis 后重新提出建议。")
        raise typer.Exit(1)
    if objective in ("flow", "sequence"):
        from .flow_draft import complete_flow

        return complete_flow(link, request["args"])
    if objective in ("auto", "expand", "interact", "regression", "discover"):
        raise ValueError("Choose a specific observed option first")
    opts: Row = {}
    for name in reply["missing"]:
        if name in {"users", "seconds"}:
            opts[name] = typer.prompt(name, type=int)
        elif name in {"reference", "candidate", "key"}:
            opts[name] = typer.prompt(name, type=str)
        elif name == "loopback_origin":
            opts["origin"] = typer.prompt("已授权的本机地址", type=str)
        elif name == "public_response_marker":
            opts["marker"] = typer.prompt("公开响应标识", type=str)
        elif name in {"registered_form_reference", "registered_verification_reference"}:
            opts["ref"] = typer.prompt("已登记的计划引用", type=str)
        else:
            raise ValueError("Supply prerequisites first")
    if objective in {"load", "soak"}:
        opts["page"] = typer.prompt("仅限已获准负载测试的本机路径", type=str)
        threshold = typer.prompt("P95 上限（毫秒），0 仅观测", default=0)
        opts["p95_ms"] = threshold or None
    plan: Row = {}
    agent_proposal.propose(link.project, objective, reply.get("selected_get"), preview=plan, **opts)
    if not plan:
        raise ValueError("Incomplete scope")
    return plan


def show_scope(review: Row, details: bool) -> None:
    spec = review.get("spec", {})
    flow = spec.get("flow") or spec.get("sequence")
    typer.echo("\n本次执行范围")
    if review.get("format") == "check-pack/1":
        typer.echo("本机核验选中记录。请确认独立基准、观测来源和未选项，不推断其他范围。")
        for rule in review["criteria"]["rules"]:
            i = rule["index"]
            if rule["method"] in ("route_trace", "mujoco_trace", "sweep_trace"):
                typer.echo("仅在本机运行 MuJoCo，不连接设备。")
            if rule["method"] == "outage_trace":
                typer.echo("仅对本机临时工作线程注入中断、应答丢失或延迟，核对临时 SQLite 后清理。")
            if rule["method"] == "recovery_trace":
                typer.echo("仅在临时 SQLite 副本模拟断连和重试，结束后清理。")
            typer.echo(
                f"#{i} · observation-{i}.json · "
                + json.dumps(review["review"]["checks"][i - 1], ensure_ascii=False)
            )
        selected = review["criteria"]["plan"]["operations"]
        omitted = [i for i in range(1, len(review["review"]["checks"]) + 1) if i not in selected]
        typer.echo(f"本次不核验 {omitted}")
    elif review.get("format") == "trace-check/1":
        if review["criteria"]["plan"]["kind"] == "outage":
            typer.echo("仅对本机临时工作线程注入中断、应答丢失或延迟，核对临时 SQLite 后清理。")
        elif review["criteria"]["plan"]["kind"] == "recovery":
            typer.echo("仅在临时 SQLite 副本模拟断连和重试，结束后清理。")
        elif review["criteria"]["plan"]["kind"] in ("mujoco", "sweep", "route"):
            typer.echo("仅在本机 MuJoCo 物理仿真中重复两次，不会连接设备。")
        else:
            typer.echo(
                "仅比较本机文件。请核对独立基准、候选记录与阈值。不会连接设备或调用外部接口。"
            )
        typer.echo(json.dumps(review["criteria"], ensure_ascii=False, indent=2))
    elif contract := spec.get("contract"):
        typer.echo("请独立确认原始需求和预期。仅核对下列范围，不能证明整个项目正确。")
        typer.echo(json.dumps(contract, ensure_ascii=False, indent=2))
        if contract["check"]["kind"] == "count":
            from . import monitors

            monitor = monitors.configured(Path(review["project"]), "mongodb")
            if (
                fingerprint(monitor.model_dump())
                != review["pins"]["contract"]["monitor"]["profile"]
            ):
                raise ValueError("Changed database observation")
            typer.echo("仅限无副作用的本机 GET 和 MongoDB 顺序计数，需使用静止的隔离副本。")
            typer.echo(monitor.model_dump_json())
            typer.echo(json.dumps(review["pins"]["contract"]["api"]["spec"], ensure_ascii=False))
        else:
            typer.echo("仅解释受限表达式，不导入项目。")
            typer.echo(json.dumps(review["pins"]["contract"]["target"], ensure_ascii=False))
    elif mode := spec.get("monitor"):
        from . import monitors

        cfg_monitor = monitors.configured(Path(review["project"]), mode)
        if fingerprint(cfg_monitor.model_dump()) != review["pins"][mode]["profile"]:
            raise ValueError("Monitor changed")
        typer.echo("仅限本次本机观察。请核对目标、隔离环境及独立预期。")
        if isinstance(cfg_monitor, monitors.GrpcProfile):
            typer.echo("本机 RPC 调用一次。请确认方法只读、仅含公开合成数据，不自动复位。")
        if isinstance(cfg_monitor, monitors.SocketProfile):
            typer.echo(
                f"最多连接 {cfg_monitor.connections} 次，"
                f"每次读取 {cfg_monitor.messages_per_connection} 条，合计限 4 秒和 64 KiB。"
            )
        typer.echo(cfg_monitor.model_dump_json(exclude_none=True))
    elif mode := spec.get("broker"):
        from . import brokers

        cfg_broker = brokers.configured(Path(review["project"]), mode)
        if fingerprint(cfg_broker.model_dump()) != review["pins"][mode]["profile"]:
            raise ValueError("Changed broker")
        typer.echo("本机只读观测，仅核对计数或偏移量。")
        typer.echo(
            json.dumps(cfg_broker.model_dump(exclude_none=True, exclude={"user", "password_file"}))
        )
    elif mode := spec.get("observation"):
        from .async_observation import configured

        cfg = configured(Path(review["project"]), mode)
        if fingerprint(cfg.model_dump()) != review["pins"][mode]["profile"]:
            raise ValueError("Observation changed")
        typer.echo(
            f"只读 Redis 127.0.0.1:{cfg.port} · {cfg.key} · 最多 50 次 · {cfg.deadline_ms} ms"
        )
        typer.echo(
            json.dumps(cfg.model_dump(exclude={"user", "password_file"}), ensure_ascii=False)
        )
        typer.echo("仅观察。请在首次采样后由独立程序写入合成数据，重测前还原起点。")
    elif flow:
        basis = spec.get("journey")
        if basis:
            writes = sum(step["method"] != "GET" for step in flow["steps"])
            requests = sum(
                step.get("workers", 1) for step in flow["steps"] if step["method"] != "GET"
            )
            checks = sum(len(step["effects"]) for step in flow["steps"])
            if requests > writes:
                typer.echo(f"并发重复写入 · 总计 {requests} 个写请求，逐步核对净变化和冲突数")
            typer.echo(
                f"审核摘要 · {len(flow['steps'])} 步 · {writes} 个写步骤 · {checks} 项数据变化"
            )
            typer.echo(f"独立需求  {basis['document']} · 第 {basis['line']} 行")
            typer.echo(basis["quote"])
            if basis["sources"]:
                typer.echo("回归关联文件  " + ", ".join(basis["sources"]))
            if linked := review["pins"]["journey"].get("correlation"):
                from .correlation import configs

                index = linked["step"]
                rule = basis["steps"][index - 1]["correlate"]
                if linked.get("stable_ms"):
                    typer.echo(f"批次关闭后继续核对 {linked['stable_ms']} ms，仍受原采样和时限约束")
                typer.echo(f"第 {index} 步 · 关联响应与数据库 {rule}")
                for cfg in configs(Path(review["project"]), linked["profiles"]).values():
                    typer.echo(
                        "只读 Redis 127.0.0.1 "
                        + cfg.model_dump_json(exclude={"user", "password_file"})
                    )
                typer.echo(
                    "独占合成批次，到结束标记核对回执和缓存。最多 50 轮，另核对起点和恢复。"
                    "单列主键与回执编号必须一致，漏发、重复、多余、失败或确认超时均拦截。"
                    "从发起步骤计时。服务须清理外部状态，否则暂停复测。"
                )
            for mode, frozen in review["pins"]["journey"]["observations"].items():
                from . import monitors

                profile = monitors.configured(Path(review["project"]), mode)
                if fingerprint(profile.model_dump()) != frozen["profile"]:
                    raise ValueError("Changed observer")
                typer.echo("附加只读检查（不自动恢复外部状态）  " + profile.model_dump_json())
        pin = review["pins"]["flow"]
        typer.echo(f"服务  {flow['origin']}")
        if flow.get("observer"):
            typer.echo(f"只读核对  {pin['working']} · {pin['columns']}")
            typer.echo("仅核对指定列，数据库不自动还原。请确保仅使用可恢复副本。")
        else:
            typer.echo(f"仅恢复  {pin['working']}")
        if spec.get("sequence"):
            typer.echo(f"最多 {pin['requests']} 次请求，按步骤核对最终变化")
        typer.echo("监测文件  " + (flow.get("watch") or "未启用") + "  ·  不自动恢复文件")
        for i, step in enumerate(flow["steps"], 1):
            check = step["check"]
            typer.echo(f"{i}  {step['method']} {check['path']}  →  {check['status']}")
            if basis and (observer := basis["steps"][i - 1]["observe"]):
                typer.echo(f"   步骤后独立核对  {observer}")
            if step.get("workers", 1) > 1:
                typer.echo(
                    f"   同时发出 {step['workers']} 次，预期 {step['conflicts']} 次 HTTP 409"
                )
            if step.get("source"):
                typer.echo(f"   使用步骤 {step['source']} 的结果")
            typer.echo("   参数  " + json.dumps(step["body"], ensure_ascii=False))
            typer.echo(
                "   核对  "
                + json.dumps(
                    {k: v for k, v in check.items() if v and k not in {"path", "status"}},
                    ensure_ascii=False,
                )
            )
            typer.echo(
                "   数据  " + json.dumps(step["effects"], ensure_ascii=False)
                if step["effects"]
                else "   数据必须保持不变"
            )
        typer.echo("请确认这是使用上述副本、无外部写入的隔离服务。")
    else:
        typer.echo(json.dumps(spec or review, ensure_ascii=False, indent=2))
    if (details or spec.get("project") or spec.get("form") or spec.get("verification")) and spec:
        typer.echo(json.dumps(review, ensure_ascii=False, indent=2))
    if review.get("parent"):
        typer.echo("复测凭据  " + review["parent"])
    typer.echo("计划指纹  " + review["digest"])


def review_next(
    connection_path: Path | None = typer.Option(None, "--connection"),
    details: bool = False,
    project: Path | None = None,
    run: bool = False,
    resume: bool = False,
) -> None:
    """Review the latest request. --run consumes only the grant issued here."""
    try:
        if resume:
            from .assist import discover

            project = discover((project or Path.cwd()).resolve(strict=True))
        link = connection.selected(connection_path, project)
        item, reply, plan = current_request(link)
        typer.echo(f"项目  {link.project}")
        typer.echo("建议  " + reply.get("objective", "复测原计划"))
        if reply.get("missing"):
            typer.echo("待补充  " + ", ".join(reply["missing"]))
        if reply.get("omitted"):
            typer.echo(f"未纳入本次范围  {reply['omitted']}")
        if details:
            typer.echo(json.dumps(reply, indent=2, ensure_ascii=False))
        source = None
        retry = item["tool"] == "propose_retest"
        path = None
        if retry:
            if reply["state"] != "NEEDS_APPROVAL" or "original" not in reply:
                raise ValueError("Resolve recovery first")
        elif reply["objective"] == "reuse":
            from .agent_guide import reuse

            _, source = reuse(link, reply["asset"])
            retry = True
        elif reply["objective"] == "regression":
            from .agent_memory import review

            _, assets = review(link)
            source = assets[reply["asset"]]
            retry = True
        else:
            if not plan and reply["objective"] in {
                "trace",
                "pack",
                "changes",
                "requirement",
                "rabbitmq",
                "kafka",
                "websocket",
                "grpc",
                "mongodb",
                "docker",
            }:
                raise ValueError("Resolve local project scope first")
            if not plan:
                plan = complete(link, item, reply)
            if not plan.get("flow") and not plan.get("sequence"):
                typer.echo(json.dumps(plan, indent=2, ensure_ascii=False))
            path = link.project / ("testos-" + fingerprint(plan) + ".json")
        if current_request(link)[0] != item:
            raise ValueError("Suggestion changed")
        if path is not None:
            if not os.path.lexists(path):
                typer.confirm("保存这份版本计划并进入授权预览？", default=False, abort=True)
                write(path, plan)
            if path.resolve(strict=True) != path or fingerprint(read(path)) != fingerprint(plan):
                raise ValueError("Plan changed")
        preview = connection.publish(link, path, retry, None, False, source=source)
        verification = preview["verification"]
        from .monitors import is_monitor

        if (
            not retry
            and (
                reply["objective"] in ("eventual", "queue", "rabbitmq", "kafka")
                or is_monitor(reply["objective"])
            )
            and verification["pins"][reply["objective"]] != reply["scope"]
        ):
            raise ValueError("Proposed observation changed")
        if not retry and reply["objective"] in ("changes", "requirement"):
            if verification["subject"]["suite"] != reply["scope"]:
                raise ValueError("Changed test selection")
        if (
            not retry
            and reply["objective"] in {"trace", "pack"}
            and verification["digest"] != reply["scope"]
        ):
            raise ValueError("Trace changed")
        if not retry and reply["objective"] == "contract":
            if (
                fingerprint(
                    [plan, verification["pins"]["contract"], verification["subject"]["contract"]]
                )
                != reply["scope"]
            ):
                raise ValueError("Contract scope changed")
        if not retry and reply["objective"] == "examples":
            if (
                fingerprint(
                    [
                        {
                            k: v
                            for k, v in plan["examples"].items()
                            if k not in ("basis", "samples")
                        },
                        verification["subject"]["examples"]["source_sha"],
                    ]
                )
                != reply["selected"]["revision"]
            ):
                raise ValueError("Target changed")
        show_scope(verification, details)
        if verification.get("spec", {}).get("journey") and not retry:
            typer.confirm(
                "已核实独立需求、允许的操作和数据变化，确认服务仅写入上述测试副本？",
                default=False,
                abort=True,
            )
        if verification.get("spec", {}).get("contract") and not retry:
            typer.confirm("已对照独立需求核实上述规则和全部样本预期？", default=False, abort=True)
        typer.echo("助手可读取检查状态、差异位置和凭据摘要。")
        question = "按以上范围批准并立即执行一次？" if run else "仅批准本次执行，十分钟内有效？"
        typer.confirm(question, default=False, abort=True)
        if current_request(link)[0] != item or (
            path and fingerprint(read(path)) != fingerprint(plan)
        ):
            raise ValueError("Proposal changed during review")
        grant = connection.publish(
            link, path, retry, preview["approval_digest"], False, source=source
        )
        if run:
            current = link.active()
            if (
                current is None
                or current.root != Path(grant["evidence"])
                or current.ticket["plan_pin"] != verification["digest"]
                or current.inspect()["state"] != "AVAILABLE"
            ):
                raise ValueError("The reviewed grant is no longer available")
            result = current.run(require_fresh=True)
            if result["state"] != "COMPLETED" or not result.get("receipt"):
                raise ValueError("Missing result")
            typer.echo(json.dumps(link.feedback(current, result)))
            if result["gate"] != "PASS":
                raise typer.Exit(1 if result["gate"] == "BLOCK" else 2)
            return
        typer.echo("已批准一次。请让助手重新检查授权并运行测试。")
    except (typer.Exit, typer.BadParameter):
        raise
    except (*agent_kit.ERRORS, csv.Error) as exc:
        raise typer.BadParameter(
            "请核对上方所缺条件、未完成的授权及原始证据。若建议已过期或范围变化，请让助手重新提出建议。"
        ) from exc
