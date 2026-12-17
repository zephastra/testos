"use client";
import {
  useRef,
  Fragment,
  type PointerEvent,
  type CSSProperties,
  type ReactNode as Node,
} from "react";
import {
  Sparkles,
  X,
  Activity,
  CheckCircle2,
  TriangleAlert,
} from "lucide-react";
import { translate as tr, useLocale } from "@testos/i18n";
import { EvidenceTabs } from "./workspace";
import { ReportSummary } from "./panels";
export const defaultSizes = { tree: 210, assistant: 340, console: 180 };
const paneLimits = {
  tree: [160, 340],
  assistant: [280, 860],
  console: [120, 420],
} as const;
export type Pane = keyof typeof defaultSizes;

export function boundPane(pane: Pane, value: number) {
  const [min, max] = paneLimits[pane];
  return Math.round(Math.max(min, Math.min(max, value)));
}

function PaneDivider({
  pane,
  value,
  onResize,
}: {
  pane: Pane;
  value: number;
  onResize: (value: number) => void;
}) {
  const drag = useRef<{
    coordinate: number;
    size: number;
    pointerId: number;
  } | null>(null);
  const horizontal = pane === "console";
  const direction = pane === "tree" ? 1 : -1;
  const label = tr(
    pane === "tree"
      ? "调整目录宽度"
      : horizontal
        ? "调整事件面板高度"
        : "调整助手宽度",
  );
  function coordinate(event: PointerEvent<HTMLDivElement>) {
    return horizontal ? event.clientY : event.clientX;
  }
  function start(event: PointerEvent<HTMLDivElement>) {
    if (event.button !== 0) return;
    event.preventDefault();
    event.currentTarget.focus();
    const panel = event.currentTarget.parentElement?.querySelector(
      `.ws-${pane}`,
    );
    const bounds = panel?.getBoundingClientRect();
    const size = bounds ? (horizontal ? bounds.height : bounds.width) : value;
    drag.current = {
      coordinate: coordinate(event),
      size,
      pointerId: event.pointerId,
    };
    event.currentTarget.setPointerCapture(event.pointerId);
  }
  return (
    <div
      className={`ws-divider ws-divider-${pane}`}
      role="separator"
      tabIndex={0}
      aria-label={label}
      aria-orientation={horizontal ? "horizontal" : "vertical"}
      aria-valuemin={paneLimits[pane][0]}
      aria-valuemax={paneLimits[pane][1]}
      aria-valuenow={value}
      title={label}
      onPointerDown={start}
      onPointerMove={(event) => {
        const origin = drag.current;
        if (origin?.pointerId === event.pointerId) {
          onResize(
            origin.size + (coordinate(event) - origin.coordinate) * direction,
          );
        }
      }}
      onLostPointerCapture={() => {
        drag.current = null;
      }}
      onDoubleClick={() => onResize(defaultSizes[pane])}
      onKeyDown={(event) => {
        const [decrease, increase] = horizontal
          ? ["ArrowDown", "ArrowUp"]
          : pane === "tree"
            ? ["ArrowLeft", "ArrowRight"]
            : ["ArrowRight", "ArrowLeft"];
        if (![decrease, increase, "Home", "End"].includes(event.key)) return;
        event.preventDefault();
        if (event.key === "Home" || event.key === "End") {
          onResize(paneLimits[pane][event.key === "Home" ? 0 : 1]);
        } else {
          onResize(value + (event.key === increase ? 24 : -24));
        }
      }}
    />
  );
}

export function Workbench({
  sizes,
  resize,
  tree,
  assistant,
  events,
  header,
  message,
  sidebar,
  log,
  tab,
  change,
  shortcut,
  children,
  advice,
  close,
  followup,
  failed,
}: {
  sizes: typeof defaultSizes;
  resize: (pane: Pane, size: number) => void;
  tree?: boolean;
  assistant: boolean;
  events?: boolean;
  header: Node;
  message?: Node;
  sidebar?: Node;
  log?: Node;
  tab: string;
  change: (v: string) => void;
  shortcut: Node;
  children: Node;
  advice: Node;
  close: () => void;
  followup?: Node;
  failed: boolean;
}) {
  useLocale();
  return (
    <div
      className="os-workspace"
      data-page="workspace"
      style={
        {
          "--ws-tree-width": sizes.tree + "px",
          "--ws-assistant-width": sizes.assistant + "px",
          "--ws-console-height": sizes.console + "px",
        } as CSSProperties
      }
      data-tree={!!tree}
      data-assistant={assistant}
      data-console={!!events}
    >
      {tree && (
        <PaneDivider
          pane="tree"
          value={sizes.tree}
          onResize={(v) => resize("tree", v)}
        />
      )}
      {assistant && (
        <PaneDivider
          pane="assistant"
          value={sizes.assistant}
          onResize={(v) => resize("assistant", v)}
        />
      )}
      {events && (
        <PaneDivider
          pane="console"
          value={sizes.console}
          onResize={(v) => resize("console", v)}
        />
      )}
      {header}
      {message}
      {sidebar}
      <section className="ws-center">
        <EvidenceTabs value={tab} onChange={change}>
          {shortcut}
        </EvidenceTabs>
        <div className="ws-content" role="tabpanel" key={tab}>
          {children}
        </div>
      </section>
      {advice && (
        <aside className="ws-assistant">
          <div className="ws-panel-heading">
            <Sparkles size={17} />
            {tr("上下文助手")}
            <button aria-label={tr("收起上下文助手")} onClick={close}>
              <X size={14} />
            </button>
          </div>
          <div className="ws-assistant-content">
            <span className="os-eyebrow">
              {failed ? "FAILURE TRIAGE" : "TASK CONTEXT"}
            </span>
            <h2>
              {failed ? tr("从证据开始排查") : tr("围绕当前任务继续工作")}
            </h2>
            {advice}
          </div>
          {followup}
        </aside>
      )}
      {log}
    </div>
  );
}
export function Diagnosis({
  model,
  findings,
  gaps = [],
  next,
}: {
  model?: string;
  findings: { observation: string; hypothesis?: string; evidence: Node }[];
  gaps?: string[];
  next: string[];
}) {
  useLocale();
  return (
    <div className="ws-assistant-card" aria-live="polite">
      <strong>
        {tr("AI 诊断")}
        {model && " · " + model}
      </strong>
      {findings.map((f, i) => (
        <div key={i}>
          <p>{f.observation}</p>
          {f.hypothesis && (
            <p>
              <strong>{tr("可能原因")} </strong>
              {f.hypothesis}
            </p>
          )}
          {f.evidence}
        </div>
      ))}
      {gaps.length > 0 && (
        <details className="ws-diagnosis-gaps">
          <summary>
            {tr("证据缺口")} ({gaps.length})
          </summary>
          <ul>
            {gaps.map((gap, i) => (
              <li key={i}>{gap}</li>
            ))}
          </ul>
        </details>
      )}
      {!!next.length && (
        <>
          <strong>{tr("下一步验证")}</strong>
          <ul>
            {next.map((check, i) => (
              <li key={i}>{check}</li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
export function Checks({
  rows,
  empty,
}: {
  rows: {
    id: number;
    label: Node;
    passed?: boolean;
    status?: Node;
    select?: () => void;
    active?: boolean;
    details?: Node;
  }[];
  empty?: Node;
}) {
  useLocale();
  return (
    <>
      <div className="ws-section-head">
        <h3>{tr("实际检查")}</h3>
        <span>
          {rows.length}
          {tr("项")}
        </span>
      </div>
      {rows.length ? (
        <div className="ws-check-list">
          {rows.map((c) => (
            <Fragment key={c.id}>
              <button
                type="button"
                disabled={!c.select}
                className={[
                  c.passed === undefined ? "" : c.passed ? "passed" : "failed",
                  c.active ? "selected" : "",
                ].join(" ")}
                onClick={c.select}
              >
                {c.passed === undefined ? (
                  <Activity size={17} />
                ) : c.passed ? (
                  <CheckCircle2 size={17} />
                ) : (
                  <TriangleAlert size={17} />
                )}
                <span>{c.label}</span>
                <strong>
                  {c.status ??
                    (c.passed === undefined
                      ? "—"
                      : c.passed
                        ? tr("通过")
                        : tr("失败"))}
                </strong>
              </button>
              {c.details}
            </Fragment>
          ))}
        </div>
      ) : (
        empty
      )}
    </>
  );
}
export function Evidence({
  description,
  focus,
  failure,
  children,
}: {
  description: string;
  focus?: boolean;
  failure?: { title: string; reason: Node; action?: Node };
  children: Node;
}) {
  useLocale();
  return (
    <>
      <div className="ws-section-head">
        <div>
          <h2>{tr("执行画面与检查证据")}</h2>
          <p>{description}</p>
        </div>
        {focus && <span className="os-pill">{tr("专注模式")}</span>}
      </div>
      {failure && (
        <div className="ws-failure-banner">
          <TriangleAlert size={18} />
          <div>
            <strong>{failure.title}</strong>
            <p>{failure.reason}</p>
          </div>
          {failure.action}
        </div>
      )}
      {children}
    </>
  );
}
// Keep observed values literal. No inferred units, thresholds or verdicts.
function Measurements({ value }: { value: unknown }) {
  const fields: [string, string][] = [];
  function collect(node: unknown, path: string, depth: number) {
    if (fields.length >= 12 || depth > 4) return;
    if (node !== null && typeof node === "object") {
      for (const [key, child] of Object.entries(node)) {
        if (fields.length >= 12) break;
        collect(child, path ? path + " / " + key : key, depth + 1);
      }
    } else if (node != null && String(node).length <= 80 && String(node).trim()) {
      fields.push([path || tr("实际测量指标"), String(node)]);
    }
  }
  collect(value, "", 0);
  return (
    <section className="ws-measures">
      {fields.length > 0 && (
        <dl>
          {fields.map(([name, text], i) => (
            <div key={i}><dt>{name}</dt><dd>{text}</dd></div>
          ))}
        </dl>
      )}
      <details open={!fields.length}>
        <summary>{tr("全部原始指标")}</summary>
        <pre>{JSON.stringify(value, null, 2)}</pre>
      </details>
    </section>
  );
}

export function RunReport({
  states,
  action,
  id,
  fields,
  observations,
  children,
}: {
  states: string[];
  action?: Node;
  id: string;
  fields: [string, Node][];
  observations?: unknown;
  children: Node;
}) {
  useLocale();
  return (
    <>
      <ReportSummary states={states} action={action}>
        <dt>{tr("运行 ID")}</dt>
        <dd>{id}</dd>
        {fields.map(([name, value], i) => (
          <Fragment key={i}>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </Fragment>
        ))}
      </ReportSummary>
      {observations != null && (
        <>
          <h3>{tr("实际测量指标")}</h3>
          <Measurements value={observations} />
        </>
      )}
      {children}
    </>
  );
}
