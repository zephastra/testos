"use client";
import { useState, type ReactNode } from "react";
import { ArrowUpRight, Download, Printer } from "lucide-react";
import { translate as tr, useLocale } from "@testos/i18n";
import {
  category,
  tally,
  type CheckLine,
  type ReportV1,
} from "@testos/platform/report";
import { ReportSummary } from "./panels";

const chapters = [
  "执行摘要",
  "测试范围与环境",
  "验收结果",
  "专业测试结果",
  "问题与风险",
  "覆盖与缺口",
  "AI 分析",
  "证据与追溯",
];
const types = ["pass", "fail", "skip", "unknown"] as const;
const labels = ["通过", "失败或受阻", "未执行", "无法判定"];
function section(n: number) {
  return String(n + 1).padStart(2, "0") + "   " + tr(chapters[n]);
}
function shown(v?: string) {
  return v || tr("未提供");
}
function exportReport(report: ReportV1, print: boolean) {
  // Export selected fields, never raw logs, embedded credentials or active markup.
  const { title, id, states, rows, scope, gaps, measurements, analysis } =
    report;
  const esc = (value: string) =>
    String(value)
      .replace(
        /(?:https?:\/\/|[A-Za-z]:[\\/]|\/(?:home|Users|tmp)\/)[^\s]+/gi,
        "[…]",
      )
      .replace(
        /(?:bearer\s+|(?:token|api[_-]?key|password|secret|authorization|cookie)\s*[:=]\s*)[^\s]+/gi,
        "[…]",
      )
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;");
  const table = (data: string[][]) =>
    data.length
      ? "<table>" +
        data
          .map(
            (row) =>
              "<tr>" +
              row.map((c) => "<td>" + esc(c) + "</td>").join("") +
              "</tr>",
          )
          .join("") +
        "</table>"
      : "<p>" + tr("暂无记录") + "</p>";
  const counts = tally(rows);
  const info = rows.filter((r) => category(r.status) === "fail");
  const unknown = rows.filter((r) =>
    ["unknown", "skip"].includes(category(r.status)),
  );
  const html =
    '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'"><title>' +
    esc(title) +
    "</title><style>body{font:14px/1.6 system-ui;color:#172135;margin:4% auto;padding:0 5%;max-width:1024px;overflow-wrap:anywhere}small,h2{color:#4054ab}h2{break-after:avoid;font-size:17px;margin-top:28px}table{width:100%;border-collapse:collapse;table-layout:fixed}tr{break-inside:avoid}td{vertical-align:top;padding:9px;border-bottom:1px solid #dbe1ed}tr:nth-child(odd){background:#f2f5fa}</style><small>TestOS · " +
    report.schema +
    "</small><h1>" +
    esc(title) +
    "</h1>" +
    [
      table([
        [states.join(" · "), tr("检查总数") + " " + rows.length],
        types.map((t, i) => tr(labels[i]) + " " + counts[t]),
      ]),
      table(scope),
      table([
        [tr("检查项"), tr("预期"), tr("实际"), tr("状态"), tr("依据")],
        ...rows.map((r) => [
          r.label,
          shown(r.expected),
          shown(r.observed),
          r.status,
          shown(r.source),
        ]),
      ]),
      table(measurements),
      table(info.map((r) => [r.label, r.status])),
      table([
        ...gaps.map((g) => [g]),
        ...unknown.map((r) => [r.label, r.status]),
      ]),
      table((analysis || []).map((a) => [a])),
      table([[tr("运行 ID"), id]]),
    ]
      .map((part, i) => "<h2>" + esc(section(i)) + "</h2>" + part)
      .join("");
  if (print) {
    const frame = document.createElement("iframe");
    frame.style.cssText =
      "position:fixed;top:0;left:-100vw;width:800px;height:1000px;border:0";
    frame.onload = () => {
      frame.contentWindow?.print();
      setTimeout(() => frame.remove(), 60000);
    };
    frame.srcdoc = html;
    document.body.appendChild(frame);
    return;
  }
  const a = document.createElement("a");
  a.download =
    "TestOS-report-" + new Date().toISOString().slice(0, 10) + ".html";
  a.href = URL.createObjectURL(
    new Blob([html], { type: "text/html;charset=utf-8" }),
  );
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 3000);
}

export function Dossier({
  data,
  inspect,
  action,
  extras,
  children,
  advice,
}: {
  data: ReportV1;
  inspect?: (id: number) => void;
  action?: ReactNode;
  extras?: ReactNode;
  children?: ReactNode;
  advice?: ReactNode;
}) {
  useLocale();
  const { id, title, states, rows, scope, measurements, gaps, analysis } = data;
  const counts = tally(rows);
  const [filter, pick] = useState("");
  const missing = rows.filter((r) =>
    ["skip", "unknown"].includes(category(r.status)),
  );
  const failed = rows.filter((r) => category(r.status) === "fail");
  const list = (lines: CheckLine[]) =>
    lines.map((r) => (
      <button
        className="ds-link"
        key={r.id}
        onClick={() => inspect?.(r.id)}
        disabled={!inspect}
      >
        <span>{r.label}</span>
        <b>{r.status}</b>
        <ArrowUpRight size={14} />
      </button>
    ));
  return (
    <article className="ds" data-schema={data.schema}>
      <header className="ws-section-head">
        <div>
          <small>TESTOS &nbsp; / &nbsp; REPORT V1</small>
          <h2>{title}</h2>
        </div>
        <div className="ds-actions">
          <button onClick={() => exportReport(data, false)}>
            <Download size={14} /> HTML
          </button>
          <button onClick={() => exportReport(data, true)}>
            <Printer size={14} /> {tr("打印 / PDF")}
          </button>
          {action}
        </div>
      </header>
      <section
        className="ds-intro"
        data-alert={
          failed.length > 0 || states.some((s) => category(s) === "fail")
        }
      >
        <h3>{section(0)}</h3>
        {failed.length > 0 && (
          <button
            className="ds-link"
            disabled={!inspect}
            onClick={() => inspect?.(failed[0].id)}
          >
            <span>
              {tr("首个失败或受阻项")} · {failed[0].label}
            </span>
            <ArrowUpRight size={14} />
          </button>
        )}
        <ReportSummary states={states}>
          <dt>{tr("运行 ID")}</dt>
          <dd>{id}</dd>
          {scope
            .filter((f) => f[0] === tr("测试计划"))
            .map(([k, v]) => (
              <div key={k} style={{ display: "contents" }}>
                <dt>{k}</dt>
                <dd>{v}</dd>
              </div>
            ))}
        </ReportSummary>
        <div className="ds-stats">
          {[tr("检查总数"), ...labels.map((s) => tr(s))].map((l, i) => (
            <button
              key={l}
              data-kind={types[i - 1]}
              aria-pressed={filter === (types[i - 1] || "")}
              onClick={() => pick(types[i - 1] || "")}
            >
              <strong>{i ? counts[types[i - 1]] : rows.length}</strong>
              {l}
            </button>
          ))}
        </div>
        {rows.length > 0 && (
          <div className="ds-bar">
            {types.map((t) => (
              <i data-kind={t} key={t} style={{ flex: counts[t] }} />
            ))}
          </div>
        )}
      </section>
      <section>
        <h3>{section(1)}</h3>
        <dl>
          {scope
            .filter(([k]) => k !== tr("测试计划"))
            .map(([k, v], i) => (
              <div key={i}>
                <dt>{k}</dt>
                <dd>{v}</dd>
              </div>
            ))}
        </dl>
        {!scope.some(([k]) => k !== tr("测试计划")) && <p>{tr("未提供")}</p>}
      </section>
      <section>
        <h3>{section(2)}</h3>
        <div className="ds-columns">
          <span>{tr("检查项")}</span>
          <span>{tr("预期")}</span>
          <span>{tr("实际")}</span>
          <span>{tr("状态")}</span>
        </div>
        {rows
          .filter((r) => !filter || category(r.status) === filter)
          .map((r) => (
            <button
              className="ds-line"
              disabled={!inspect}
              key={r.id}
              onClick={() => inspect?.(r.id)}
            >
              <span>
                {r.label}
                <small>{r.source}</small>
              </span>
              <span>{shown(r.expected)}</span>
              <span>{shown(r.observed)}</span>
              <b data-kind={category(r.status)}>
                {r.status} {inspect && <ArrowUpRight size={13} />}
              </b>
            </button>
          ))}
        {!rows.length && <p>{tr("没有检查记录，无法判定。")}</p>}
        {filter && (
          <button className="ds-reset" onClick={() => pick("")}>
            {tr("显示全部检查")}
          </button>
        )}
      </section>
      <section className="ws-measures">
        <h3>{section(3)}</h3>
        {measurements.length ? (
          <dl>
            {measurements.map(([k, v], i) => (
              <div key={i}>
                <dt>{k}</dt>
                <dd>{v}</dd>
              </div>
            ))}
          </dl>
        ) : (
          <p>{tr("暂无数值指标")}</p>
        )}
        {extras}
      </section>
      <section>
        <h3>{section(4)}</h3>
        {failed.length ? list(failed) : <p>{tr("暂无失败检查记录")}</p>}
      </section>
      <section>
        <h3>{section(5)}</h3>
        {gaps.map((g, i) => (
          <p key={i}>{g}</p>
        ))}
        {list(missing)}
        {!missing.length && !gaps.length && (
          <p>{tr("未记录额外缺口，不代表完整覆盖。")}</p>
        )}
      </section>
      <section>
        <h3>{section(6)}</h3>
        {analysis?.length ? (
          analysis.map((s, i) => <p key={i}>{s}</p>)
        ) : (
          <p>{tr("暂无诊断记录")}</p>
        )}
        {advice}
      </section>
      <section>
        <h3>{section(7)}</h3>
        <code>{id}</code>
        {children}
      </section>
    </article>
  );
}
