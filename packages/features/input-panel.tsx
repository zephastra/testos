import { useState, useEffect, useRef } from "react";
import { PageDataEditor, RequirementEditor } from "./source-import";
import { DataEditor } from "./data-editor";
import { readSamples, sampleKey } from "@testos/platform/sample-data";
import { Cable, Plus, Unlink } from "lucide-react";
import { translate as tr } from "@testos/i18n";
import { parseSteps, type Step } from "@testos/platform/workflow";
import {
  inputKindsFor,
  bindInput,
  detach,
  editInputs,
  inputLabels,
  sources,
  valueOfInput,
  type InputKind,
  type InputRef,
} from "@testos/platform/inputs";

export function InputPanel({
  node,
  nodes,
  edit,
  goal,
  request,
  project,
  selectProject,
  fixed,
}: {
  node: Step;
  project?: string;
  selectProject: () => void;
  fixed?: InputKind;
  nodes: Step[];
  edit: (n: Step[]) => void;
  goal: string;
  request?: { id: string; kind: InputKind };
}) {
  const [kind, choose] = useState<InputKind>("requirement");
  const [issue, warn] = useState("");
  const [rows, write] = useState("");
  const box = useRef<HTMLDetailsElement>(null);
  const all = sources(nodes);
  const choices = inputKindsFor(node);
  const type = fixed ?? (choices.includes(kind) ? kind : choices[0]);
  const ref = node.inputs?.find((i) => i.kind === type);
  const pages=node.pages?.join("\n")||"";
  useEffect(()=>{
    write(type==="samples"?ref?.code||"":type==="requirement"?ref?.description||"":type==="dataset"?pages:"");
    warn("");
  },[node.id,type,ref?.id,ref?.version,ref?.code,ref?.description,pages]);
  const related = all.find((s) => s.ref.id === ref?.id);
  useEffect(() => {
    if (request?.id === node.id && box.current) {
      choose(request.kind);
      warn("");
      box.current.open = true;
      requestAnimationFrame(() =>
        box.current?.scrollIntoView({ block: "nearest" }),
      );
    }
  }, [request, node.id]);
  if (!choices.length) return null;
  function apply(next: Step[]) {
    try {
      parseSteps(next);
      warn("");
      edit(next);
    } catch (e) {
      warn(tr(e instanceof Error ? e.message : String(e)));
    }
  }
  function save(data: FormData) {
    let next: Step[] = nodes;
    let source = node;
    let input: InputRef = {
      kind: type,
      id: ref?.id || crypto.randomUUID(),
      version: (ref?.version || 0) + 1,
    };
    const value = String(data.get("value") || "").trim();
    if (type === "project" || type === "samples") {
      try {
        input.code =
          type === "project" ? project : sampleKey(readSamples(value));
      } catch (e) {
        warn(tr((e as Error).message));
        return;
      }
    } else if (type === "requirement") {
      if(!rows.trim()){warn(tr("请填写需求简述"));return}
      input = {
        ...input,
        code: value,
        description: String(data.get("description") || "").trim(),
      };
    } else {
      const patch =
        type === "dataset"
          ? { pages: value.split(/\s+/).filter(Boolean) }
          : type === "target"
            ? { url: value }
            : { minimum: Number(value) };
      next = editInputs(nodes, node.id, patch);
      source = next.find((n) => n.id === node.id)!;
      if (ref) {
        apply(next);
        return;
      }
    }
    apply(
      next.map((n) =>
        n.id === node.id || n.inputs?.some((r) => r.id === ref?.id)
          ? bindInput(n, input, source)
          : n,
      ),
    );
  }
  const alternatives = all.filter(
    (s) => s.ref.kind === type && s.ref.id !== ref?.id,
  );
  return (
    <details
      open={fixed ? true : undefined}
      className="node-advanced input-editor"
      ref={box}
    >
      <summary>
        {tr("输入节点")} · {node.inputs?.length || 0}
      </summary>
      {!fixed && (
        <div className="in-choices">
          {choices.map((k) => (
            <button
              type="button"
              key={k}
              data-type={k}
              aria-pressed={type === k}
              onClick={() => {
                choose(k);
                warn("");
              }}
            >
              {tr(inputLabels[k])}
              {node.inputs?.some((r) => r.kind === k) ? " ✓" : ""}
            </button>
          ))}
        </div>
      )}
      {ref && (
        <small>
          {tr("已绑定")} · v{ref.version} · {tr("使用节点数")}{" "}
          {related?.uses.length} · {ref.id.slice(0, 8)}
        </small>
      )}
      <form
        key={JSON.stringify([type, ref, node.url, node.pages, node.minimum])}
        onSubmit={(e) => {
          e.preventDefault();
          if(e.currentTarget.querySelector('.mapping-grid, [data-loading=true]')){warn(tr("请应用或取消映射"));return}
          save(new FormData(e.currentTarget));
        }}
      >
        {type === "project" ? (
          <>
            <small>
              {project
                ? tr("当前工程快照") + " · " + project.slice(0, 10)
                : tr("请重新选择工程目录")}
            </small>
            <button
              type="button"
              className="button button-secondary"
              onClick={selectProject}
            >
              {tr("选择工程目录")}
            </button>
          </>
        ) : type === "samples" ? (
          <DataEditor value={rows} change={write} />
        ) : type === "requirement" ? (
          <>
            <label>
              {tr("需求编号")}
              <input
                name="value"
                required
                maxLength={64}
                placeholder="REQ-023"
                defaultValue={ref?.code || goal || "REQ-"+node.id.slice(0,8).toUpperCase()}
              />
            </label>
            <RequirementEditor value={rows} change={write}/>
          </>
        ) : type === "dataset" ? (
          <PageDataEditor value={rows} change={write}/>
        ) : type === "target" ? (
          <>
            <label>
              {tr("本机网址")}
              <input
                required
                type="url"
                name="value"
                defaultValue={node.url}
                placeholder="http://127.0.0.1:3001/"
              />
            </label>
            <small>
              {tr("更换网址会清空关联节点的页面、资源和交互选择。")}
            </small>
          </>
        ) : (
          <>
            <label>
              {tr("至少验证交互次数")}
              <input
                required
                name="value"
                type="number"
                min={0}
                max={40}
                defaultValue={node.minimum ?? 0}
              />
            </label>
            <small>{tr("仅引用 UI 断言规则 ui.v1，不批准发布。")}</small>
          </>
        )}
        <button
          disabled={type === "project" && !project}
          className="button button-secondary"
          type="submit"
        >
          <Plus size={14} />
          {tr(ref ? "更新共享输入" : "提取为输入节点")}
        </button>
      </form>
      {!fixed && !!alternatives.length && (
        <label>
          <Cable size={14} />
          {tr("引用已有输入")}
          <select
            value=""
            onChange={(e) => {
              const a = alternatives.find((s) => s.ref.id === e.target.value);
              if (a)
                apply(
                  nodes.map((n) =>
                    n.id === node.id ? bindInput(n, a.ref, a.node) : n,
                  ),
                );
            }}
          >
            <option value="">—</option>
            {alternatives.map((a) => (
              <option key={a.ref.id} value={a.ref.id}>
                {valueOfInput(a.node, a.ref)?.slice(0, 48)} · v{a.ref.version}
              </option>
            ))}
          </select>
        </label>
      )}
      {ref && (
        <button
          type="button"
          className="button button-secondary"
          onClick={() =>
            edit(nodes.map((n) => (n === node ? detach(n, type) : n)))
          }
        >
          <Unlink size={14} />
          {tr(
            type === "samples" || type === "requirement"
              ? "解除引用"
              : "解除引用，保留本地参数",
          )}
        </button>
      )}
      {issue && <p role="alert">{issue}</p>}
    </details>
  );
}
