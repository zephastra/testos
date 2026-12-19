"use client";
import { useState } from "react";
import { translate as tr, useLocale } from "@testos/i18n";
type Metric = {
  name: string;
  mode: string;
  before: number | null;
  after: number | null;
  change: number | null;
  limit: number;
  status: string;
};
type Series = {
  gate: string;
  plan_hash: string;
  rounds: number;
  metrics: Metric[];
  warnings: string[];
  runs: {
    id: string;
    role: string;
    outcome: string;
    validity: string;
    version: string;
  }[];
};
type Analysis = {
  diagnosis: {
    findings: {
      observation: string;
      hypothesis: string;
      evidence_ids: string[];
    }[];
    gaps: string[];
    next_checks: string[];
  };
};
function parse(v: Series) {
  const text = (x: unknown) => typeof x === "string" && x.length < 1024;
  if (
    !v ||
    !["PASS", "BLOCK", "INCONCLUSIVE"].includes(v.gate) ||
    !Number.isInteger(v.rounds) ||
    !text(v.plan_hash) ||
    !Array.isArray(v.runs) ||
    v.runs.length > 100 ||
    !v.runs.every(
      (r) => r && [r.id, r.role, r.outcome, r.validity, r.version].every(text),
    ) ||
    !Array.isArray(v.metrics) ||
    v.metrics.length > 200 ||
    !v.metrics.every(
      (m) =>
        m &&
        [m.name, m.mode, m.status].every(text) &&
        Number.isFinite(m.limit) &&
        [m.before, m.after, m.change].every(
          (x) => x === null || Number.isFinite(x),
        ),
    ) ||
    !Array.isArray(v.warnings) ||
    !v.warnings.every(text)
  )
    throw Error(tr("对比文件格式无效"));
  return v;
}

export function PerformanceSeries({
  load,
  diagnose,
}: {
  load?: (repo: string) => Promise<Series>;
  diagnose?: (repo: string, language: string) => Promise<Analysis>;
}) {
  const [report, setReport] = useState<Series>();
  const [online, setOnline] = useState("");
  const [repo, setRepo] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [analysis, setAnalysis] = useState<Analysis>();
  const { locale } = useLocale();
  async function show(source: () => Promise<Series>, key = "") {
    setBusy(true);
    setError("");
    setReport(undefined);
    setAnalysis(undefined);
    setOnline("");
    try {
      setReport(parse(await source()));
      setOnline(key);
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  const percent = (n: number) => Number((100 * n).toFixed(3));
  return (
    <details
      className="card"
      style={{ padding: 16, marginBlock: 12, overflowWrap: "anywhere" }}
    >
      <summary style={{ cursor: "pointer", fontWeight: 650 }}>
        {tr("多轮性能对比")}
      </summary>
      <p>{tr("选择 comparison.json，本地查看不会上传文件。")}</p>
      <label className="decision-file">
        <span>{tr("导入性能对比")}</span>
        <input
          aria-label={tr("导入性能对比")}
          type="file"
          disabled={busy}
          accept=".json"
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (file)
              void show(async () => {
                if (file.size > 2000000) throw Error(tr("对比文件格式无效"));
                return JSON.parse(await file.text());
              });
          }}
        />
      </label>
      {load && (
        <div style={{ marginTop: 12 }}>
          <input
            aria-label={tr("仓库名称")}
            placeholder="owner/repository"
            disabled={busy}
            value={repo}
            onChange={(e) => setRepo(e.target.value)}
          />
          <button
            type="button"
            className="button button-secondary"
            disabled={busy || !repo.trim()}
            onClick={() => void show(() => load(repo.trim()), repo.trim())}
          >
            {tr("从已选基线对比")}
          </button>
        </div>
      )}
      {busy && <p role="status">{tr("正在处理")}</p>}
      {error && <p role="alert">{error}</p>}
      {report && (
        <>
          <h3>
            {report.gate} · {report.rounds} {tr("计划轮数")}
          </h3>
          <p>
            {online || tr("本地文件 · 未验证来源")} ·{" "}
            {report.plan_hash.slice(0, 12)}
          </p>
          <div style={{ overflowX: "auto" }}>
            <table
              style={{ width: "100%", textAlign: "left", whiteSpace: "nowrap" }}
            >
              <thead>
                <tr>
                  {["指标", "基线", "候选", "变化", "允许增幅", "判定"].map(
                    (h) => (
                      <th key={h}>{tr(h)}</th>
                    ),
                  )}
                </tr>
              </thead>
              <tbody>
                {report.metrics.map((m, i) => {
                  const rate = m.mode === "absolute";
                  const fmt = (x: number | null) =>
                    x === null
                      ? "—"
                      : rate
                        ? percent(x) + "%"
                        : x.toFixed(2) + " ms";
                  const unit = rate ? " pp" : "%";
                  return (
                    <tr key={i}>
                      <td>
                        metric-{i + 1} · {m.name}
                      </td>
                      <td>{fmt(m.before)}</td>
                      <td>{fmt(m.after)}</td>
                      <td>
                        {m.change === null ? "—" : percent(m.change) + unit}
                      </td>
                      <td>{percent(m.limit) + unit}</td>
                      <td>
                        <strong>{m.status}</strong>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p>{tr("各轮中位数 · pp 表示百分点")}</p>
          {report.warnings.map((w, i) => (
            <p key={i}>{w}</p>
          ))}
          <details>
            <summary>{tr("逐轮证据")}</summary>
            {report.runs.map((r, i) => (
              <p key={i}>
                {r.role} · {r.version} · {r.id} · {r.validity} / {r.outcome}
              </p>
            ))}
          </details>
          {online &&
            diagnose &&
            report.gate === "BLOCK" &&
            report.metrics.some((m) => m.status === "REGRESSION") && (
              <>
                <p>{tr("仅发送指标编号、汇总值和阈值，调用已配置的模型。")}</p>
                <button
                  type="button"
                  disabled={busy}
                  className="button button-secondary"
                  onClick={async () => {
                    setBusy(true);
                    setError("");
                    setAnalysis(undefined);
                    try {
                      setAnalysis(
                        await diagnose(
                          online,
                          locale === "en-US" ? "en" : "zh",
                        ),
                      );
                    } catch (e) {
                      setError(String(e));
                    } finally {
                      setBusy(false);
                    }
                  }}
                >
                  {tr("AI 分析性能退化")}
                </button>
              </>
            )}
          {analysis && (
            <div>
              {analysis.diagnosis.findings.map((f, i) => (
                <p key={i}>
                  {f.observation} · {f.hypothesis} · {f.evidence_ids.join(", ")}
                </p>
              ))}
              {[
                ...analysis.diagnosis.gaps,
                ...analysis.diagnosis.next_checks,
              ].map((s, i) => (
                <p key={i}>{s}</p>
              ))}
            </div>
          )}
        </>
      )}
    </details>
  );
}
