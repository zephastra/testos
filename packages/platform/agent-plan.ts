import { chain, order, type Kind, type Proof, type Step } from "./workflow";
import { readSamples, sampleKey } from "./sample-data";
import { requirementCandidates } from "./table-import";

type View = { after: number[]; mobile?: boolean; dark?: boolean };
export type Suggestion = { steps: Kind[]; nodes?: View[] };

// No labels, IDs, files, bound values, targets, or execution results cross this boundary.
export function graphContext(current: Step[]) {
  if (!current.some((n) => n.kind !== "report")) return undefined;
  if (current.some((n) => n.kind === "assertion" || n.kind === "metric" || n.kind === "verification"))
    throw Error("当前工作流含证据节点，请另建草案，避免覆盖验收条件。");
  if (current.length > 9) throw Error("AI 最多调整 8 个测试步骤，请手动编辑");
  const list = order(current).slice(0, -1);
  return {
    steps: list.map((n) => n.kind),
    nodes: list.map((n) => ({
      after: n.after.map((id) => list.findIndex((m) => m.id === id)),
      ...(n.kind === "ui" ? { mobile: n.mobile, dark: n.dark } : {}),
    })),
  };
}

export function applyProposal(current: Step[], draft: Suggestion) {
  const graph = graphContext(current);
  const { steps, nodes } = draft;
  const invalid = () => Error("草案步骤或连线无效，请重新起草或手动编辑");
  if (
    !Array.isArray(steps) ||
    !steps.length ||
    steps.length > 8 ||
    steps.some(
      (k) => !["ui", "suite", "regression", "performance"].includes(k),
    ) ||
    (nodes !== undefined &&
      (!Array.isArray(nodes) || nodes.length !== steps.length))
  )
    throw invalid();
  if (graph?.steps.some((k, i) => steps[i] !== k))
    throw Error("保留现有步骤后再添加新步骤，删除或重排请手动操作");
  const previous = graph
    ? order(current).map((n) => current.find((v) => v.id === n.id)!)
    : current;
  const next = chain(steps, previous);
  const tests = next.slice(0, -1);
  for (const [i, n] of tests.entries()) {
    const old = graph?.nodes[i];
    const v = nodes ? nodes[i] : (old ?? { after: i ? [i - 1] : [] });
    if (
      !v ||
      !Array.isArray(v.after) ||
      new Set(v.after).size !== v.after.length ||
      v.after.some((j) => !Number.isInteger(j) || j < 0 || j >= i) ||
      Object.keys(v).some(
        (key) =>
          key !== "after" &&
          (n.kind !== "ui" ||
            !["mobile", "dark"].includes(key) ||
            typeof v[key as keyof View] !== "boolean"),
      )
    )
      throw invalid();
    if (
      old &&
      (old.after.some((j) => !v.after.includes(j)) ||
        (old.mobile && v.mobile === false) ||
        (old.dark && v.dark === false))
    )
      throw Error("草案会移除已有依赖或视口，请手动核对");
    n.after = v.after.map((j) => tests[j].id);
    n.mobile ||= !!v.mobile;
    n.dark ||= !!v.dark;
  }
  const report = next[next.length - 1];
  report.after = [
    ...new Set([
      ...(current.find((n) => n.kind === "report")?.after ?? []),
      ...tests
        .filter((n) => !tests.some((m) => m.after.includes(n.id)))
        .map((n) => n.id),
    ]),
  ];
  order(next);
  if (next.length === current.length) {
    for (const n of next) {
      const original = current.find((v) => v.id === n.id);
      if (original) {
        n.x = original.x;
        n.y = original.y;
      }
    }
  }
  return next;
}

export function localAttachment(text: string) {
  if (!text || text.length > 65536) return [];
  try {
    const samples = readSamples(text);
    return [
      {
        kind: "samples" as const,
        value: sampleKey(samples),
        count: samples.length,
      },
    ];
  } catch {
    if (/^\s*(?:[\[{]|input,expected)/.test(text)) return [];
    return requirementCandidates(text).map((value) => ({
      kind: "requirement" as const,
      value,
      count: 1,
    }));
  }
}

export function proofSummary(p?: Proof) {
  if (!p) return "NOT_RUN";
  const ui = p.output;
  return [
    p.state,
    p.verdict,
    p.business,
    p.professional && ["verification","series","load"].includes(p.professional.kind)
      && [p.professional.kind, p.professional.measuredOnly && "latency=observation",
        p.professional.changed && "data_changed", Number.isSafeInteger(p.professional.gaps) && "gaps="+p.professional.gaps].filter(Boolean).join(" "),
    ui &&
      "verified=" +
        ui.verified +
        "/" +
        ui.expected +
        " failed=" +
        ui.failed +
        " gaps=" +
        ui.gaps +
        " findings=" +
        ui.findings +
        " images=" +
        ui.images.length,
    p.measurement && p.measurement.field + "=" + p.measurement.value,
  ]
    .filter(Boolean)
    .join(" · ");
}

// Guidance cannot replace the recorded result or approve a run.
export function nextCheck(p: Proof) {
  if (p.state === "running") return "";
  if (p.state === "skipped") return "尚未执行，请先核对上游结果和中止原因。";
  if (p.output) {
    const v = p.output;
    if (v.gaps || v.registered !== v.loaded)
      return "存在采集缺口，先核对页面加载和资源授权，再重新发现。";
    if (v.failed || v.findings) return "请打开原始截图和交互记录，核对预期与实际差异。";
  }
  if (p.business === "BLOCK" || p.verdict === "FAIL")
    return "请对照失败用例和原始判据，修复后按原范围复测。";
  if (p.professional?.measuredOnly && p.verdict==="INCONCLUSIVE")
    return "只观测延迟。请核对采样有效性，有明确目标后再设置 P95。";
  if (p.state === "blocked") return "执行受阻，请先检查运行环境和原始日志。";
  if (p.state === "review" || p.verdict === "INCONCLUSIVE")
    return "证据不足或需要复核，不能据此确认通过。";
  return "";
}
