// Sources describe frozen native parameters. They are never executable steps or grants.
import { readSamples, sampleKey } from "./sample-data";
import type { Step } from "./workflow";
export const inputLabels = {
  project: "工程项目",
  requirement: "测试需求",
  samples: "测试数据",
  target: "测试目标",
  dataset: "页面数据集",
  criterion: "验收依据",
};
export type InputKind = keyof typeof inputLabels;
export type InputRef = {
  id: string;
  kind: InputKind;
  version: number;
  code?: string;
  description?: string;
};
export function accepts(n: Step, kind: InputKind) {
  if(n.kind==="metric")return false;
  if (kind === "project" || kind === "samples") return n.kind === "suite";
  if (kind === "requirement") return n.kind !== "report";
  if (kind === "criterion") return n.kind === "assertion";
  if (kind === "target" && n.kind === "performance") return !!n.quick;
  return n.kind === "ui" && !n.sample;
}
export const inputKindsFor = (node: Step) =>
  (Object.keys(inputLabels) as InputKind[]).filter(kind => accepts(node, kind));
export const inputUsage: Record<InputKind,string> = {
  project: "锁定工程快照，运行前复核",
  requirement: "用于追溯和核对，不自动生成判定",
  samples: "整数输入，预期为整数或布尔值，核对采用后执行",
  dataset: "增加同源巡检页面",
  target: "指定本次访问地址",
  criterion: "核对本轮 UI 证据",
};
export function valueOfInput(n: Step, r: InputRef) {
  switch (r.kind) {
    case "project":
    case "samples":
      return r.code;
    case "requirement":
      return [r.code, r.description].filter(Boolean).join(" · ");
    case "dataset":
      return (n.pages ?? []).join(", ");
    case "target":
      return n.url;
    case "criterion":
      return "ui.v1 · findings = 0 · verified ≥ " + (n.minimum ?? 0);
  }
}
export function validateInputs(n: Step, known: Map<string, string>) {
  if (n.inputs === undefined) return;
  const seen = new Set<string>();
  if (!Array.isArray(n.inputs) || n.inputs.length > 4)
    throw Error("输入引用无效");
  for (const r of n.inputs) {
    if (
      !r ||
      typeof r.kind !== "string" ||
      !Object.hasOwn(inputLabels, r.kind) ||
      !accepts(n, r.kind) ||
      seen.has(r.kind) ||
      typeof r.id !== "string" ||
      !/^[a-f0-9-]{36}$/.test(r.id) ||
      !Number.isSafeInteger(r.version) ||
      r.version < 1 ||
      Object.keys(r).some(
        (k) =>
          ![
            "id",
            "kind",
            "version",
            ...(r.kind === "requirement"
              ? ["code", "description"]
              : r.kind === "project" || r.kind === "samples"
                ? ["code"]
                : []),
          ].includes(k),
      )
    )
      throw Error("输入引用无效");
    if (
      r.kind === "requirement" &&
      (typeof r.code !== "string" ||
        !/^[A-Za-z0-9_.-]{1,64}$/.test(r.code) ||
        (r.description !== undefined &&
          (typeof r.description !== "string" ||
            r.description.length > 180 ||
            /[\x00-\x1f@\\/:=]|password|token|secret|bearer|密码|密钥/i.test(
              r.description,
            ))))
    )
      throw Error("请填写公开需求编号和简述，不要包含地址或密钥");
    if (
      r.kind === "project" &&
      (typeof r.code !== "string" || !/^[a-f0-9]{64}$/.test(r.code))
    )
      throw Error("请重新选择工程目录");
    if (
      r.kind === "samples" &&
      (typeof r.code !== "string" || sampleKey(readSamples(r.code)) !== r.code)
    )
      throw Error("测试数据无效");
    if (!valueOfInput(n, r)) throw Error("请补全输入节点");
    const signature = JSON.stringify([r.kind, r.version, valueOfInput(n, r)]);
    if (known.has(r.id) && known.get(r.id) !== signature)
      throw Error("共享输入不一致，请重新绑定");
    known.set(r.id, signature);
    seen.add(r.kind);
  }
}
export function sources(nodes: Step[]) {
  const all = new Map<string, { ref: InputRef; node: Step; uses: Step[] }>();
  for (const node of nodes)
    for (const ref of node.inputs ?? []) {
      const source = all.get(ref.id);
      if (source) source.uses.push(node);
      else all.set(ref.id, { ref, node, uses: [node] });
    }
  return [...all.values()];
}
export function detach(n: Step, k: InputKind) {
  const refs = n.inputs?.filter((r) => r.kind !== k);
  return { ...n, inputs: refs?.length ? refs : undefined };
}
export function bindInput(n: Step, ref: InputRef, from: Step) {
  let next = detach(n, ref.kind);
  if (ref.kind === "target" && next.url !== from.url)
    next = {
      ...next,
      url: from.url,
      resources: "",
      actions: undefined,
      pages: undefined,
      inputs: detach(next, "dataset").inputs,
    };
  if (ref.kind === "dataset") next.pages = [...(from.pages ?? [])];
  if (ref.kind === "criterion") next.minimum = from.minimum;
  return { ...next, inputs: [...(next.inputs || []), ref] };
}
// A single edit revises all consumers in one undoable transaction. Changing
// the entry point drops dependent exploration permissions, never widens them.
export function editInputs(nodes: Step[], id: string, patch: Partial<Step>) {
  const original = nodes.find((n) => n.id === id)!;
  const next = { ...original, ...patch };
  let out = nodes.map((n) => (n.id === id ? next : n));
  if (next.sample)
    return out.map((n) =>
      n.id === id ? detach(detach(n, "dataset"), "target") : n,
    );
  if (next.url !== original.url)
    out = out.map((n) =>
      n.id === id
        ? {
            ...detach(n, "dataset"),
            actions: undefined,
            pages: undefined,
            resources: "",
          }
        : n,
    );
  for (const ref of original.inputs ?? []) {
    if (
      ref.kind === "requirement" ||
      valueOfInput(original, ref) === valueOfInput(next, ref)
    )
      continue;
    if (ref.kind === "dataset" && next.url !== original.url) continue;
    out = out.map((n) =>
      n.inputs?.some((r) => r.id === ref.id)
        ? bindInput(n, { ...ref, version: ref.version + 1 }, next)
        : n,
    );
  }
  return out;
}
