"""Replay two fixed synthetic cases offline. Live mode needs separate authorization."""

import json
import sys
from pathlib import Path

from check_fields import provider
from testos_cli import field_advice
from testos_cli.local_retest import write


def field(i, prop="none", search=False, keyboard="other"):
    return dict(
        id=f"c{i}",
        type="text",
        required=False,
        context=dict(
            name_source="none", group="form", keyboard=keyboard, search=search, property=prop
        ),
    )


CASES = [
    (
        [field(1, "price"), field(2, "quantity"), field(3, search=True)],
        ["amount", "quantity", "query"],
    ),
    (
        [field(1, keyboard="decimal"), field(2), field(3, "email", True)],
        ["unknown", "unknown", "unknown"],
    ),
]


def run(folder, live):
    folder.mkdir()
    model = provider() if live else dict(url="https://example.invalid", model="offline", secret="")
    write(folder / "cases.json", dict(live=live, cases=CASES))
    send = field_advice._request
    attempts = iter((1, 2))
    rows = []

    def limited(base, config, body, headers):
        n = next(attempts)
        if n != index or body["messages"] != [
            dict(role="system", content=field_advice.INSTRUCTION),
            dict(role="user", content=json.dumps(fields, ensure_ascii=False)),
        ]:
            raise ValueError("Unexpected outgoing request")
        write(folder / f"attempt-{n}.json", dict(live=live, fields=fields))
        if live:
            return send(base, config, body, headers)
        return json.dumps(dict(zip([f["id"] for f in fields], expected, strict=True)))

    field_advice._request = limited
    try:
        for index, (fields, expected) in enumerate(CASES, 1):
            draft = {"case": index}
            args = folder / "source", draft, fields, {}, model
            pre = field_advice.advice(*args, "")
            if pre["send"] != fields or pre["max_calls"] != 1:
                raise ValueError("Unexpected preview")
            result = field_advice.advice(*args, pre["approval"])
            row = dict(status=result["status"], expected=expected, match=False)
            if result.get("category"):
                row["category"] = result["category"]
            if result["status"] == "DRAFT":
                review = field_advice.analyze(folder / "source", draft, fields, result["review"])
                raw = [f["suggestion"] for f in review["fields"]]
                local = [f["purpose"] for f in review["fields"]]
                row.update(raw=raw, local=local, match=raw == expected and local == expected)
            rows.append(row)
            print(index, row, flush=True)
    finally:
        field_advice._request = send
        write(folder / "results.json", dict(live=live, checks=rows))
    return len(rows) == 2 and all(row["match"] for row in rows)


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("--offline", "--approved-two-synthetic"):
        raise SystemExit("Choose --offline OUTPUT or --approved-two-synthetic OUTPUT")
    raise SystemExit(0 if run(Path(sys.argv[2]), sys.argv[1] == "--approved-two-synthetic") else 1)
