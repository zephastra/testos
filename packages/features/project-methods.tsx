"use client";
import { useState } from "react";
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
type Props = {
  project: ProjectRead;
  plan?: Plan;
  choose: (plan: Plan) => void;
  refresh: () => void;
  replace: () => void;
  prepare: () => void;
  busy: (state: boolean) => void;
};
export function ProjectMethods({
  project: p,
  plan,
  choose,
  refresh,
  replace,
  prepare,
  busy,
}: Props) {
  const [error, fail] = useState("");
  const [target, setTarget] = useState(0);
  const [requirement, write] = useState("");
  const [preview, stage] = useState<CasePreview>();
  const [examples, setExamples] = useState<CheckExample[]>([]);
  const [values, setValues] = useState<Record<string, string>>({});
  const [extra, setExtra] = useState(false);
  const selected = p.checks?.targets[target],
    saved = p.checks?.saved;
  function reset() {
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
  const samples =
    selected?.probes.flatMap((input) =>
      values[input]
        ? [{ input, expected: values[input] === "true", basis: requirement }]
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
        </div>
      </div>
      <small>
        {tr("扫描文件")} {p.files} · {tr("语法检查")} {p.summary.checked} ·{" "}
        {tr("测试文件")} {p.summary.tests}
      </small>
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
      {!p.suite && !plan && (
        <p className="node-issue">
          {p.summary.tests
            ? tr("已有测试未能生成执行计划。请查看扫描详情。")
            : tr("未发现测试文件。请选择下方可用的检查方式。")}
        </p>
      )}
      <strong>{tr("测试方式")}</strong>
      {p.suite && (
        <button
          className={btn}
          aria-pressed={method === "suite"}
          onClick={() => choose(p.suite!)}
        >
          {method === "suite" && <Check size={15} />}
          {tr("运行已有测试")}
        </button>
      )}
      {saved && (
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
      {p.prepare && !!p.summary.checked && (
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
      {p.document && (
        <button
          className={btn}
          aria-pressed={method === "document"}
          onClick={() => choose(p.document!)}
        >
          {tr("回放文档示例")}
        </button>
      )}
      {plan && (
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
      {!!p.checks && !!selected && (
        <details open={extra} onToggle={(e) => setExtra(e.currentTarget.open)}>
          <summary>{tr("根据需求补充边界样本")}</summary>
          <small>
            {tr("适用于单参数 Python 整数比较。补充样本仅用于寻找反例。")}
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
                  {fn.source} · {fn.function}
                </option>
              ))}
            </select>
          </label>
          {!!p.checks.rules.length && (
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
              onChange={(e) => {
                write(e.target.value);
                reset();
              }}
            />
          </label>
          {!!requirement.trim() && (
            <>
              {p.suggest && (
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
              {examples.length > 0 ? (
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
                      <select
                        value={values[v] || ""}
                        onChange={(e) =>
                          setValues({ ...values, [v]: e.target.value })
                        }
                      >
                        <option value="">{tr("预期")}</option>
                        <option>true</option>
                        <option>false</option>
                      </select>
                    </label>
                  ))}
                </>
              )}
              <button
                className={btn}
                disabled={
                  !examples.length && samples.length !== selected.probes.length
                }
                onClick={() =>
                  usePlan({
                    method: "examples",
                    target: selected,
                    requirement,
                    cases: examples.length ? examples : samples,
                  })
                }
              >
                {tr("核对并采用样本")}
              </button>
            </>
          )}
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
