import { useEffect, useState } from "react";
import { translate as tr } from "@testos/i18n";
import {
  accepts,
  bindInput,
  inputLabels,
  type InputKind,
} from "@testos/platform/inputs";
import { parseSteps, step, type Step } from "@testos/platform/workflow";
import { PageDataEditor, RequirementEditor } from "./source-import";
import { DataEditor } from "./data-editor";
import { readSamples, sampleKey } from "@testos/platform/sample-data";
import { X, Trash2 } from "lucide-react";

export type LooseInput = {
  id: string;
  kind: InputKind;
  value: string;
  description: string;
  targets?:string[];
  version?:number;
};
export function newInput(kind: InputKind, n?: Step): LooseInput {
  return {
    id: crypto.randomUUID(),
    kind,
    value:
      kind === "samples" || kind === "project"
        ? ""
        : kind === "criterion"
          ? String(n?.minimum ?? 0)
          : kind === "target"
            ? n?.url || ""
            : kind === "dataset"
              ? (n?.pages || []).join(" ")
              : "REQ-" + crypto.randomUUID().slice(0, 8).toUpperCase(),
    description: "",
  };
}
export function draftSource(d: LooseInput) {
  const node = step(
    d.kind === "project" || d.kind === "samples"
      ? "suite"
      : d.kind === "criterion"
        ? "assertion"
        : "ui",
    0,
  );
  node.id = d.id;
  if (d.kind === "target") node.url = d.value.trim();
  if (d.kind === "dataset")
    node.pages = d.value.trim().split(/\s+/).filter(Boolean);
  if (d.kind === "criterion")
    node.minimum = d.value.trim() === "" ? -1 : Number(d.value);
  const ref = {
    id: d.id,
    kind: d.kind,
    version: d.version ?? 1,
    ...(d.kind === "project" || d.kind === "samples" ? { code: d.value } : {}),
    ...(d.kind === "requirement"
      ? { code: d.value.trim(), description: d.description.trim() }
      : {}),
  };
  return { node, ref, uses: [] as Step[] };
}
export function applyInput(d: LooseInput, nodes: Step[], id: string) {
  const target = nodes.find((n) => n.id === id);
  if (
    !target ||
    !accepts(target, d.kind) ||
    target.inputs?.some((i) => i.kind === d.kind)
  )
    throw Error(tr("请选择未绑定同类输入的兼容节点"));
  const source = draftSource(
    d.kind === "samples" ? { ...d, value: sampleKey(readSamples(d.value)) } : d,
  );
  if (d.kind === "requirement" && !d.description.trim())
    throw Error(tr("请填写需求简述"));
  return parseSteps(
    nodes.map((n) =>
      n === target ? bindInput(n, source.ref, source.node) : n,
    ),
  );
}
export function LooseEditor({
  item,
  projectPanel, unsupported,
  nodes,
  target,
  update,
  connect,
  close,
  remove,
}: {
  item: LooseInput;
  projectPanel?: React.ReactNode;
  unsupported?:boolean;
  nodes: Step[];
  target: string;
  update: (d: LooseInput) => void;
  connect: (id: string) => void;
  close: () => void;
  remove: () => void;
}) {
  const choices = nodes.filter(
    (n) =>
      accepts(n, item.kind) && !n.inputs?.some((i) => i.kind === item.kind),
  );
  const [selected, pick] = useState(
    choices.find((n) => n.id === target)?.id || choices[0]?.id || "",
  );
  const [error, warn] = useState("");
  useEffect(() => {
    warn("");
  }, [item, selected]);
  const k = item.kind;
  const dest =
    choices.find((n) => n.id === selected)?.id || choices[0]?.id || "";
  return (
    <>
      <header className="node-header">
        <strong>{tr(inputLabels[k])}</strong>
        <button aria-label={tr("关闭")} onClick={close}>
          <X size={16} />
        </button>
      </header>
      <div className="node-scroll">
        <section className="input-editor loose-form">
          <small>{item.targets?.length?tr("已连线，请补全并应用输入"):tr("可先连线，再填写参数")}</small>
          {k==="samples"&&unsupported&&<p role="status">{tr("没有支持的整数表达式。可改用源码分析或项目已有测试。")}</p>}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if(e.currentTarget.querySelector('.mapping-grid, [data-loading=true]')){warn(tr("请应用或取消映射"));return}
              try {
                connect(item.targets?.[0] || dest);
              } catch (e) {
                warn(tr(e instanceof Error ? e.message : String(e)));
              }
            }}
          >
            {k === "project" ? (
              projectPanel
            ) : k === "samples" ? (
              <DataEditor
                value={item.value}
                change={(value) => update({ ...item, value })}
              />
            ) : k === "dataset" ? (
              <PageDataEditor value={item.value} change={value=>update({...item,value})}/>
            ) : (
              <label>
                {tr(
                  {
                    requirement: "需求编号",
                    target: "本机网址",

                    criterion: "至少验证交互次数",
                  }[k],
                )}
                <input
                  required
                  name="value"
                  type={k === "criterion" ? "number" : "text"}
                  min={0}
                  max={40}
                  maxLength={k === "requirement" ? 64 : 1024}
                  placeholder={
                    k === "target"
                        ? "http://127.0.0.1:8080/"
                        : ""
                  }
                  value={item.value}
                  onChange={(e) => update({ ...item, value: e.target.value })}
                />
              </label>
            )}
            {k==="requirement" && <RequirementEditor value={item.description} change={description=>update({...item,description})}/>}
            {k==="criterion" && <small>{tr("仅引用 UI 断言规则 ui.v1，不批准发布。")}</small>}
            {k==="target" && <small>{tr("更换目标将清除原页面、资源和交互选择")}</small>}
            {item.targets?.length ? <>
                <small>{tr("已连接")} · {nodes.filter(n=>item.targets?.includes(n.id)).map(n=>n.alias||String(nodes.indexOf(n)+1)).join(", ")}</small>
                <button className="button button-primary" type="submit">{tr("应用输入")}</button>
              </> : choices.length ? (
              <>
                <label>
                  {tr("绑定到")}
                  <select value={dest} onChange={(e) => pick(e.target.value)}>
                    {choices.map((n) => (
                      <option key={n.id} value={n.id}>
                        {nodes.indexOf(n) + 1} ·{" "}
                        {n.alias ||
                          tr(
                            {
                              suite: "代码测试", verification: "联合验证",
                              ui: "UI 自动巡检",
                              performance: "性能测试",
                              regression: "业务回归",
                              assertion: "UI 验收断言",
                              metric: "提取巡检指标",
                              report: "汇总报告",
                            }[n.kind],
                          )}
                      </option>
                    ))}
                  </select>
                </label>
                <button
                  disabled={k === "project" && !item.value}
                  className="button button-primary"
                >
                  {tr("绑定到节点")}
                </button>
              </>
            ) : (
              <p>
                {tr(
                  k === "criterion"
                    ? "请先添加 UI 验收断言"
                    : k === "project" || k === "samples"
                      ? "请先添加代码测试"
                      : k === "target"
                        ? "请先添加网站巡检或本机性能测量"
                        : k === "requirement"
                          ? "请先添加测试步骤"
                          : "请先添加 UI 自动巡检",
                )}
              </p>
            )}
            {error && <p role="alert">{error}</p>}
          </form>
        </section>
      </div>
      <footer className="node-footer">
        <button className="node-delete" onClick={remove}>
          <Trash2 size={15} />
          {tr("删除节点")}
        </button>
        <button className="button button-secondary" onClick={close}>
          {tr("完成")}
        </button>
      </footer>
    </>
  );
}
