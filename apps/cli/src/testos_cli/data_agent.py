"""Show verified failures and explicitly released source files. Accept inert proposals only."""

import difflib
import json
from pathlib import Path
from typing import Annotated, Any

import typer

from .agent_profiles import profiles
from .data_check import sample, verified
from .data_job import Job, digest
from .guided import Reads
from .local_retest import read, write
from .project_scan import fingerprint as sha

Row = dict[str, Any]


def packet(project: Path, folder: Path, pin: str, share: list[str]) -> Row:
    record = verified(folder, pin)
    report = read(folder / "receipt.json")
    if (
        report["gate"] != "BLOCK"
        or sha(report) != pin
        or record["project"] != sha(str(project.resolve()))
        or record["criteria"]["mode"] != "job"
    ):
        raise ValueError("Expected an original job failure")
    facts = report["facts"]
    if facts["job"]["cleanup"] != "VERIFIED" or facts["job"].get("sources_unchanged") is not True:
        raise ValueError("Missing recovery or source evidence")
    job = Job.model_validate(record["source_files"]["job"])
    if (
        not 1 <= len(share) <= 12
        or len(set(share)) != len(share)
        or not set(share) <= set(job.sources)
    ):
        raise ValueError("Share only reviewed source files")
    code = {}
    size = 0
    for name in share:
        data = sample(project / "app", name)
        size += len(data)
        if digest(data) != record["subject"][name] or size > 32768 or b"\x00" in data:
            raise ValueError("Review the public source selection")
        code[name] = data.decode("utf-8")
    # Never include input samples, raw CSV, absolute paths, image or connection settings.
    view = dict(
        receipt=pin,
        gate=report["gate"],
        exit=facts["job"]["exit"],
        difference=facts.get("difference"),
        checks=facts.get("checks", []),
        sources=code,
    )
    return dict(offer=sha(view), **view)


def edited(sources: dict[str, str], changes: list[dict[str, str]]) -> dict[str, str]:
    """Resolve exact, non-overlapping replacements against the original text, never paths."""
    if not 1 <= len(changes) <= 8:
        raise ValueError("Review the number of edits")
    spans: dict[str, list[tuple[int, int, str]]] = {}
    for edit in changes:
        if set(edit) != {"source", "old", "new"}:
            raise ValueError("Expected source, old, new")
        name, old, new = edit["source"], edit["old"], edit["new"]
        if (
            name not in sources
            or not old
            or old == new
            or max(len(old), len(new)) > 4096
            or "\x00" in new
        ):
            raise ValueError("Invalid proposal")
        text = sources[name]
        start = text.find(old)
        if start < 0 or start != text.rfind(old):
            raise ValueError("Expected one exact match")
        spans.setdefault(name, []).append((start, start + len(old), new))
    result = {}
    for name, ranges in spans.items():
        text = sources[name]
        last = len(text)
        for start, end, replacement in sorted(ranges, reverse=True):
            if end > last:
                raise ValueError("Overlapping edits")
            text = text[:start] + replacement + text[end:]
            last = start
        if text == sources[name]:
            raise ValueError("Unchanged source")
        result[name] = text
    return result


def render_patch(view: Row, draft: Row, pin: str) -> bytes:
    if sha(draft) != pin or draft["offer"] != view["offer"]:
        raise ValueError("Changed proposal")
    changes = edited(view["sources"], draft["edits"])
    patch = []
    for name, after in changes.items():
        before = view["sources"][name]
        for line in difflib.unified_diff(
            before.splitlines(keepends=True),
            after.splitlines(keepends=True),
            fromfile="a/" + name,
            tofile="b/" + name,
        ):
            patch.append(line)
            if not line.endswith("\n"):
                patch.append("\n\\ No newline at end of file\n")
    return "".join(patch).encode()


def serve_repair(root: Path, view: Row) -> None:
    from mcp.server.fastmcp import FastMCP

    server = FastMCP("TestOS")
    draft: Row = {}

    def stage() -> Row:
        write(root / "proposal.json", draft)
        return dict(status="DRAFT", digest=sha(draft), executed=False)

    reads = Reads(root, {"inspect_data_failure": lambda: view, "propose_data_fix": stage})
    write(root / "audit.json", dict(audit_id=reads.id))

    @server.tool()
    def inspect_data_failure() -> Row:
        """Read one verified failure and the owner's explicitly reviewed public source subset."""
        if reads.trace:
            return dict(status="NOT_RUN")
        return reads.read("inspect_data_failure")

    @server.tool()
    def propose_data_fix(offer: str, edits: list[dict[str, str]]) -> Row:
        """Submit a draft only. Each edit needs source, old and new. Use unique original text."""
        if reads.trace != ["inspect_data_failure"] or offer != view["offer"]:
            return dict(status="NOT_RUN")
        try:
            edited(view["sources"], edits)
        except ValueError:
            return dict(status="INVALID")
        draft.update(offer=offer, edits=edits)
        return reads.read("propose_data_fix")

    server.run(transport="stdio")


def data_agent(
    project: Path,
    folder: Path,
    pin: str,
    session: Path,
    share: Annotated[list[str], typer.Option("--share")],
    offer: str | None = None,
    patch: str | None = None,
    clients: Path | None = None,
) -> None:
    """Review a public failure packet, then serve exactly that packet over MCP stdio."""
    try:
        view = packet(project.absolute(), folder.absolute(), pin, share)
        session = session.absolute()
        if session.resolve() != session:
            raise ValueError("Local directory required")
        if clients is not None:
            if not offer or offer != view["offer"] or patch is not None or session.exists():
                raise ValueError("Review the exact offer first")
            clients = clients.absolute()
            if clients.resolve() != clients or clients == session:
                raise ValueError("Use separate fresh directories")
            clients.mkdir(mode=0o700)
            profiles(
                clients,
                [
                    "data-agent",
                    str(project.absolute()),
                    str(folder.absolute()),
                    pin,
                    str(session),
                    *(arg for name in share for arg in ("--share", name)),
                    "--offer",
                    offer,
                ],
            )
            typer.echo(json.dumps(dict(status="CONFIGURED", executed=False)))
            return
        if patch is not None:
            if offer is not None:
                raise ValueError("Choose one operation")
            payload = render_patch(view, read(session / "proposal.json"), patch)
            with (session / "candidate.patch").open("xb") as output:
                output.write(payload)
            typer.echo(json.dumps(dict(status="DRAFT", sha256=digest(payload), executed=False)))
            return
        if offer is None:
            typer.echo(json.dumps(view))
            return
        if view["offer"] != offer:
            raise ValueError("Changed offer")
        session.mkdir()
        serve_repair(session, view)
    except ImportError as exc:
        raise typer.BadParameter("Install testos-cli[mcp]") from exc
    except (ValueError, KeyError, TypeError, OSError, RecursionError) as exc:
        raise typer.BadParameter(
            "Review the failure pin, public selection and fresh session"
        ) from exc
