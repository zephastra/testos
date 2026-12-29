"""Conservative local dependency hints. Never import a project to discover edges."""

import ast
import hashlib
import os
import posixpath
import re
import shutil
import subprocess
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from .project_scan import DOC, LANG, MODULES, PRIVATE, SKIP

Record = dict[str, Any]
WEB = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts")
IMPORT = re.compile(r"""(?:\bfrom\s*|\bimport\s*|\brequire\s*\(\s*)['"](\.[^'"]+)['"]""")


def dependencies(files: dict[str, bytes]) -> tuple[dict[str, list[str]], set[str]]:
    modules: dict[str, set[str]] = defaultdict(set)
    for path in files:
        if path.endswith(".py"):
            stem = path[:-3].removesuffix("/__init__")
            for base in {stem, stem.split("/src/")[-1].removeprefix("src/")}:
                modules[base.replace("/", ".")].add(path)
    edges = {}
    uncertain = set()
    for path, raw in files.items():
        refs: set[str] = set()
        text = raw.decode("utf-8-sig")
        if path.endswith(".py"):
            try:
                tree = ast.parse(text)
            except (ValueError, SyntaxError, RecursionError):
                uncertain.add(path)
                continue
            if re.search(r"\b(__import__|import_module)\s*\(", text):
                uncertain.add(path)
            names: set[str] = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names.update(a.name for a in node.names)
                if isinstance(node, ast.ImportFrom):
                    parts = path.split("/")[: -node.level] if node.level else []
                    name = ".".join([*parts, *([node.module] if node.module else [])])
                    names.add(name)
                    names.update(f"{name}.{a.name}" for a in node.names)
                    if (
                        node.level
                        and not modules.get(name)
                        and not any(modules.get(f"{name}.{a.name}") for a in node.names)
                    ):
                        uncertain.add(path)
            for name in names:
                while name:
                    candidates = modules.get(name, set())
                    if len(candidates) > 1:
                        uncertain.add(path)
                    refs.update(candidates)
                    name = name.rpartition(".")[0]
        elif path.endswith(WEB):
            if re.search(
                r"\bimport\s*\(|\brequire\s*\(\s*[^'\"\s]|(?:from|import)\s*['\"]@/", text
            ):
                uncertain.add(path)
            for target in IMPORT.findall(text):
                stem = posixpath.normpath(posixpath.join(posixpath.dirname(path), target))
                candidates = {
                    stem,
                    *(stem + ext for ext in WEB),
                    *(stem + "/index" + ext for ext in WEB),
                }
                if stem.endswith(".js"):
                    candidates.update({stem[:-3] + ".ts", stem[:-3] + ".tsx"})
                matches = {candidate for candidate in candidates if candidate in files}
                if len(matches) != 1:
                    uncertain.add(path)
                refs.update(matches)
        else:
            continue
        edges[path] = sorted(refs - {path})
    return edges, uncertain


def changes(root: Path, files: dict[str, bytes], base: str) -> tuple[str, list[str], bool]:
    if not (root / ".git").exists() and not re.fullmatch("[0-9a-f]{40}(?:[0-9a-f]{24})?", base):
        return "", [], True
    exe = shutil.which("git")
    if not exe:
        return "", [], True

    def git(*args: str) -> str:
        return subprocess.run(
            [exe, "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", str(root), *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=12,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            env={**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0"},
        ).stdout.decode("utf8")

    try:
        commit = git("rev-parse", "--verify", "--end-of-options", base + "^{commit}").strip()
        entries = git("ls-tree", "-r", "-z", commit, "--", ".").split("\0")
        paths = set(files)
        for entry in entries:
            if not entry:
                continue
            meta, name = entry.split("\t", 1)
            if name not in files:
                parts = Path(name).parts
                if not any(x.startswith(".") or x.lower() in SKIP for x in parts) and (
                    Path(name).suffix.lower() in LANG
                    or Path(name).suffix.lower() in DOC
                    or Path(name).name in MODULES
                ):
                    paths.add(name)
                continue
            oid = meta.split()[-1]
            raw = files[name]
            for content in (raw, raw.replace(b"\r\n", b"\n")):
                digest = hashlib.new("sha1" if len(oid) == 40 else "sha256", usedforsecurity=False)
                digest.update(f"blob {len(content)}\0".encode() + content)
                if digest.hexdigest() == oid:
                    paths.discard(name)
                    break
        safe = {
            p
            for p in paths
            if not PRIVATE.search(p) and not any(x.startswith(".") for x in p.split("/"))
        }
        return commit, sorted(safe), not paths.issubset(files)
    except (ValueError, OSError, subprocess.SubprocessError):
        return "", [], True


def select(
    data: Record,
    edges: dict[str, list[str]],
    unknown: set[str],
    revision: str,
    changed: list[str],
    missing: bool,
) -> Record:
    reasons = []
    if not revision:
        reasons.append("没有可用 Git 基线")
    elif not changed:
        reasons.append("没有可定位的文件变更")
    if missing and revision:
        reasons.append("存在删除或未扫描的变更")
    if data["truncated"] or data["skipped"]:
        reasons.append("扫描不完整")
    if unknown:
        reasons.append("存在动态或未解析依赖")
    users: dict[str, list[str]] = defaultdict(list)
    for importer, refs in edges.items():
        for ref in refs:
            users[ref].append(importer)
    tests = set(data["tests"])
    reaches = set(tests)
    queue = deque(tests)
    while queue:
        for dep in edges.get(queue.popleft(), []):
            if dep not in reaches:
                reaches.add(dep)
                queue.append(dep)
    if set(changed) - reaches or any(p not in edges or p.endswith("conftest.py") for p in changed):
        reasons.append("部分变更无法映射到具体测试")
    paths = {p: [p] for p in changed}
    queue = deque(changed)
    while queue:
        name = queue.popleft()
        for consumer in users[name]:
            if consumer not in paths:
                paths[consumer] = paths[name] + [consumer]
                queue.append(consumer)
    affected = tests.intersection(paths)
    return dict(
        base=revision,
        changed=changed,
        affected=sorted(paths),
        reasons=reasons,
        mode="full" if reasons else "targeted",
        unknown=sorted(unknown),
        selected=sorted(tests if reasons else affected),
        chains={t: paths[t] for t in sorted(affected)},
        dependencies=edges,
    )
