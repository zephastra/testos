"""Desktop AI planning. Send only user-reviewed text and comparison operators."""

import http.client
import json
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .project_scan import scan
from .runtime_review import CHANGES, save, write_test

Record = dict[str, Any]


def candidates(data: Record) -> list[Record]:
    targets = []
    for g in data["mutation"]:
        if g["operator"] not in CHANGES or g["status"] != "ANALYZED":
            continue
        probes = sorted({m["probe"] for m in g["mutants"] if "probe" in m})
        if not probes:
            continue
        c = g["cases"][0]
        targets.append(
            dict(
                source=g["source"],
                function=c["function"],
                test=c["test_source"],
                operator=g["operator"],
                probes=probes,
            )
        )
    return targets


def request(
    url: str, token: str, requirement: str, target: Record, digest: str | None = None
) -> Record:
    parts = urlsplit(url)
    if (
        not parts.hostname
        or parts.username
        or parts.password
        or parts.query
        or parts.fragment
        or not (
            parts.scheme == "https"
            or (parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1", "::1"))
        )
    ):
        raise ValueError("请输入 HTTPS TestOS 服务地址，或本机 HTTP 地址。")
    if not token or not 1 <= len(requirement.strip()) <= 1000:
        raise ValueError("需要 TestOS 登录令牌和不超过 1000 字的需求")
    body: Record = {"requirement": requirement, "operators": [target["operator"]]}
    if digest:
        body["approved_digest"] = digest
    client = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    connection = client(parts.hostname, parts.port, timeout=90)
    try:
        connection.request(
            "POST",
            parts.path.rstrip("/") + "/requirements/intent",
            body=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + token},
        )
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError(
                f"TestOS 服务返回 HTTP {response.status}，请检查登录状态、服务地址和模型配置"
            )
        result: Record = json.loads(response.read(128000))
        if (
            not isinstance(result, dict)
            or not result.get("digest")
            or digest
            and digest != result["digest"]
        ):
            raise ValueError("预览已失效，请重新确认")
        return result
    finally:
        connection.close()


def prepare(
    root: Path, center: Record, target: Record, requirement: str, response: Record
) -> tuple[Path, str]:
    data = scan(root)
    if data["snapshot"] != center["snapshot"] or target not in candidates(data):
        raise ValueError("代码或断言已变化，请重新打开项目")
    examples = []
    for case in response["result"]["cases"]:
        quote = case["basis"]
        args = json.loads(case["check"])
        if (
            not quote.strip()
            or quote not in requirement
            or not isinstance(args, list)
            or len(args) != 1
            or type(args[0]) is not int
        ):
            raise ValueError("缺少有效需求引用或参数与目标函数不匹配")
        examples.append(dict(basis=quote, args=args, expected=json.loads(case["expected"])))
    if not any(c["args"][0] in target["probes"] for c in examples):
        raise ValueError("模型未覆盖需要核验的输入，请补充需求，未执行项目")
    spec = dict(
        function=target["function"],
        requirement=requirement,
        examples=examples,
        status="DRAFT",
        digest=response["digest"],
        gaps=response["result"].get("gaps", []),
    )
    deps = {target["test"], target["source"]}
    stack = list(deps)
    while stack:
        more = set(center["impact"]["dependencies"].get(stack.pop(), [])) - deps
        stack.extend(more)
        deps.update(more)
    with tempfile.TemporaryDirectory() as tmp:
        name = write_test(
            Path(tmp), {"source": target["source"], "driver": "pytest", "supplement": spec}
        )
        code = (Path(tmp) / name).read_text(encoding="utf8")
    path = save(
        root,
        target["source"],
        target["test"],
        sorted(deps - {target["source"], target["test"]}),
        5,
        extra=spec,
    )
    if scan(root)["snapshot"] != center["snapshot"]:
        raise ValueError("计划生成期间项目已变化，请重新打开")
    return path, code
