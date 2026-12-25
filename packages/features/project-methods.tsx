"use client";
import { useState } from "react";
import { readSamples } from "@testos/platform/sample-data";
import type { InputRef } from "@testos/platform/inputs";
import {
  FolderOpen,
  RefreshCw,
  Sparkles,
  Check,
  FileCode2,
} from "lucide-react";
import { translate as tr } from "@testos/i18n";
import type {
  ProjectRead,
  StudioHost,
  CasePreview,
  CheckExample,
  LocalCheck,
} from "@testos/platform/workflow";

type Plan = NonNullable<StudioHost["suite"]>;
const btn = "button button-secondary";

export function nodeEntryGap(p: ProjectRead) {
  if (!p.summary.unmatchedNode) return "";
  const tools = p.summary.frameworks?.join(", ");
  return (tools ? tr("项目包含") + " " + tools + " · " : "") +
    p.summary.unmatchedNode + " " +
    tr("个候选文件未确认使用 node:test，已排除。请用原项目的测试命令核对这些文件。");
}
type Props = {
  project: ProjectRead;
  suggestPlan: () => void;
  inputs?: InputRef[];
  extract: () => void;
  createPlan: () => void;
  plan?: Plan;
  choose: (plan: Plan | undefined) => void;
  refresh: () => void;
  replace: () => void;
  prepare: () => void;
  busy: (state: boolean) => void;
};
export function ProjectMethods({
  project: p,
  inputs,
  extract,
  createPlan,
  suggestPlan,
  plan,
  choose,
  refresh,
  replace,
  prepare,
  busy,
}: Props) {
  const [error, fail] = useState("");
  const [target, setTarget] = useState(0);
  const [logicIndex, pickLogic] = useState(0);
  const [raw, setRaw] = useState("");
  const logic = p.checks?.logic?.[logicIndex];
  const requirementRef = inputs?.find(
    (r) => r.kind === "requirement",
  )?.description;
  const dataRef = inputs?.find((r) => r.kind === "samples")?.code;
  const imported = dataRef ? readSamples(dataRef) : undefined;
  const [requirement, write] = useState(requirementRef || "");
  const inventory = p.checks?.inventory;
  const [preview, stage] = useState<CasePreview>();
  const [examples, setExamples] = useState<CheckExample[]>([]);
  const [values, setValues] = useState<Record<string, string>>({});
  const [extra, setExtra] = useState(!!dataRef);
  const selected = p.checks?.targets[target],
    saved = p.checks?.saved;
  function reset() {
    if (plan?.method === "logic") choose(undefined);
    stage(undefined);
    setExamples([]);
    setValues({});
    fail("");
  }
  async function request(fn: () => Promise<void>) {
    busy(true);
    fail("");
    try {
      await fn();
    } catch (e) {
      fail(e instanceof Error ? e.message : String(e));
    } finally {
      busy(false);
    }
  }
  function usePlan(check: LocalCheck) {
    void request(async () => choose(await p.prepare!(check)));
  }
  function suggest() {
    void request(async () => {
      const response = await p.suggest!(
        selected!,
        requirement,
        preview?.digest,
      );
      if ("cases" in response) {
        stage(undefined);
        setExamples(response.cases);
      } else stage(response);
    });
  }
  const method = plan?.method ?? (plan ? "suite" : "");
  const numeric = selected?.result==="integer";
  const mismatch=!!imported && (typeof imported[0].expected==="number")!==numeric;
  const samples =
    selected?.probes.flatMap((input) =>
      values[input] && (!numeric || /^-?\d+$/.test(values[input]) && Math.abs(Number(values[input]))<=1e15+1)
        ? [{ input, expected: numeric ? Number(values[input]) : values[input] === "true", basis: requirement }]
        : [],
    ) ?? [];
  return (
    <section className="project-methods">
      <div className="project-path">
        <strong>
          <FolderOpen size={16} />
          {p.name}
        </strong>
        <code>{p.root}</code>
        <div>
          <button onClick={replace}>{tr("更换项目")}</button>
          {p.rescan && (
            <button onClick={refresh}>
              <RefreshCw size={13} />
              {tr("重新扫描")}
            </button>
          )}
          {!inputs?.some((i) => i.kind === "project") && p.checks && (
            <button onClick={extract}>{tr("提取工程节点")}</button>
          )}
        </div>
      </div>
      <div className="wf-discovery">
        <strong>
          {inventory?.fastapi ? "Python · FastAPI" : tr("项目分析")}
        </strong>
        <small>
          {tr("扫描文件")} {p.files} · {tr("Python / JSON 语法")} {p.summary.checked} ·{" "}
          {tr("候选测试文件")} {p.summary.tests}
          {p.summary.runnable !== undefined && <> · {tr("纳入回放")} {p.summary.runnable}</>}
        </small>
        {!!p.summary.unmatchedNode && <small className="node-issue">{nodeEntryGap(p)}</small>}
        {inventory && (
          <details>
            <summary>
              {tr("API 路由声明")} · {inventory.total}　HTTP ·{" "}
              {Math.min(100, inventory.http.length)}
              {inventory.http.length > 100 ? "+" : ""}
            </summary>
            <small>
              {tr(
                "仅统计可识别的静态声明，路径不含挂载前缀。未请求接口，HTTP 文件不参与回放。",
              )}
            </small>
            {inventory.routes.map((r, i) => (
              <div key={i}>
                <b>{r.method}</b> {r.path || "…"}{" "}
                <small>
                  {r.file}:{r.line}
                </small>
              </div>
            ))}
            {inventory.total > 100 && <small>{tr("仅列出前 100 条")}</small>}
            {inventory.http.slice(0, 100).map((r) => (
              <div key={r.file}>{r.file}</div>
            ))}
          </details>
        )}
        {!p.suite && !p.summary.unmatchedNode && (
          <small>
            {p.summary.tests
              ? tr("已有测试未能生成执行计划。请查看扫描详情。")
              : tr("没有可回放的自动化测试。源码分析无需测试文件。")}
          </small>
        )}
        {p.prepare && !!p.summary.checked && !plan && !imported && (
          <button className="button button-primary" onClick={createPlan}>
            {tr("生成源码分析工作流")}
          </button>
        )}
        <button className={btn} onClick={suggestPlan}>
          <Sparkles size={14} />
          {tr("用项目摘要起草计划")}
        </button>
      </div>
      {p.checks?.staticHints === null && (
        <small>{tr("静态提示不可用，语法检查仍可使用")}</small>
      )}
      {!!p.checks?.staticHints?.checked && (
        <details
          className="source-hints"
          open={!!p.checks.staticHints.issues.length}
        >
          <summary>
            {tr("Python 静态提示")} · {p.checks.staticHints.issues.length}
            {p.checks.staticHints.issues.length === 50 ? "+" : ""}
          </summary>
          <small>
            {tr("已分析")} {p.checks.staticHints.checked} · {tr("复用缓存")}{" "}
            {p.checks.staticHints.reused} · {tr("仅供复核")}
          </small>
          {p.checks.staticHints.issues.map((r, i) => (
            <p key={i}>
              {r.file}:{r.line} ·{" "}
              {tr(
                (
                  {
                    mutable_default: "可变默认参数",
                    duplicate_key: "重复的字典键",
                    unreachable: "不可达语句",
                  } as Record<string, string>
                )[r.kind] || r.kind,
              )}
            </p>
          ))}
        </details>
      )}
      {p.incomplete && (
        <p className="node-issue">
          {tr("扫描不完整")} · {p.limits.join(" · ")}
        </p>
      )}
      {!!p.summary.total && (
        <p className="node-issue">
          {tr("发现问题")} · {p.summary.total}
        </p>
      )}
      {!p.suite && !plan && !!p.summary.checked && !saved && !imported ? (
        <div className="source-recommend">
          <strong>{tr(logic?"无测试文件也能检查函数":"仅做语法检查")}</strong>
          <small>
            {tr("无需测试文件。语法检查不执行代码，也不能验证业务正确性。")}
          </small>
          <button className={btn} onClick={() => usePlan({ method: "syntax" })}>
            {tr("仅检查语法")}
          </button>
          {!!p.checks?.targets.length && (
            <button
              className={btn}
              onClick={() => {
                setExtra(true);
                requestAnimationFrame(() =>
                  document
                    .querySelector(
                      ".wf-document:not([hidden]) .project-methods .wf-boundaries",
                    )
                    ?.scrollIntoView({ block: "nearest" }),
                );
              }}
            >
              {tr("根据需求补充边界样本")}
            </button>
          )}
        </div>
      ) : null}
      <strong>{tr("测试方式")}</strong>
      {!imported && p.prepare && !!p.summary.checked && !!plan && (
        <button
          className={btn}
          aria-pressed={method === "analysis"}
          onClick={() => usePlan({ method: "analysis" })}
        >
          {tr("源码分析")}
        </button>
      )}
      {p.suite && !imported && (
        <button
          className={btn}
          aria-pressed={method === "suite"}
          onClick={() => choose(p.suite!)}
        >
          {method === "suite" && <Check size={15} />}
          {tr("运行已有测试")}
        </button>
      )}
      {saved && !imported && (
        <div className="project-rule">
          <strong>{tr("本地独立规则")}</strong>
          <small>
            {saved.source} · {saved.rule.function} · acceptance.json
          </small>
          <p>{saved.rule.criterion}</p>
          <small>{tr("来自项目的规则草案，请核对后再采用。")}</small>
          <code>
            x {saved.rule.comparison} {saved.rule.threshold} · {tr("输入")}{" "}
            {saved.probes.join(", ")}
          </code>
          <button
            className={btn}
            data-missing={!plan}
            aria-pressed={method === "saved"}
            onClick={() => usePlan({ method: "saved", saved })}
          >
            {method === "saved" && <Check size={15} />}
            {tr("采用规则并生成边界检查")}
          </button>
        </div>
      )}
      {!imported &&
        p.prepare &&
        !!p.summary.checked &&
        !!(p.suite || plan || saved) && (
          <button
            className={btn}
            aria-pressed={method === "syntax"}
            data-missing={!plan && !saved}
            onClick={() => usePlan({ method: "syntax" })}
          >
            <FileCode2 size={15} />
            {tr("仅检查语法")}
          </button>
        )}
      {p.document && !imported && (
        <button
          className={btn}
          aria-pressed={method === "document"}
          onClick={() => choose(p.document!)}
        >
          {tr("回放文档示例")}
        </button>
      )}
      {plan && (!imported || method === "examples") && (
        <div className="project-selection">
          <strong>
            <Check size={15} /> {tr("已选择")} · {plan.title}
          </strong>
          <span className="wf-cases">{plan.detail}</span>
          <button className={btn} onClick={prepare}>
            {tr(method === "suite" ? "审查并运行固定测试" : "预览检查范围")}
          </button>
        </div>
      )}
      {imported && !selected && (
        <p role="alert">{tr("未找到可补充整数边界样本的函数。")}</p>
      )}
      {!!p.checks && !!selected && (
        <details
          className="wf-boundaries"
          open={extra}
          onToggle={(e) => setExtra(e.currentTarget.open)}
        >
          <summary>{tr("根据需求补充边界样本")}</summary>
          <small>
            {tr("支持单参数 Python 整数比较、加减和乘法。样本仅用于寻找反例。")}
          </small>
          <label>
            {tr("目标函数")}
            <select
              value={target}
              onChange={(e) => {
                setTarget(Number(e.target.value));
                reset();
              }}
            >
              {p.checks.targets.map((fn, i) => (
                <option key={i} value={i}>
                  {fn.source} · {fn.function} → {fn.result==="integer"?"int":"bool"}
                </option>
              ))}
            </select>
          </label>
          {!requirementRef && !!p.checks.rules.length && (
            <label>
              {tr("候选需求")}
              <select
                value=""
                onChange={(e) => {
                  if (e.target.value) {
                    write(p.checks!.rules[Number(e.target.value)].text);
                    reset();
                  }
                }}
              >
                <option value="">{tr("从项目文档中选取")}</option>
                {p.checks.rules.map((rule, i) => (
                  <option key={i} value={i}>
                    {rule.source}:{rule.line} · {rule.text}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label>
            {tr("脱敏需求")}
            <textarea
              rows={3}
              maxLength={1000}
              value={requirement}
              readOnly={!!requirementRef}
              onChange={(e) => {
                write(e.target.value);
                reset();
              }}
            />
          </label>
          {!!requirement.trim() && (
            <>
              {p.suggest && !imported && !numeric && (
                <>
                  {preview && (
                    <div className="project-rule">
                      <strong>{preview.model}</strong>
                      <code>{preview.endpoint}</code>
                      <code>{JSON.stringify(preview.payload)}</code>
                      <small>
                        {tr("确认后才会发送以上内容，可能产生模型费用。")}
                      </small>
                    </div>
                  )}
                  <button className={btn} onClick={suggest}>
                    <Sparkles size={14} />
                    {tr(preview ? "确认调用模型" : "预览 AI 补测请求")}
                  </button>
                </>
              )}
              {imported ? (
                <div className="project-rule bound-samples">
                  <strong>
                    {tr("已绑定")} · {tr("测试数据")}
                  </strong>
                  {imported.map((v) => (
                    <code key={v.input}>
                      {v.input} → {String(v.expected)}
                    </code>
                  ))}
                </div>
              ) : examples.length > 0 ? (
                <>
                  {examples.map((c) => (
                    <p key={c.input}>
                      {c.input} → {String(c.expected)} · {c.basis}
                    </p>
                  ))}
                  <button className={btn} onClick={() => setExamples([])}>
                    {tr("改为手动填写")}
                  </button>
                </>
              ) : (
                <>
                  <small>{tr("也可以手动指定每个输入的预期结果。")}</small>
                  {selected.probes.map((v) => (
                    <label className="project-probe" key={v}>
                      {v}
                      {numeric ? <input type="text" placeholder={tr("整数预期")} value={values[v]||""}
                        onChange={e=>setValues({...values,[v]:e.target.value})}/> : <select
                        value={values[v] || ""}
                        onChange={(e) =>
                          setValues({ ...values, [v]: e.target.value })
                        }
                      >
                        <option value="">{tr("预期")}</option>
                        <option>true</option>
                        <option>false</option>
                      </select>}
                    </label>
                  ))}
                </>
              )}
              {mismatch && <p role="alert">{tr("样本预期类型与目标函数不匹配")}</p>}
              <button
                className={btn}
                disabled={mismatch || !imported &&
                  !examples.length &&
                  samples.length !== selected.probes.length
                }
                onClick={() =>
                  usePlan({
                    method: "examples",
                    target: selected,
                    requirement,
                    cases: imported
                      ? imported.map((v) => ({ ...v, basis: requirement }))
                      : examples.length
                        ? examples
                        : samples,
                  })
                }
              >
                {tr("核对并采用样本")}
              </button>
            </>
          )}
        </details>
      )}
      {logic && !dataRef && p.prepare && (
        <details className="wf-logic">
          <summary>{tr("函数逻辑检查")} · {p.checks?.logic?.length}</summary>
          <small>{tr("仅解释受支持的表达式，不运行项目。请按独立需求填写预期。")}</small>
          <label>{tr("目标函数")}
            <select value={logicIndex} onChange={e=>{pickLogic(Number(e.target.value));setRaw("");reset()}}>
              {p.checks?.logic?.map((t,i)=><option key={i} value={i}>
                {t.source} · {t.function}({t.params.join(", ")})
              </option>)}
            </select>
          </label>
          <small>{logic.language} · {tr(logic.language==="Python"?"可用整数、布尔值、字符串、数组和对象":"仅限整数参数的单个比较或算术表达式")}</small>
          <label>{tr("测试需求")}
            <textarea value={requirement} maxLength={1000} readOnly={!!requirementRef}
              onChange={e=>{write(e.target.value);reset()}}/>
          </label>
          <label>{tr("公开样本")} · JSON
            <textarea className="wf-logic-cases" spellCheck={false} maxLength={8192} value={raw}
              placeholder={JSON.stringify([{args:logic.params.map((_,i)=>i+1),expected:true}])}
              onChange={e=>{setRaw(e.target.value);reset()}}/>
          </label>
          <small>{tr("range 可选，按参数下标、起点、终点展开，同一预期，最多 32 组。")}</small>
          <code>{JSON.stringify({args:logic.params.map(()=>0),range:[0,1,3],expected:true})}</code>
          <small>{tr("仅使用公开样本。数据将保存在计划中，请勿导入敏感信息。")}</small>
          <button className={btn} disabled={!requirement.trim()||!raw.trim()}
            onClick={()=>usePlan({method:"logic",target:logic,requirement,raw})}>
            {tr("核对并采用逻辑样本")}
          </button>
        </details>
      )}
      {error && <p role="alert">{error}</p>}
      <details>
        <summary>{tr("扫描详情")}</summary>
        {p.summary.issues.map((item, i) => (
          <p key={i}>
            {item.file}:{item.line ?? "—"} · {item.kind}
          </p>
        ))}
        {!!p.summary.missing.length && (
          <p>
            {tr("缺少断言线索，待复核")} · {p.summary.missing.join(", ")}
          </p>
        )}
        {p.gaps.slice(0, 8).map((gap, i) => (
          <p key={i}>{String(gap)}</p>
        ))}
        {p.checks?.rules.map((r, i) => (
          <p key={i}>
            {r.source}:{r.line} · {r.text}
          </p>
        ))}
        {!selected && <small>{tr("未找到可补充整数边界样本的函数。")}</small>}
      </details>
    </section>
  );
}
