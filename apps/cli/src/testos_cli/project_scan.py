"""Offline project inventory. Source files are data, never imported during discovery."""

import ast
import hashlib
import json
import os
import re
import warnings
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

from testos_kernel.mutation import assertions as find_assertions
from testos_kernel.mutation import expression

from .review_methods import analyze, details, suggest
from .sequence_pairs import collect, expand

Record = dict[str, Any]
LANG = {
    ".py": "Python",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".mts": "TypeScript",
    ".cts": "TypeScript",
    ".go": "Go",
    ".rs": "Rust",
    ".java": "Java",
    ".cs": "C#",
    ".cpp": "C++",
    ".c": "C",
    ".vue": "Vue",
    ".kt": "Kotlin",
    ".php": "PHP",
    ".rb": "Ruby",
}
MODULES = {
    "pyproject.toml": "Python",
    "setup.py": "Python",
    "requirements.txt": "Python",
    "package.json": "Node.js",
    "go.mod": "Go",
    "Cargo.toml": "Rust",
    "pom.xml": "Java",
    "build.gradle": "JVM",
    "composer.json": "PHP",
    "Gemfile": "Ruby",
}
SKIP = {
    "node_modules",
    "__pycache__",
    "build",
    "dist",
    "vendor",
    "artifacts",
    "reports",
    "testos-results",
    "work",
    "venv",
    "target",
    "coverage",
}
DOC = {".md", ".rst", ".txt"}
REQ = re.compile(
    r"\b(must|shall|should|never|required|returns?|only if)\b"
    r"|必须|应当|不得|禁止|不允许|只能|应返回|需要",
    re.I,
)
PRIVATE = re.compile(
    r"password|passwd|authorization|bearer|token|secret|credential|api.?key|密码|密钥|://|[\w.+-]+@[\w.-]+",
    re.I,
)


def fingerprint(data: object) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def literal(node: ast.AST) -> object:
    value = ast.literal_eval(node)

    def safe(v: object) -> bool:
        if type(v) in (str, int, bool, type(None)):
            return True
        if isinstance(v, (tuple, list)):
            return all(safe(i) for i in v)
        return False

    if not safe(value):
        raise ValueError("Unsupported example")
    return value


def example(expr: str, answer: str, module: str) -> Record:
    """Accept one local function, literal arguments and an optional list/tuple wrapper."""
    call = ast.parse(expr, mode="eval").body
    wrapper = ""
    if (
        isinstance(call, ast.Call)
        and isinstance(call.func, ast.Name)
        and call.func.id in ("list", "tuple")
        and len(call.args) == 1
        and not call.keywords
    ):
        wrapper = call.func.id
        call = call.args[0]
    if (
        not isinstance(call, ast.Call)
        or not isinstance(call.func, ast.Name)
        or call.func.id.startswith("_")
    ):
        raise ValueError
    if any(not k.arg for k in call.keywords):
        raise ValueError
    args = [repr(literal(n)) for n in call.args]
    args.extend(f"{k.arg}={literal(k.value)!r}" for k in call.keywords)
    return {
        "module": module,
        "function": call.func.id,
        "args": args,
        "wrap": wrapper,
        "expected": repr(literal(ast.parse(answer, mode="eval").body)),
    }


SUITE_CONFIG = "testos.suite.json"


def suite_options(raw: bytes) -> dict[str, Record]:
    try:
        data = json.loads(raw.decode("utf-8-sig"))
        if (
            not isinstance(data, dict)
            or set(data) != {"tests"}
            or not isinstance(data["tests"], dict)
        ):
            raise ValueError
        for name, entry in data["tests"].items():
            if not isinstance(entry, dict) or set(entry) - {"files", "timeout_seconds"}:
                raise ValueError
            seconds = entry.get("timeout_seconds", 15)
            resources = entry.get("files", [])
            if (
                type(seconds) is not int
                or not 1 <= seconds <= 120
                or not isinstance(resources, list)
                or len(resources) > 150
            ):
                raise ValueError
            for path in [name, *resources]:
                if (
                    not isinstance(path, str)
                    or not path
                    or PRIVATE.search(path)
                    or any(ch in path for ch in ("\\", ":", "*", "?", "\0"))
                    or any(
                        not part or part.startswith(".") or part.lower() in SKIP
                        for part in path.split("/")
                    )
                ):
                    raise ValueError
        options: dict[str, Record] = data["tests"]
        return options
    except (ValueError, RecursionError):
        raise ValueError("testos.suite.json 无效，请检查项目内相对路径和 1–120 秒时限") from None


def scan(
    root: Path,
    *,
    inventory: dict[str, bytes] | None = None,
    http: list[dict[str, str]] | None = None,
    openapi: list[Path] | None = None,
    progress: Callable[[str, int, int], None] | None = None,
) -> Record:
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Choose a project folder")
    modules: dict[str, str] = {}
    languages: Counter[str] = Counter()
    tools: set[str] = set()
    tests = []
    requirements: list[Record] = []
    cases: list[Record] = []
    models: dict[tuple[str, str], list[Record]] = {}
    checks: list[Record] = []
    pairs: list[Record] = []
    definitions: dict[tuple[str, str], list[tuple[str, int]]] = {}
    signals: dict[str, set[str]] = {}
    assertions: set[str] = set()
    suites: set[str] = set()
    exact: set[tuple[str, tuple[str, ...]]] = set()
    hashes: dict[str, str] = {}
    omitted: list[str] = []
    skipped = 0
    truncated = False
    size = 0
    extra: set[str] = set()
    config = root / SUITE_CONFIG
    if config.is_symlink():
        raise ValueError("测试配置不能是符号链接")
    if config.exists():
        if not config.is_file() or config.stat().st_size > 100000:
            raise ValueError("测试配置须为 100 KB 以内的普通文件")
        config_data = config.read_bytes()
        extra = {
            name for entry in suite_options(config_data).values() for name in entry.get("files", [])
        }
        hashes[SUITE_CONFIG] = hashlib.sha256(config_data).hexdigest()
        if inventory is not None:
            inventory[SUITE_CONFIG] = config_data
    extensions = tuple(set(LANG) | DOC | {".json", ".csv", ".html", ".xml", ".yaml", ".yml"})
    limits: set[str] = set()
    for parent, dirs, files in os.walk(root, followlinks=False):
        if progress:
            progress("files", len(hashes), skipped)
        here = Path(parent)
        dirs[:] = sorted(
            d
            for d in dirs
            if not d.startswith(".")
            and d.lower() not in SKIP
            and not (here / d).is_symlink()
            and not (here / d).is_junction()
        )
        for name in sorted(files):
            if progress:
                progress("files", len(hashes), skipped)
            # Index locations only. Never copy request content to the project snapshot.
            if http is not None and name.lower().endswith((".http", ".rest")) and len(http) < 101:
                request = here / name
                relative = request.relative_to(root).as_posix()
                if (
                    not name.startswith(".")
                    and not PRIVATE.search(relative)
                    and not request.is_symlink()
                    and request.is_file()
                ):
                    http.append(dict(file=relative))
                continue
            if not (name in MODULES or name.lower().endswith(extensions)):
                continue
            if len(hashes) >= 5000 or size > 40_000_000:
                limits.add("文件扫描达到容量上限")
                truncated = True
                break
            path = here / name
            rel = path.relative_to(root).as_posix()
            ext = path.suffix.lower()
            if name.startswith(".") or PRIVATE.search(rel):
                continue
            if (
                openapi is not None
                and len(openapi) < 5
                and name.lower() in {"openapi.json", "swagger.json"}
                and not path.is_symlink()
                and path.resolve() == path
            ):
                openapi.append(path)
            resource = (
                (rel in extra and ext in {".json", ".csv", ".html", ".xml", ".yaml", ".yml"})
                or (ext == ".html" and "templates" in path.parts)
                or (ext == ".json" and "fixtures" in path.parts)
            )
            if not resource and ext not in LANG and ext not in DOC and name not in MODULES:
                continue
            try:
                if (
                    not path.is_file()
                    or path.is_symlink()
                    or path.resolve() != path
                    or path.stat().st_size > 1_000_000
                ):
                    omitted.append(rel)
                    skipped += 1
                    continue
                raw = path.read_bytes()
                text = raw.decode("utf-8-sig")
            except (OSError, UnicodeError):
                omitted.append(rel)
                skipped += 1
                continue
            if inventory is not None:
                inventory[rel] = raw
            hashes[rel] = hashlib.sha256(raw).hexdigest()
            size += len(raw)
            if name in MODULES:
                modules[rel] = MODULES[name]
            if ext in LANG:
                languages[LANG[ext]] += 1
            if name in MODULES or name.startswith(("playwright.config", "vitest.config")):
                for dep in (
                    "pytest",
                    "playwright",
                    "vitest",
                    "jest",
                    "fastapi",
                    "django",
                    "flask",
                    "vue",
                    "react",
                    "next",
                    "spring-boot",
                    "express",
                    "angular",
                    "svelte",
                    "nuxt",
                    "mysql2",
                    "mysqlclient",
                    "psycopg2",
                    "asyncpg",
                    "redis-py",
                    "jedis",
                    "amqp-client",
                    "aio-pika",
                    "aiokafka",
                    "pymysql",
                    "psycopg",
                    "postgresql",
                    "pg",
                    "ioredis",
                    "redis",
                    "amqplib",
                    "pika",
                    "ws",
                    "websockets",
                    "wsproto",
                    "grpcio",
                    "@grpc/grpc-js",
                    "pymongo",
                    "mongodb",
                    "mongoose",
                    "docker",
                    "kafkajs",
                    "kafka-python",
                    "confluent-kafka",
                    "kafka-clients",
                ):
                    if re.search(r"(?<![\w-])" + dep + r"(?![\w-])", text, re.I):
                        tools.add(dep)
            if ext in DOC and not name.lower().startswith(
                (
                    "requirements",
                    "license",
                    "licence",
                    "contributing",
                    "changelog",
                    "notice",
                    "authors",
                )
            ):
                for line, rawline in enumerate(text.splitlines(), 1):
                    s = rawline.strip()
                    if 5 <= len(s) <= 280 and REQ.search(s) and not PRIVATE.search(s):
                        if len(requirements) < 100:
                            requirements.append(
                                {"source": rel, "line": line, "text": s, "status": "review"}
                            )
                        else:
                            limits.add("需求提取达到上限")
                            truncated = True
            is_test = ext in LANG and (
                any(
                    p.lower() in ("tests", "test", "__tests__", "spec")
                    for p in path.relative_to(root).parts[:-1]
                )
                or bool(re.search(r"(^test_|_test\.|\.test\.|\.spec\.|Test\.java$)", name))
            )
            if is_test and ext != ".py":
                tests.append(rel)
            if ext != ".py":
                continue
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", SyntaxWarning)
                    tree = ast.parse(text)
            except (RecursionError, SyntaxError, ValueError):
                omitted.append(rel)
                skipped += 1
                continue
            if is_test or name == "tests.py":
                is_test = name not in {"conftest.py", "__init__.py"} and any(
                    isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and n.name.startswith("test")
                    for n in ast.walk(tree)
                )
            if is_test:
                tests.append(rel)
                if len(checks) < 1000:
                    found = find_assertions(tree, rel)
                    if len(checks) + len(found) > 1000:
                        limits.add("断言分析达到上限")
                        truncated = True
                    checks.extend(found[: 1000 - len(checks)])
                else:
                    limits.add("断言分析达到上限")
                    truncated = True
                pairs.extend(collect(tree, rel, PRIVATE))
                for node in ast.walk(tree):
                    if isinstance(node, ast.ImportFrom) and node.module in (
                        "unittest",
                        "pytest",
                        "doctest",
                    ):
                        tools.add(node.module)
                    if (
                        isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Name)
                        and node.func.id == "DocTestSuite"
                        and node.args
                        and isinstance(node.args[0], ast.Constant)
                        and isinstance(node.args[0].value, str)
                    ):
                        suites.add(node.args[0].value)
                    if isinstance(node, ast.Import):
                        tools.update(a.name for a in node.names if a.name in ("pytest", "unittest"))
                    if isinstance(node, ast.Assert) or (
                        isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Attribute)
                        and node.func.attr.startswith("assert")
                    ):
                        for sub in ast.walk(node):
                            if isinstance(sub, ast.Call) and isinstance(
                                sub.func, (ast.Attribute, ast.Name)
                            ):
                                fn = (
                                    sub.func.id if isinstance(sub.func, ast.Name) else sub.func.attr
                                )
                                assertions.add(fn)
                                try:
                                    args = [repr(literal(arg)) for arg in sub.args]
                                    args.extend(
                                        f"{k.arg}={literal(k.value)!r}" for k in sub.keywords
                                    )
                                    exact.add((fn, tuple(args)))
                                except (SyntaxError, ValueError, RecursionError, TypeError):
                                    pass
                                signals.setdefault(fn, set()).add(rel)
                continue
            parts = list(path.relative_to(root).with_suffix("").parts)
            if parts[0] == "src":
                parts.pop(0)
            if parts and parts[-1] == "__init__":
                parts.pop()
            if not parts or not all(p.isidentifier() for p in parts):
                continue
            lines = text.splitlines()
            for function in tree.body:
                if isinstance(function, ast.FunctionDef):
                    form = expression(function)
                    models.setdefault((".".join(parts), function.name), []).append(
                        {"source": rel, "operator": form[0], "constant": form[1]} if form else {}
                    )
                    definitions.setdefault((".".join(parts), function.name), []).append(
                        (rel, function.lineno)
                    )
                if not isinstance(function, ast.FunctionDef) or not ast.get_docstring(function):
                    continue
                doc = function.body[0]
                docstring = ast.get_docstring(function) or ""
                sentence = docstring.splitlines()[0].strip()
                if (
                    len(requirements) < 100
                    and 5 <= len(sentence) <= 280
                    and REQ.search(sentence)
                    and not PRIVATE.search(sentence)
                ):
                    requirements.append(
                        {"source": rel, "line": doc.lineno, "text": sentence, "status": "review"}
                    )
                direction = re.fullmatch(
                    r"(?:the )?(first|last) n (?:items|elements) (?:of|from) "
                    r"(?:a |the )?sequence[.]?",
                    sentence,
                    re.I,
                )
                generated = False
                for n in range(doc.lineno - 1, (doc.end_lineno or doc.lineno) - 1):
                    line_text = lines[n].strip()
                    if (
                        not line_text.startswith(">>> ")
                        or len(line_text) > 280
                        or len(lines[n + 1]) > 280
                    ):
                        continue
                    if PRIVATE.search(line_text + lines[n + 1]):
                        continue
                    try:
                        spec = example(line_text[4:], lines[n + 1].strip(), ".".join(parts))
                    except (ValueError, SyntaxError, RecursionError, TypeError):
                        continue
                    if spec["function"] != function.name:
                        continue
                    if len(cases) >= 150:
                        limits.add("示例提取达到上限")
                        truncated = True
                        break
                    cases.append({**spec, "source": rel, "line": n + 1, "basis": "example"})
                    if direction and not generated and len(spec["args"]) == 2 and len(cases) <= 140:
                        count, items = map(ast.literal_eval, spec["args"])
                        if (
                            type(count) is int
                            and isinstance(items, list)
                            and items
                            and isinstance(ast.literal_eval(spec["expected"]), list)
                        ):
                            generated = True
                            for length in sorted(
                                {0, 1, len(items) - 1, len(items), len(items) + 1}
                            ):
                                expected = (
                                    items[:length]
                                    if direction[1].lower() == "first"
                                    else items[max(0, len(items) - length) :]
                                )
                                cases.append(
                                    {
                                        **spec,
                                        "args": [str(length), repr(items)],
                                        "expected": repr(expected),
                                        "source": rel,
                                        "line": doc.lineno,
                                        "basis": "inferred-boundary",
                                        "quote": sentence,
                                    }
                                )
        if "文件扫描达到容量上限" in limits:
            truncated = True
            break
    if progress:
        progress("analysis", len(hashes), skipped)
    for rule in requirements:
        rule["methods"] = suggest(rule["text"])
    generated_pairs = expand(pairs, definitions)
    if len(cases) + len(generated_pairs) > 150:
        limits.add("示例提取达到上限")
        truncated = True
    cases.extend(generated_pairs[: 150 - len(cases)])
    for case in cases:
        case["doctest_signal"] = case["basis"] == "example" and case["module"] in suites
        case["same_input_signal"] = (case["function"], tuple(case["args"])) in exact
        case["assertion_files"] = sorted(signals.get(case["function"], set()))[:5]
    return {
        "project": root.name,
        "mutation": analyze(models, checks),
        "assertions_scanned": len(checks),
        "snapshot": fingerprint(hashes),
        "files": len(hashes),
        "modules": modules,
        "languages": dict(languages),
        "tools": sorted(tools),
        "tests": tests,
        "rules": requirements,
        "cases": cases,
        "skipped": skipped,
        "omitted": omitted[:25],
        "truncated": truncated,
        "limits": sorted(limits),
        "missing_signals": sorted(
            {c["function"] for c in cases if not c["doctest_signal"]} - assertions
        ),
        "status": "REVIEW_ONLY",
    }


def summary(data: Record) -> str:
    rules = "\n".join(f"• {r['source']}:{r['line']}  {r['text']}" for r in data["rules"][:6])
    gaps = ", ".join(data["missing_signals"][:12])
    uncertain = sum(c["basis"] == "inferred-boundary" for c in data["cases"])
    relations = sum(c["basis"] == "sequence-equivalence" for c in data["cases"])
    unlinked = sum(not c["same_input_signal"] and not c["doctest_signal"] for c in data["cases"])
    return (
        f"{data['project']}   /   {data['files']} 个已读文件\n"
        f"语言    {data['languages']}\n工具线索    {', '.join(data['tools']) or '暂无'}\n"
        f"疑似测试文件 {len(data['tests'])}    生成检查 {len(data['cases'])}\n"
        f"序列一致性 {relations}    推断边界 {uncertain}\n"
        f"未找到直接输入或 doctest 线索 {unlinked}\n"
        f"未找到同名调用断言    {gaps or '暂无可报告项'}\n"
        f"跳过 {data['skipped']}    达到扫描限额 {data['truncated']}\n\n"
        f"待复核需求 {len(data['rules'])} 条\n{rules or '未提取到明确规则。'}\n\n"
        f"{details(data)}\n\n"
        "静态线索不能证明覆盖或业务通过。未执行项目代码。"
    )
