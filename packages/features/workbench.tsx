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
import { useState, useEffect } from "react";
import {
  ChevronLeft,
  ChevronRight,
  ZoomIn,
  ZoomOut,
  Expand,
  PanelLeft,
  PanelRight,
  Terminal,
} from "lucide-react";
import { category, measures, type CheckLine } from "@testos/platform/report";
import { Dossier } from "./dossier";
const types = ["pass", "fail", "skip", "unknown"] as const;
const labels = ["通过", "失败或受阻", "未执行", "无法判定"];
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
  rows = [],
  active,
  onPick,
  viewer,
  tools,
}: {
  description: string;
  focus?: boolean;
  failure?: { title: string; reason: Node; action?: Node };
  children?: Node;
  rows?: CheckLine[];
  active?: number | null;
  onPick?: (id: number) => void;
  viewer?: Node;
  tools?: Node;
}) {
  useLocale();
  const [filter, filterBy] = useState("");
  const [zoom, scale] = useState(1);
  const [full, expand] = useState(false);
  const [reference, pin] = useState("");
  const [canPin, allowPin] = useState(false);
  const media = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const root = media.current;
    if (!root) return;
    function changed() {
      const img = root?.querySelector("img");
      allowPin(!!img?.complete && !!img.naturalWidth);
    }
    const observer = new MutationObserver(changed);
    observer.observe(root, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ["src"],
    });
    root.addEventListener("load", changed, true);
    changed();
    return () => {
      observer.disconnect();
      root.removeEventListener("load", changed, true);
    };
  }, [full]);
  function compare() {
    if (reference) {
      pin("");
      return;
    }
    const img = media.current?.querySelector("img");
    if (
      !img?.naturalWidth ||
      (!img.src.startsWith("blob:") && !img.src.startsWith("data:image/png"))
    )
      return;
    const canvas = document.createElement("canvas");
    const ratio = Math.min(
      1,
      2200 / Math.max(img.naturalWidth, img.naturalHeight),
    );
    canvas.width = Math.ceil(img.naturalWidth * ratio);
    canvas.height = Math.ceil(img.naturalHeight * ratio);
    canvas.getContext("2d")?.drawImage(img, 0, 0, canvas.width, canvas.height);
    pin(canvas.toDataURL("image/png"));
  }

  const [tab, setTab] = useState("notes");
  const [show, left] = useState(true),
    [info, right] = useState(true);
  const [sizes, setSizes] = useState([196, 216, 128]);
  const first = rows.find((r) => category(r.status) === "fail") || rows[0];
  const row = rows.find((r) => r.id === active) || first;
  const pos = rows.findIndex((r) => r === row);
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    try {
      const s = JSON.parse(
        localStorage.getItem("testos.evidence.layout.1") || "null",
      );
      if (
        Array.isArray(s) &&
        s.length === 3 &&
        s.every((v) => Number.isFinite(v) && v >= 90 && v <= 400)
      )
        setSizes(s);
    } catch {}
  }, []);
  useEffect(() => {
    scale(1);
  }, [row?.id]);
  useEffect(() => {
    if (full) dialog.current?.showModal();
  }, [full]);
  function resize(i: number, next: number) {
    const values = sizes.map((v, k) =>
      k === i ? Math.max(i === 2 ? 90 : 150, Math.min(360, next)) : v,
    );
    setSizes(values);
    try {
      localStorage.setItem("testos.evidence.layout.1", JSON.stringify(values));
    } catch {}
  }
  const divider = (i: number) => (
    <div
      className={"ev-grip g" + i}
      role="separator"
      tabIndex={0}
      aria-label={tr(["检查列表", "检查详情", "执行日志"][i])}
      aria-orientation={i === 2 ? "horizontal" : "vertical"}
      onKeyDown={(e) => {
        if (e.key.startsWith("Arrow")) {
          e.preventDefault();
          resize(
            i,
            sizes[i] +
              (["ArrowRight", "ArrowDown"].includes(e.key) ? 1 : -1) *
                (i ? -12 : 12),
          );
        }
      }}
      onPointerDown={(e) => {
        e.currentTarget.setPointerCapture(e.pointerId);
        e.currentTarget.dataset.start = String(
          (i === 2 ? e.clientY : e.clientX) - (i ? -1 : 1) * sizes[i],
        );
      }}
      onPointerMove={(e) => {
        if (e.currentTarget.hasPointerCapture(e.pointerId))
          resize(
            i,
            ((i === 2 ? e.clientY : e.clientX) -
              Number(e.currentTarget.dataset.start)) *
              (i ? -1 : 1),
          );
      }}
    />
  );
  const visible = rows.filter((r) => !filter || category(r.status) === filter);
  const screen = (
    <div className="ev-view" style={{ "--ev-zoom": zoom } as CSSProperties}>
      <div className="ev-nav">
        <button
          disabled={pos <= 0}
          aria-label={tr("上一步")}
          onClick={() => onPick?.(rows[pos - 1].id)}
        >
          <ChevronLeft size={15} />
        </button>
        <span>
          {pos + 1} / {rows.length}
        </span>
        <button
          disabled={pos < 0 || pos >= rows.length - 1}
          aria-label={tr("下一步")}
          onClick={() => onPick?.(rows[pos + 1].id)}
        >
          <ChevronRight size={15} />
        </button>
        <strong>{row?.label}</strong>
        {(reference || canPin) && (
          <button onClick={compare}>
            {tr(reference ? "取消对照" : "固定对照画面")}
          </button>
        )}
        <button
          aria-label={tr("缩小")}
          onClick={() => scale(Math.max(0.5, zoom - 0.25))}
        >
          <ZoomOut size={15} />
        </button>
        <button onClick={() => scale(1)}>{Math.round(zoom * 100)}%</button>
        <button
          aria-label={tr("放大")}
          onClick={() => scale(Math.min(4, zoom + 0.25))}
        >
          <ZoomIn size={15} />
        </button>
        <button
          aria-label={tr(full ? "关闭" : "全屏")}
          onClick={() => expand(!full)}
        >
          <Expand size={15} />
        </button>
      </div>
      <div className="ev-media">
        <div style={{ zoom }} className={reference ? "ev-pair" : undefined}>
          {reference && (
            <figure>
              <figcaption>{tr("对照画面")}</figcaption>
              <img alt={tr("对照画面")} src={reference} />
            </figure>
          )}
          <div ref={media}>
            {reference && <strong>{tr("已选画面")}</strong>}
            {viewer ??
              (row ? (
                <div className="ev-code">
                  <code>{row.label}</code>
                  <p>{row.note}</p>
                  <pre>{JSON.stringify(row.raw, null, 2)}</pre>
                </div>
              ) : (
                <p>{description}</p>
              ))}
          </div>
        </div>
      </div>
    </div>
  );
  return (
    <>
      <div className="ws-section-head">
        <h2>{tr("检查与证据")}</h2>
        <div className="ev-nav">
          {focus && <span>{tr("专注模式")}</span>}
          <button
            aria-pressed={show}
            aria-label={tr("检查列表")}
            onClick={() => left(!show)}
          >
            <PanelLeft size={15} />
          </button>
          <button
            aria-pressed={info}
            aria-label={tr("检查详情")}
            onClick={() => right(!info)}
          >
            <PanelRight size={15} />
          </button>
          <button
            aria-pressed={!!tab}
            aria-label={tr("执行日志")}
            onClick={() => setTab(tab ? "" : "notes")}
          >
            <Terminal size={15} />
          </button>
        </div>
      </div>
      {failure && (
        <div className="ws-failure-banner">
          <TriangleAlert size={17} />
          <div>
            <strong>{failure.title}</strong>
            <p>{failure.reason}</p>
          </div>
          {failure.action}
        </div>
      )}
      <div
        className="ev"
        style={
          {
            "--ev-left": show ? sizes[0] + "px" : "0px",
            "--ev-right": info ? sizes[1] + "px" : "0px",
            "--ev-height": sizes[2] + "px",
          } as CSSProperties
        }
      >
        <div className="ev-body">
          {show && (
            <aside className="ev-list">
              <select
                aria-label={tr("筛选检查")}
                value={filter}
                onChange={(e) => filterBy(e.target.value)}
              >
                <option value="">
                  {tr("全部检查")} · {rows.length}
                </option>
                {types.map((t, i) => (
                  <option key={t} value={t}>
                    {tr(labels[i])}
                  </option>
                ))}
              </select>
              <Checks
                rows={visible.map((r) => ({
                  id: r.id,
                  label: r.label,
                  passed:
                    category(r.status) === "pass"
                      ? true
                      : category(r.status) === "fail"
                        ? false
                        : undefined,
                  active: r === row,
                  select: () => onPick?.(r.id),
                  status: r.status,
                }))}
                empty={<p>{tr("暂无记录")}</p>}
              />
            </aside>
          )}
          {show && divider(0)}
          {full ? (
            <dialog
              className="ev-dialog"
              ref={dialog}
              onClose={() => expand(false)}
            >
              {screen}
            </dialog>
          ) : (
            screen
          )}
          {info && divider(1)}
          {info && (
            <aside className="ev-info">
              <strong>{tr("检查详情")}</strong>
              {row ? (
                <dl>
                  {[
                    [tr("状态"), row.status],
                    [tr("预期"), row.expected],
                    [tr("实际"), row.observed],
                    [tr("依据"), row.source],
                  ].map(([k, v]) => (
                    <div key={k}>
                      <dt>{k}</dt>
                      <dd>{v || tr("未提供")}</dd>
                    </div>
                  ))}
                </dl>
              ) : (
                <p>{description}</p>
              )}
              {tools}
            </aside>
          )}
        </div>
        {tab && (
          <div className="ev-bottom">
            {divider(2)}
            <div className="ev-nav">
              <button
                aria-pressed={tab === "notes"}
                onClick={() => setTab("notes")}
              >
                {tr("执行日志")}
              </button>
              <button
                aria-pressed={tab === "raw"}
                onClick={() => setTab("raw")}
              >
                {tr("原始数据")}
              </button>
            </div>
            <pre key={row?.id}>
              {tab === "raw"
                ? JSON.stringify(row?.raw ?? null, null, 2)
                : row?.note || tr("此项没有关联日志")}
            </pre>
          </div>
        )}
      </div>
      {children}
    </>
  );
}
export function RunReport({
  states,
  action,
  id,
  fields,
  observations,
  children,
  rows = [],
  inspect,
  title,
  gaps = [],
  extras,
  analysis,
  advice,
}: {
  states: string[];
  action?: Node;
  id: string;
  fields: [string, string][];
  observations?: unknown;
  children?: Node;
  rows?: CheckLine[];
  inspect?: (id: number) => void;
  title?: string;
  gaps?: string[];
  extras?: Node;
  analysis?: string[];
  advice?: Node;
}) {
  useLocale();
  return (
    <Dossier
      key={id}
      data={{
        schema: "testos.report.v1",
        id,
        title: title || tr("运行报告"),
        states,
        rows,
        scope: fields,
        gaps,
        measurements: measures(observations),
        analysis,
      }}
      inspect={inspect}
      action={action}
      advice={advice}
      extras={extras}
    >
      {observations != null && (
        <details>
          <summary>{tr("全部原始指标")}</summary>
          <pre>{JSON.stringify(observations, null, 2)}</pre>
        </details>
      )}
      {children}
    </Dossier>
  );
}
