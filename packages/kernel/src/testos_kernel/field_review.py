"""Field interpretations propose bounded samples. They never supply a business oracle."""

from typing import Any

from testos_contracts.ui_state import FIELD_SAMPLES, FieldHint, FieldTrial, field_sample

from .ui_explore import FORM

Row = dict[str, Any]

# HTML tokens, never customer vocabulary or page-specific selectors.
AUTOFILL = {
    "given-name": "name",
    "family-name": "name",
    "name": "name",
    "organization": "organization",
    "tel": "phone",
    "email": "email",
    "postal-code": "postal_code",
    "street-address": "address",
    "address-line1": "address",
    "url": "url",
}
PROPERTIES = {
    "telephone": "phone",
    "email": "email",
    "postalCode": "postal_code",
    "streetAddress": "address",
    "price": "amount",
    "quantity": "quantity",
    "identifier": "identifier",
    "description": "description",
    "url": "url",
}
NATIVE = {"email": "email", "date": "date", "time": "time", "search": "query"}
TEXT = frozenset(
    {
        "email",
        "phone",
        "name",
        "organization",
        "address",
        "postal_code",
        "url",
        "query",
        "identifier",
        "description",
        "quantity",
        "amount",
        "date",
        "time",
    }
)
COMPATIBLE = {
    "number": {"amount", "quantity", "identifier"},
    "stepped": {"amount", "quantity"},
    "range": {"amount", "quantity"},
    "checkbox": {"option", "consent"},
    "radio": {"option"},
    "multi": {"option"},
    "select": {"option"},
    **{k: {v} for k, v in NATIVE.items()},
}
# The observation to request must be supplied independently of the UI under test.
QUESTIONS = {
    "email": "允许哪些邮箱格式，保存后应从哪里回读地址？",
    "phone": "允许哪些地区和号码格式，回读时应如何规范化？",
    "url": "允许哪些地址格式，应从哪里核对保存的地址？",
    "query": "哪些已知记录应命中，哪些不应出现在结果中？",
    "identifier": "编号的格式和唯一性规则是什么，如何独立查回同一条记录？",
    "amount": "金额的单位、精度和舍入规则是什么，应从哪里核对实际金额？",
    "quantity": "数量的单位和可用范围是什么，应从哪里核对变更前后的数量？",
    "date": "允许哪些日期，跨日边界和回读日期以哪个时区为准？",
    "time": "允许哪些时间和精度，回读时间以哪个时区为准？",
    "consent": "勾选和未勾选应分别允许什么操作，如何验证？",
    "option": "不同选项应改变哪些可见内容或保存结果？",
    "unknown": "这个字段的用途、允许的示例和可独立核对的结果是什么？",
}
PURPOSES = sorted(TEXT | {"option", "consent", "unknown"})
TRIALS = {
    "text": "虚构短文本",
    "textarea": "虚构短文本",
    "search": "虚构查询词，不提交",
    "email": "保留测试域名邮箱",
    "length": "最短允许长度，适用时少一个字符",
    "pattern": "符合格式的样本和逐组错误样本",
    "number": "上下限及两侧越界值",
    "stepped": "上下限、有效步长和不合步长的值",
    "range": "移动滑块",
    "select": "切换可用选项",
    "multi": "变更多选项",
    "checkbox": "切换勾选状态",
    "radio": "切换同组单选项",
    "date": "按日期约束试填",
    "time": "按时间约束试填",
}


def facts(run: Row, actions: list[Row]) -> list[Row]:
    hints = {}
    for node in run["nodes"]:
        for raw in node["state"].get("field_hints_v1", []):
            hint = FieldHint.model_validate(raw)
            key = (node["page"], hint.ordinal)
            if key in hints or hint.ordinal >= node["state"]["total"]:
                raise ValueError("Unexpected field metadata")
            hints[key] = hint
    result = []
    for a in actions:
        if a["kind"] not in FORM:
            raise ValueError("Expected a field")
        desc = dict(id=a["id"], type=a["kind"], required=a["required"])
        metadata = hints.get((a["page"], a["ordinal"]))
        if metadata:
            desc["hint"] = metadata.model_dump(exclude_none=True)
            desc.update(metadata.model_dump(exclude={"ordinal"}, exclude_none=True))
        result.append(desc)
    return result


def interpret(field: Row, proposed: str | None, labeled: bool, *, fit: bool = False) -> Row:
    kind = field["type"]
    if kind not in FORM or (proposed is not None and proposed not in PURPOSES):
        raise ValueError("Unsupported interpretation")
    native = NATIVE.get(kind)
    token = AUTOFILL.get(field.get("autocomplete", ""))
    context = field.get("context", {})
    subject = context.get("property")
    clues = {
        v
        for v in (
            native,
            token,
            PROPERTIES.get(subject),
            "query" if context.get("search") else None,
        )
        if v
    }
    declared = next(iter(clues), None)
    supported = COMPATIBLE.get(kind, TEXT)
    conflict = bool(
        len(clues) > 1
        or subject == "ambiguous"
        or (declared and declared not in supported)
        or (
            proposed
            and proposed != "unknown"
            and (proposed not in supported or (declared and declared != proposed))
        )
    )
    if conflict:
        purpose, basis = "unknown", "conflict"
    elif labeled and proposed == "unknown":
        purpose, basis = "unknown", "ambiguous"
    elif declared:
        purpose, basis = declared, "html" if native or token else "context"
    elif labeled and proposed and proposed != "unknown":
        purpose, basis = proposed, "model"
    else:
        purpose, basis = "unknown", "insufficient"
    question = QUESTIONS.get(purpose, "允许怎样的文本和长度，保存后应从哪个独立来源回读？")
    if conflict:
        question = "字段用途提示互相冲突，请先核对控件类型、自动填充声明和字段含义。"
    if purpose == "unknown" and context and not conflict:
        if kind in ("select", "radio", "multi", "checkbox"):
            question = "选项代表什么，切换后哪些字段或记录应发生变化？"
        elif context.get("keyboard") in ("decimal", "numeric"):
            question = "这个数字代表什么，单位、精度和允许范围分别是什么？"
        elif context.get("group") == "dialog":
            question = "这个弹窗中的字段代表什么，确认后应在哪个页面核对？"
    trial: Row = {}
    if "hint" in field and kind in ("text", "textarea") and purpose in FIELD_SAMPLES:
        hint = FieldHint.model_validate(field["hint"])
        for recipe in [purpose, "fit." + purpose] if fit else [purpose]:
            try:
                FieldTrial(hint=hint, recipe=recipe)
            except ValueError:
                continue
            trial.update(recipe=recipe, sample=field_sample(recipe, hint))
            break
        else:
            trial["sample_gap"] = "建议样本不符合页面长度约束，仅检查通用文本。"
    return dict(
        **field,
        **trial,
        purpose=purpose,
        basis=basis,
        trial=TRIALS[kind],
        question=question,
        **({"suggestion": proposed} if proposed is not None else {}),
    )


def findings(review: Row, history: list[Row]) -> Row:
    observed = {r["id"]: r for r in history}
    return dict(
        fields=[
            dict(
                **f,
                control_result=observed[f["id"]]["result"] if f["id"] in observed else "NOT_RUN",
                recovered=observed[f["id"]]["recovered"] if f["id"] in observed else None,
            )
            for f in review["fields"]
        ],
        business_result="INCONCLUSIVE",
        submission="NOT_RUN",
        independent_expectation="REQUIRED",
    )
