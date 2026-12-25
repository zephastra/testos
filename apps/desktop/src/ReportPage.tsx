import {
  Workbench,
  RunReport,
  Evidence,
  defaultSizes,
  boundPane,
} from "@testos/features/workbench";
import { displayValue, type CheckLine } from "@testos/platform/report";
import { PanelRight } from "lucide-react";
import { useState } from "react";
import { RunHeader } from "@testos/features/panels";
import { Advice } from "./Personal";
import { translate as tr } from "@/lib/i18n";
import { Clock3 } from "lucide-react";
import { StatusBadge } from "@/components/ui";
import { type Row, secondary, Raw, smoke } from "./desktopRuntime";
import type { DesktopContext } from "./useDesktop";
export function ReportPage({ ui }: { ui: DesktopContext }) {
  const {
    locale,
    t,
    p,
    result,
    models,
    ask,
    nav,
    visit,
    target,
    view,
    setView,
    run,
    open,
    plan,
    details,
  } = ui;
  const [assistant, setAssistant] = useState(true);
  const [sizes, resize] = useState(defaultSizes);
  const [selection, choose] = useState<{ run: Row; index: number }>();
  const [insight, remember] = useState<{
    run: Row;
    model: string;
    lines: string[];
  }>();
  const selected = selection?.run === result ? selection?.index : undefined;
  const select = (index: number) => choose({ run: result!, index });
  if (!result) return <p>{t("尚未选择运行记录", "No run selected")}</p>;
  const lines: CheckLine[] = (result.cases || []).map((c: Row, id: number) => ({
    id,
    label: c.test || c.function || "#" + (id + 1),
    status: c.status || "NOT_ASSESSED",
    expected: displayValue(c.expected),
    observed: displayValue(c.actual),
    note:
      c.runs
        ?.map(
          (r: Row, i: number) =>
            "#" + (i + 1) + " · " + r.status + "   " + (r.reason || ""),
        )
        .join("\n") || c.reason,
    raw: c,
    source: displayValue(c.basis) || displayValue(result.pinned?.method),
  }));
  const active =
    lines.find((r) => r.id === selected) ||
    lines.find((r) => r.status === "BLOCK") ||
    lines[0];
  const hasAdvice = !!result.cases?.some((c: Row) => c.runs?.length);
  const tabs = ["plan", "evidence", "report"];
  return (
    <Workbench
      sizes={sizes}
      resize={(pane, v) =>
        resize((s) => ({ ...s, [pane]: boundPane(pane, v) }))
      }
      header={
        <RunHeader
          title={result.projectName || nav[4]}
          meta={<StatusBadge status={result.gate} />}
          actions={
            hasAdvice && (
              <div className="ws-tools">
                <button
                  aria-label={tr("切换上下文助手")}
                  aria-pressed={assistant}
                  onClick={() => setAssistant((a) => !a)}
                >
                  <PanelRight size={17} />
                </button>
              </div>
            )
          }
        />
      }
      assistant={hasAdvice && assistant}
      close={() => setAssistant(false)}
      advice={
        hasAdvice && (
          <>
            <p>
              {t(
                "证据编号按报告顺序排列。诊断仅发送状态和数量，不包含源码、路径或原始日志。",
                "Evidence IDs follow report order. Diagnosis uses statuses and counts only.",
              )}
            </p>
            <Advice
              key={result.report + models.active}
              models={models}
              t={t}
              task="diagnose"
              onFinding={(lines) =>
                remember({ run: result, model: models.active, lines })
              }
              open={() => visit("settings")}
              data={{
                language: locale,
                gate: result.gate,
                observations: Object.fromEntries(
                  result.cases.slice(0, 40).map((c: Row, i: number) => [
                    "#" + (i + 1),
                    {
                      status: c.status,
                      rounds: c.runs?.map((r: Row) => ({
                        status: r.status,
                        tests: r.tests,
                        failed: r.failed?.length,
                        skipped: r.skipped,
                      })),
                    },
                  ]),
                ),
              }}
            />
          </>
        )
      }
      failed={result.gate === "BLOCK"}
      tab={tabs[view]}
      change={(id) => setView(tabs.indexOf(id))}
      shortcut={
        <a
          href="#history"
          title={tr("证据中心")}
          onClick={() => visit("evidence")}
        >
          <Clock3 size={18} />
        </a>
      }
    >
      {view === 0 ? (
        <>
          {result.pinned ? (
            <>
              <p>
                {result.pinned.method} · {result.plan}
              </p>
              {result.pinned.cases.map((c: Row, i: number) => (
                <div key={i} className="drow">
                  <span>{c.tests?.join(", ") || c.test}</span>
                  {c.driver} × {result.pinned.repetitions}
                </div>
              ))}
              <Raw data={result.pinned} title={tr("测试计划")} />
            </>
          ) : (
            <p>
              {t(
                "此记录没有可核验的回归计划。",
                "No verified regression plan for this record.",
              )}
            </p>
          )}
        </>
      ) : view === 2 ? (
        <>
          <RunReport
            states={[result.gate]}
            id={result.report || "—"}
            title={result.projectName || tr("本地测试报告")}
            fields={[
              [tr("测试计划"), result.plan || "—"],
              [tr("项目"), result.projectName || "—"],
              [tr("测试方式"), result.pinned?.method || "—"],
            ]}
            analysis={
              insight &&
              insight.run === result &&
              insight.model === models.active
                ? insight.lines
                : undefined
            }
            rows={lines}
            gaps={result.gap ? [String(result.gap)] : []}
            inspect={(id) => {
              select(id);
              setView(1);
            }}
            advice={
              hasAdvice && (
                <button
                  className={secondary}
                  onClick={() => setAssistant(true)}
                >
                  {tr("打开诊断助手")}
                </button>
              )
            }
            observations={result.counts}
          >
            {!!result.cases?.length && (
              <section className="ws-case-report">
                <h3>
                  {tr("实际检查")} · {result.cases.length}
                </h3>
                {result.cases.map((c: Row, index: number) => (
                  <details key={index}>
                    <summary>
                      <span>{c.test || c.function || "#" + (index + 1)}</span>
                      <StatusBadge status={c.status || "—"} />
                    </summary>
                    {c.runs?.map((round: Row, i: number) => (
                      <p key={i}>
                        #{i + 1} · {round.status || "—"} {round.reason}
                      </p>
                    ))}
                    <Raw data={c} title={tr("查看检查明细")} />
                  </details>
                ))}
              </section>
            )}
            <Raw
              data={{ ...result, replay: undefined, pinned: undefined }}
              title={tr("完整报告")}
            />
          </RunReport>
        </>
      ) : (
        <Evidence
          key={result.report || "local"}
          rows={lines}
          active={active?.id}
          onPick={select}
          tools={
            hasAdvice && (
              <button className={secondary} onClick={() => setAssistant(true)}>
                {tr("打开诊断助手")}
              </button>
            )
          }
          viewer={
            active && (
              <div className="ev-code">
                <strong>{active.label}</strong>
                {(active.raw as Row)?.runs?.map((r: Row, i: number) => (
                  <section key={i}>
                    <StatusBadge
                      status={r.status === "ASSERTION" ? "FAIL" : r.status}
                    />{" "}
                    #{i + 1}
                    {r.tests != null && (
                      <span>
                        {" "}
                        · {tr("每轮运行用例")} {r.tests}
                      </span>
                    )}
                    <p>{r.reason}</p>
                    {r.failed?.length > 0 && (
                      <pre>{JSON.stringify(r.failed, null, 2)}</pre>
                    )}
                    {r.observed?.edges?.map(([a, b, n]: any, j: number) => (
                      <p key={j}>
                        {a} → {b} × {n}
                      </p>
                    ))}
                  </section>
                ))}
                {!(active.raw as Row)?.runs?.length && (
                  <pre>{JSON.stringify(active.raw, null, 2)}</pre>
                )}
              </div>
            )
          }
          description={t(
            "查看本地检查、运行轮次和原始证据。",
            "Review local checks, rounds and recorded evidence.",
          )}
          failure={
            result.gate === "BLOCK"
              ? {
                  title: t("验收阻断", "Blocked"),
                  reason:
                    result.cases?.find((c: Row) => c.status === "BLOCK")
                      ?.runs?.[0]?.reason ||
                    result.cases?.find((c: Row) => c.status === "BLOCK")
                      ?.test ||
                    result.gate,
                }
              : undefined
          }
        >
          {result.benchmark && (
            <>
              <h2>
                {t("合成样本检出数", "Synthetic detections")} ·{" "}
                {result.benchmark.faults}
              </h2>
              {["smoke", "depth2", "depth4", "testos", "clean_blocks"].map(
                (key, i) => (
                  <div className="drow" key={key}>
                    <span>
                      {
                        [
                          t("冒烟", "Smoke"),
                          t("深度 2", "Depth 2"),
                          t("深度 4", "Depth 4"),
                          "TestOS",
                          t("正常对照误拦截次数", "Control blocks"),
                        ][i]
                      }
                    </span>
                    {result.benchmark[key]}
                  </div>
                ),
              )}
            </>
          )}
          {result.pinned && result.gate === "BLOCK" && (
            <details>
              <summary>{t("交给开发 Agent", "Agent handoff")}</summary>
              <p>
                {t(
                  "将以下内容交给开发工具，打开下方复测后再开始修改。",
                  "Share with the developer and enable replay before editing.",
                )}
              </p>
              <textarea
                readOnly
                onFocus={(e) => e.target.select()}
                rows={6}
                value={
                  t(
                    "复现并修复以下回归。只修改实现，保留测试、断言与验收标准。",
                    "Fix this regression without changing tests or acceptance criteria.",
                  ) +
                  "\n" +
                  JSON.stringify({
                    plan: result.plan,
                    snapshot: result.snapshot,
                    report: result.report,
                    failed: result.cases
                      .filter((c: Row) => c.status === "BLOCK")
                      .map((c: Row) => c.test),
                  })
                }
              />
            </details>
          )}
          {result.counts && (
            <p>
              {Object.entries(result.counts)
                .map(([k, v]) => k + " · " + v)
                .join("　")}
            </p>
          )}
          {result.gap && <p>{String(result.gap)}</p>}
          {result.review_summary && <pre>{result.review_summary}</pre>}
          {result.replay && (
            <button
              className={secondary}
              onClick={() => run("compare", result.replay)}
            >
              {t("按原规则重跑候选", "Replay with original rules")}
            </button>
          )}
          {Array.isArray(result.path) && (
            <>
              <p>{result.path.join(" → ")}</p>
              {Object.keys(result.expected || {}).map((k) => (
                <div className="drow" key={k}>
                  <span>{k}</span>
                  {t("预期", "Expected")} {String(result.expected[k])} /{" "}
                  {t("实际", "Actual")} {String(result.actual[k])}
                </div>
              ))}
            </>
          )}

          {p &&
            result.gate === "BLOCK" &&
            !!result.plan &&
            result.plan === p.suite.id && (
              <button className={secondary} onClick={() => ask("watch")}>
                {t("等待修复并复测 · 120 秒", "Watch & replay · 120s")}
              </button>
            )}
          <Raw
            data={{ ...result, replay: undefined }}
            title={t("完整报告", "Full report")}
          />
        </Evidence>
      )}
    </Workbench>
  );
}
