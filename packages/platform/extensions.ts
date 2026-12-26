import {
  ensure,
  newer,
  pack,
  validate,
  verify,
  published,
  type Extension,
  type Bundle,
  type Recipe,
  type Preset,
} from "./extension-sdk";
import { order, step, type Step } from "./workflow";

function kit(
  id: string,
  name: string,
  entries: [string, string, ...Preset[]][],
): Extension {
  return validate({
    sdk: 1,
    id: "testos." + id,
    name,
    version: "1.0.0",
    recipes: entries.map(([key, title, ...steps]) => ({
      id: key,
      name: title,
      steps,
    })),
  });
}
const browser: Preset = { op: "browser" };
const source: Preset = { op: "source" };
export const official = [
  kit("browser", "Browser Toolkit", [
    [
      "responsive",
      "多视口与暗色巡检",
      { op: "browser", mobile: true, dark: true },
    ],
    ["mobile", "窄屏适配检查", { op: "browser", mobile: true }],
    [
      "release",
      "代码与页面联合检查",
      source,
      { op: "browser", mobile: true, dark: true },
    ],
  ]),
  kit("data", "Data Toolkit", [
    ["paths", "多页面数据巡检", { op: "browser", input: "dataset" }],
    ["boundary", "代码边界样本", { op: "source", input: "samples" }],
    ["goal", "需求与代码检查", { op: "source", input: "requirement" }],
    ["business", "需求与业务回放", { op: "replay", input: "requirement" }],
  ]),
  kit("assert", "Assertion Toolkit", [
    ["coverage", "交互覆盖核验", browser, { op: "assert" }],
    [
      "verified",
      "提取已验证控件数",
      browser,
      { op: "measure", field: "verified" },
    ],
    [
      "gaps",
      "多视口采集缺口",
      { op: "browser", mobile: true },
      { op: "measure", field: "gaps" },
    ],
  ]),
  kit("http", "HTTP Toolkit", [
    ["probe", "本机 GET 响应检查", { op: "get", input: "target" }],
    ["pair", "GET 与页面检查", { op: "get" }, browser],
  ]),
  kit("quality", "Quality Toolkit", [
    ["journey", "代码检查与页面交互核验", source, browser, { op: "assert" }],
    ["mobile", "多页面窄屏交互核验", { op: "browser", mobile: true, input: "dataset" }, { op: "assert" }],
    ["dark", "暗色页面缺口统计", { op: "browser", dark: true, input: "target" }, { op: "measure", field: "gaps" }],
  ]),
  kit("performance", "Performance Toolkit", [
    ["load", "团队性能回归", { op: "load", input: "requirement" }],
    ["combined", "业务回放与性能回归", { op: "replay" }, { op: "load" }],
  ]),
];
// A local-only kit remains available with the current signed catalog.
// Never bring back a withdrawn network package from an older built-in list.
export function marketEntries(bundles?: Bundle[]) {
  if (!bundles?.length) return official;
  const remote = bundles.map(b => b.manifest);
  return [...remote, ...official.filter(m => m.id === "testos.quality" &&
    !remote.some(r => r.id === m.id))];
}
// Keep previous shipped releases here when a catalog entry changes. Local files
// can never publish a reserved ID, including an exact copy of a shipped package.
const priorReleases: Extension[] = [];
export const opKinds = {
  browser: "ui",
  source: "suite",
  get: "performance",
  load: "performance",
  replay: "regression",
  assert: "assertion",
  measure: "metric",
} as const;
export type Choice = { bundle: Bundle; recipe: Recipe };
export function compile(choice: Choice, quick: NonNullable<Step["quick"]>) {
  const { manifest, sha256 } = choice.bundle;
  const recipe = validate(manifest).recipes.find(
    (r) => r.id === choice.recipe.id,
  );
  ensure(recipe);
  const nodes: Step[] = [];
  for (const [i, p] of recipe.steps.entries()) {
    const node = step(opKinds[p.op], i);
    node.origin =
      manifest.id + "@" + manifest.version + "/" + recipe.id + "#" + sha256;
    if (i) node.after = [nodes[i - 1].id];
    if (p.op === "get") node.quick = { ...quick };
    if (p.op === "measure") node.metric = p.field;
    node.mobile = !!p.mobile;
    node.dark = !!p.dark;
    nodes.push(node);
  }
  nodes.push({
    ...step("report", nodes.length),
    after: [nodes[nodes.length - 1].id],
  });
  return order(nodes);
}

export type Slot = { current: Bundle; previous?: Bundle; enabled: boolean };
export type Action = "install" | "remove" | "toggle" | "rollback";
export function update(
  list: Slot[],
  candidate: Bundle,
  action: Action,
  expected?: string,
): Slot[] {
  const id = candidate.manifest.id;
  const old = list.find((s) => s.current.manifest.id === id);
  ensure(old?.current.sha256 === expected, "Refresh extensions");
  const others = list.filter((s) => s !== old);
  if (action === "install") {
    ensure(others.length < 32, "32 packages maximum");
    ensure(
      !old || newer(candidate.manifest.version, old.current.manifest.version),
      "Expected a newer version",
    );
    return [
      ...others,
      {
        current: candidate,
        enabled: old?.enabled ?? true,
        previous: old?.current,
      },
    ];
  }
  ensure(old);
  if (action === "remove") return others;
  if (action === "toggle")
    return [...others, { ...old, enabled: !old.enabled }];
  ensure(action === "rollback" && old.previous);
  return [
    ...others,
    { current: old.previous, previous: old.current, enabled: old.enabled },
  ];
}

export async function checked(value: unknown, external = false) {
  if (!external && value && typeof value === "object" && "signature" in value)
    return published(value);
  const bundle = await verify(value);
  if (bundle.manifest.id.startsWith("testos.")) {
    const builtIn = [...official, ...priorReleases].find(
      (p) =>
        p.id === bundle.manifest.id && p.version === bundle.manifest.version,
    );
    ensure(
      !external && builtIn && (await pack(builtIn)).sha256 === bundle.sha256,
      "Reserved ID",
    );
  }
  return bundle;
}
export async function readSlots(raw: string | null): Promise<Slot[]> {
  if (raw === null) return [];
  ensure(raw.length <= 2200000);
  const items: unknown = JSON.parse(raw);
  ensure(Array.isArray(items) && items.length <= 32);
  const seen = new Set<string>();
  const result: Slot[] = [];
  for (const s of items) {
    ensure(s && typeof s.enabled === "boolean");
    const current = await checked(s.current);
    const previous =
      s.previous === undefined ? undefined : await checked(s.previous);
    ensure(
      !seen.has(current.manifest.id) &&
        (!previous || previous.manifest.id === current.manifest.id),
    );
    seen.add(current.manifest.id);
    result.push({ current, previous, enabled: s.enabled });
  }
  return result;
}
