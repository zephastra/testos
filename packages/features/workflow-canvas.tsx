"use client";
import {
  useState,
  useRef,
  useLayoutEffect,
  type ReactNode,
  type PointerEvent,
} from "react";
import {
  Plus,
  Maximize,
  ZoomIn,
  ZoomOut,
  Workflow,
  PanelRight,
  ListOrdered,
  LayoutGrid,
  Sparkles,
  Terminal,
  X,
  Search,
  Network, Settings2, ChevronRight, LockKeyhole,
} from "lucide-react";
import { translate as tr } from "@testos/i18n";
import {
  capabilities as catalog, nodeGroups,
  order,
  positionLimit,
  type Kind,
  type Step,
  type Proof,
  type Version,
} from "@testos/platform/workflow";

type Point = { x: number; y: number };
type View = Point & { z: number };
const clamp = (v: number, min: number, max: number) =>
  Math.min(max, Math.max(min, v));
const title = (n: Step) => tr(catalog[n.kind].title);
const btn = "button button-secondary";
function bounds(nodes: Step[]) {
  const x = Math.min(...nodes.map((n) => n.x)),
    y = Math.min(...nodes.map((n) => n.y));
  return {
    x,
    y,
    w: Math.max(...nodes.map((n) => n.x + 200)) - x,
    h: Math.max(...nodes.map((n) => n.y + 132)) - y,
  };
}
// Derive columns from dependencies without changing execution order or node IDs.
export function arrange(nodes: Step[]) {
  const levels = new Map<string, number>(),
    rows = new Map<number, number>();
  const positions = new Map<string, Point>();
  for (const n of order(nodes)) {
    const depth = Math.max(0, ...n.after.map((id) => levels.get(id)! + 1));
    const row = rows.get(depth) ?? 0;
    levels.set(n.id, depth);
    rows.set(depth, row + 1);
    positions.set(n.id, { x: 48 + depth * 272, y: 64 + row * 176 });
  }
  const max = Math.max(...rows.values());
  return nodes.map((n) => {
    const { x, y } = positions.get(n.id)!;
    return { ...n, x, y: y + (max - rows.get(levels.get(n.id)!)!) * 88 };
  });
}
type Props = {
  nodes: Step[];
  active?: Step;
  recent: Kind[];
  problem: (n: Step) => string;
  nodeStatus:(n:Step)=>string;
  nodeHint:(n:Step)=>string|undefined;
  wire: string;
  working: boolean;
  select: (id: string) => void;
  link: (id: string) => void;
  connect: (id: string, source?: string) => void;
  add: (k: Kind, point?: Point) => void;
  edit: (next: Step[]) => void;
  icon: (k: Kind) => ReactNode;
  settings: (n: Step) => string | undefined;
  signal?: {panel:"ai"|"node"};
  total: number;
  states?: Record<string, Proof>;
  status: (p: Proof) => string;
  ai: ReactNode;
  results: ReactNode;
  inspector: (onClose: () => void, onLog: () => void) => ReactNode;
  versions: Version[];
  insert: (v: Version) => void;
  error: (s: string) => void;
};
export function WorkflowCanvas({
  nodes,
  active,
  recent,
  problem,
  nodeStatus,
  nodeHint,
  wire,
  working,
  select,
  link,
  connect,
  add,
  edit,
  icon,
  settings,
  states,
  total,
  signal,
  status,
  ai,
  results,
  inspector,
  versions,
  insert,
  error,
}: Props) {
  const surface = useRef<HTMLDivElement>(null);
  const [view, move] = useState<View>({ x: 0, y: 0, z: 1 });
  const [size, resize] = useState({ w: 0, h: 0 });
  const [side, setSide] = useState(360),
    [visible, toggle] = useState(true);
  const [drawer, show] = useState<"library" | "ai" | "log" | "">("");
  const [query, search] = useState(""),
    [where, place] = useState<Point>();
  const [folded, fold] = useState<string[]>([]);
  const [list, steps] = useState(false);
  const [group, mark] = useState<string[]>([]);
  const [draft, stage] = useState<Step[]>();
  const [box, frame] = useState<{
    x: number;
    y: number;
    w: number;
    h: number;
  }>();
  const drag = useRef<{
    pointer: number;
    target?: string;
    start: Point;
    type: "pan" | "box" | "nodes";
    ids: string[];
    view: View;
    before: Step[];
  } | null>(null);
  const display = draft ?? nodes;
  const area = bounds(display);
  const fitted = useRef(true);
  const autoFit = (data: Step[] = nodes) => {
    const el = surface.current;
    if (!el) return;
    const b = bounds(data),
      w = el.clientWidth,
      h = el.clientHeight;
    if (!w || !h) return;
    const z = clamp(Math.min((w - 76) / b.w, (h - 168) / b.h), 0.035, 1);
    move({
      z,
      x: (w - b.w * z) / 2 - b.x * z,
      y: (h - b.h * z) / 2 - b.y * z - 6,
    });
    fitted.current = true;
  };
  const current = useRef(nodes);
  current.current = nodes;
  useLayoutEffect(() => {
    const el = surface.current;
    if (!el) return;
    const observer = new ResizeObserver(() => {
      resize({ w: el.clientWidth, h: el.clientHeight });
      if (fitted.current) autoFit(current.current);
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, [list]);
  useLayoutEffect(() => {
    mark([]);
    stage(undefined);
    autoFit();
  }, [nodes.map((n) => n.id).join("/"), list]);
  useLayoutEffect(() => {
    show(states ? "log" : "");
  }, [!!states]);
  useLayoutEffect(() => {
    if (!signal) return;
    show(signal.panel==="ai" ? "ai" : "");
    if (signal.panel==="node") {
      mark([]);
      toggle(true);
      const el = surface.current?.closest(".flow-space")?.querySelector(".flow-inspector");
      el?.querySelector(".node-scroll")?.scrollTo(0,0);
    }
  }, [signal]);
  const point = (x: number, y: number) => {
    const r = surface.current!.getBoundingClientRect();
    return { x: x - r.left, y: y - r.top };
  };
  const world = (p: Point) => ({
    x: (p.x - view.x) / view.z,
    y: (p.y - view.y) / view.z,
  });
  function zoom(factor: number, p = { x: size.w / 2, y: size.h / 2 }) {
    fitted.current = false;
    move((v) => {
      const z = clamp(v.z * factor, 0.035, 2);
      return {
        x: p.x - ((p.x - v.x) * z) / v.z,
        y: p.y - ((p.y - v.y) * z) / v.z,
        z,
      };
    });
  }
  useLayoutEffect(() => {
    const el = surface.current;
    if (!el) return;
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      if (drag.current) return;
      zoom(
        Math.exp(-clamp(e.deltaY, -180, 180) * 0.002),
        point(e.clientX, e.clientY),
      );
    };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => el.removeEventListener("wheel", wheel);
  }, [list]);
  function library(p?: Point) {
    place(p);
    search("");
    show("library");
  }
  function focus(id: string) {
    if (!group.includes(id)) mark([]);
    select(id);
    toggle(true);
  }
  function begin(e: PointerEvent<HTMLDivElement>) {
    if (e.button !== 0 || working || drag.current || !e.isPrimary) return;
    const t = e.target as Element;
    if (t.closest(".wf-pin")) return;
    const id = t.closest<HTMLElement>(".wf-node")?.dataset.id;
    if (!id && t.closest("button")) return;
    let ids = group;
    if (id) {
      if (e.shiftKey) {
        mark(
          group.includes(id) ? group.filter((k) => k !== id) : [...group, id],
        );
        select(id);
        return;
      }
      if (!ids.includes(id)) ids = [id];
      mark(ids);
      select(id);
    } else {
      mark([]);
      link("");
      show("");
    }
    const start = point(e.clientX, e.clientY);
    drag.current = {
      pointer: e.pointerId,
      target: id,
      start,
      type: id ? "nodes" : e.shiftKey ? "box" : "pan",
      ids,
      view,
      before: nodes,
    };
    e.currentTarget.setPointerCapture(e.pointerId);
  }
  function moving(e: PointerEvent<HTMLDivElement>) {
    const d = drag.current;
    if (!d || d.pointer !== e.pointerId || working) return;
    const p = point(e.clientX, e.clientY),
      dx = p.x - d.start.x,
      dy = p.y - d.start.y;
    if (d.type === "pan") {
      fitted.current = false;
      move({ ...d.view, x: d.view.x + dx, y: d.view.y + dy });
      return;
    }
    if (d.type === "box") {
      const b = {
        x: Math.min(p.x, d.start.x),
        y: Math.min(p.y, d.start.y),
        w: Math.abs(dx),
        h: Math.abs(dy),
      };
      frame(b);
      const a = world(b);
      mark(
        nodes
          .filter(
            (n) =>
              n.x + 200 >= a.x &&
              n.x <= a.x + b.w / view.z &&
              n.y + 132 >= a.y &&
              n.y <= a.y + b.h / view.z,
          )
          .map((n) => n.id),
      );
      return;
    }
    stage(displaced(d, dx, dy));
  }
  function displaced(d: NonNullable<typeof drag.current>, dx: number, dy: number) {
    if (Math.hypot(dx, dy) < 3) return undefined;
    // The origin can be anywhere in the visible canvas. Limit the group as a unit.
    const b = bounds(d.before.filter((n) => d.ids.includes(n.id)));
    const x = clamp(Math.round(dx / d.view.z), -positionLimit - b.x, positionLimit - b.x - (b.w - 200));
    const y = clamp(Math.round(dy / d.view.z), -positionLimit - b.y, positionLimit - b.y - (b.h - 132));
    if (!x && !y) return undefined;
    return d.before.map((n) =>
      d.ids.includes(n.id) ? { ...n, x: n.x + x, y: n.y + y } : n,
    );
  }
  function finish(e?: PointerEvent<HTMLDivElement>) {
    const d = drag.current;
    if (!d || (e && d.pointer !== e.pointerId)) return;
    drag.current = null;
    frame(undefined);
    stage(undefined);
    if (e?.type !== 'pointerup' || nodes !== d.before || working) return;
    if (!d.target) {
      if (d.type==="pan" && Math.hypot(e.clientX-d.start.x,e.clientY-d.start.y)<3 && e.detail<2)
        select("");
      return;
    }
    // Pointer-up may arrive before React renders the last move.
    const p = point(e.clientX, e.clientY);
    const next = displaced(d, p.x - d.start.x, p.y - d.start.y);
    if (next) {
      fitted.current = false;
      edit(next);
    } else {
      focus(d.target);
    }
  }
  const cable = useRef<{ n: Step; start: Point; moved: boolean } | null>(null);
  const [tip, setTip] = useState<Point>();
  const ignoreClick = useRef(false);
  function startCable(e: PointerEvent<HTMLButtonElement>, n: Step) {
    if (working || e.button !== 0) return;
    ignoreClick.current = false;
    e.currentTarget.setPointerCapture(e.pointerId);
    cable.current = { n, start: point(e.clientX, e.clientY), moved: false };
  }
  function pull(e: PointerEvent<HTMLButtonElement>) {
    const d = cable.current;
    if (!d) return;
    const p = point(e.clientX, e.clientY);
    if (!d.moved && Math.hypot(p.x - d.start.x, p.y - d.start.y) < 5) return;
    d.moved = true;
    setTip(world(p));
  }
  function drop(e: PointerEvent<HTMLButtonElement>) {
    const d = cable.current;
    cable.current = null;
    setTip(undefined);
    if (!d?.moved || working) return;
    ignoreClick.current = true;
    const target = document.elementFromPoint(e.clientX, e.clientY);
    const id = target
      ?.closest(".wf-pin:not(.out)")
      ?.closest<HTMLElement>(".wf-node")?.dataset.id;
    if (id) connect(id, d.n.id);
    else if (target?.closest(".wf-scroll") && !target.closest(".wf-node")) {
      link(d.n.id);
      library(world(point(e.clientX, e.clientY)));
    }
  }
  let ordered = nodes;
  if (list) {
    try {
      ordered = order(nodes);
    } catch {
      /* Allow users to reconnect incomplete drafts. */
    }
  }
  const options = (Object.keys(catalog) as Kind[]).filter(
    (k) =>
      [tr(catalog[k].title), catalog[k].driver, k, tr(catalog[k].detail),tr(nodeGroups[catalog[k].group])]
        .join(" ")
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );
  function pick(k: Kind) {
    if (catalog[k].protected) {
      const report = nodes.find(n=>n.kind===k);
      if (report) {mark([]);focus(report.id);autoFit()}
      link("");
    } else {
      if(nodes.length>=24) return;
      add(k, where);
      toggle(true);
    }
    show("");
  }
  const worldRect = {
    x: Math.min(area.x - 40, -view.x / view.z),
    y: Math.min(area.y - 40, -view.y / view.z),
  };
  const mapWidth =
    Math.max(area.x + area.w + 40, (size.w - view.x) / view.z) - worldRect.x;
  const mapHeight =
    Math.max(area.y + area.h + 40, (size.h - view.y) / view.z) - worldRect.y;
  const actions = (
    <div className="wf-tools">
      <button
        className={btn}
        onClick={() => (drawer === "library" ? show("") : library())}
      >
        <Plus size={16} />
        {tr("节点库")}
      </button>
      <button className={btn} onClick={() => steps(!list)}>
        {list ? <LayoutGrid size={16} /> : <ListOrdered size={16} />}
        {tr(list ? "画布" : "步骤")}
      </button>
      {!list && (
        <button
          className={btn}
          title={tr("自动排列")}
          onClick={() => {
            try {
              const data = arrange(nodes);
              edit(data);
              autoFit(data);
            } catch (e) {
              error(tr((e as Error).message));
            }
          }}
        >
          <Network size={16} />
          {tr("自动排列")}
        </button>
      )}
      <button
        className={btn}
        aria-label={tr("节点属性")}
        title={tr("节点属性")}
        aria-pressed={visible}
        onClick={() => toggle(!visible)}
      >
        <PanelRight size={16} />
      </button>
      <button className={btn} title={tr("工作流属性")} aria-label={tr("工作流属性")}
        aria-pressed={!active && visible} onClick={()=>{show("");mark([]);link("");focus("")}}>
        <Settings2 size={16}/>
      </button>
    </div>
  );
  return (
    <div
      className="wf-layout flow-space"
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          show("");
          link("");
          cable.current = null;
          setTip(undefined);
          finish();
        }
      }}
    >
      <div className="flow-stage">
        {actions}
        {!list ? (
          <div
            ref={surface}
            tabIndex={0}
            className="wf-scroll"
            data-canvas=""
            style={{
              backgroundPosition: view.x + "px " + view.y + "px",
              backgroundSize:
                clamp(view.z * 22, 10, 44) +
                "px " +
                clamp(view.z * 22, 10, 44) +
                "px",
            }}
            onPointerDown={begin}
            onPointerMove={moving}
            onPointerUp={finish}
            onPointerCancel={finish}
            onLostPointerCapture={finish}
            onDoubleClick={(e) => {
              if (!working && !(e.target as Element).closest(".wf-node"))
                library(world(point(e.clientX, e.clientY)));
            }}
          >
            <div className="flow-viewport">
              <div
                className="wf-board"
                style={{
                  transform:
                    "translate(" +
                    view.x +
                    "px," +
                    view.y +
                    "px) scale(" +
                    view.z +
                    ")",
                }}
              >
                <svg width="1" height="1" aria-hidden="true">
                  {display.map((n) =>
                    n.after.map((id) => {
                      const a = display.find((v) => v.id === id);
                      if (!a) return null;
                      const x = a.x + 200,
                        y = a.y + 66,
                        u = n.x,
                        v = n.y + 66,
                        offset = Math.max(60, Math.abs(x - u) * 0.45);
                      return (
                        <path
                          key={id + n.id}
                          data-port={n.kind==="assertion"?"ui.v1":"dependency"}
                          strokeDasharray={n.kind==="assertion"?"6 4":undefined}
                          d={`M ${x} ${y} C ${x + offset} ${y} ${u - offset} ${v} ${u} ${v}`}
                          fill="none"
                          strokeWidth="2"
                        />
                      );
                    }),
                  )}
                </svg>
                {tip && cable.current && (
                  <svg width="1" height="1" aria-hidden="true">
                    <path
                      strokeDasharray="6 4"
                      strokeWidth="2"
                      fill="none"
                      d={`M ${cable.current.n.x + 200} ${cable.current.n.y + 66} Q ${tip.x} ${cable.current.n.y + 66} ${tip.x} ${tip.y}`}
                    />
                  </svg>
                )}
                {display.map((n, i) => {
                  const result = states?.[n.id];
                  const issue = problem(n);
                  const state = result?.verdict ?? result?.state ?? (issue ? "missing" : "configured");
                  const summary = result ? ((n.kind==="suite" ? result.note : result.detail) || result.note || status(result))
                    : settings(n) || issue || tr(catalog[n.kind].output);
                  const label = n.alias?.trim() || title(n);
                  return (
                    <div
                      className="wf-node"
                      key={n.id}
                      data-id={n.id}
                      data-kind={n.kind}
                      data-active={active?.id === n.id || group.includes(n.id)}
                      data-state={state}
                      data-group={catalog[n.kind].group}
                      style={{ left: n.x, top: n.y }}
                    >
                      <button className="wf-head" onClick={() => focus(n.id)}>
                        {icon(n.kind)}
                        <span title={label}>{label}</span><small>{String(i+1).padStart(2,"0")}</small>
                      </button>
                      <button className="wf-body" onClick={() => focus(n.id)} title={[nodeHint(n),summary,issue].filter(Boolean).join("\n")}>
                        <span>{summary}</span>
                        <small><b>{catalog[n.kind].driver}</b><em>{result ? status(result) : nodeStatus(n)}</em></small>
                      </button>
                      <button
                        className="wf-pin"
                        aria-label={"input " + (i + 1)}
                        title={n.kind==="assertion"?"UI · ui.v1":tr("上游依赖")}
                        onClick={() => connect(n.id)}
                      />
                      {n.kind !== "report" && (
                        <button
                          className="wf-pin out"
                          aria-label={"output " + (i + 1)}
                          title={n.kind==="ui"?"UI · ui.v1":tr("执行依赖")}
                          aria-pressed={wire === n.id}
                          onPointerDown={(e) => startCable(e, n)}
                          onPointerMove={pull}
                          onPointerUp={drop}
                          onLostPointerCapture={() => {
                            cable.current = null;
                            setTip(undefined);
                          }}
                          onClick={(e) => {
                            if (e.detail && ignoreClick.current) {
                              ignoreClick.current = false;
                              return;
                            }
                            link(wire === n.id ? "" : n.id);
                          }}
                        />
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
            {box && (
              <div
                className="flow-selection"
                style={{ left: box.x, top: box.y, width: box.w, height: box.h }}
              />
            )}
          </div>
        ) : (
          <div className="flow-list">
            {ordered.map((n, i) => (
              <button
                key={n.id}
                className="wf-row"
                aria-pressed={active?.id === n.id}
                onClick={() => focus(n.id)}
              >
                {icon(n.kind)}
                <strong>
                  {i + 1} · {n.alias?.trim() || title(n)}
                </strong>
                <span>{settings(n)}</span>
                <small>
                  {tr("上游依赖")} ·{" "}
                  {n.after
                    .map((id) => ordered.findIndex((s) => s.id === id) + 1)
                    .join(", ") || "—"}
                </small>
                {states?.[n.id] && status(states[n.id])}
              </button>
            ))}
          </div>
        )}

        {!list && (
          <>
            <div className="flow-zoom">
              <button aria-label="Zoom out" onClick={() => zoom(0.8)}>
                <ZoomOut size={16} />
              </button>
              <button onClick={() => zoom(1 / view.z)}>
                {Math.round(view.z * 100)}%
              </button>
              <button aria-label="Zoom in" onClick={() => zoom(1.25)}>
                <ZoomIn size={16} />
              </button>
              <button
                aria-label={tr("适应画布")}
                title={tr("适应画布")}
                onClick={() => autoFit()}
              >
                <Maximize size={16} />
              </button>
            </div>
            <svg
              className="flow-map"
              viewBox={[worldRect.x, worldRect.y, mapWidth, mapHeight].join(
                " ",
              )}
              onClick={(e) => {
                const m = e.currentTarget.getScreenCTM();
                if (!m) return;
                const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(
                  m.inverse(),
                );
                fitted.current = false;
                move({
                  ...view,
                  x: size.w / 2 - p.x * view.z,
                  y: size.h / 2 - p.y * view.z,
                });
              }}
            >
              {display.map((n) => (
                <rect
                  key={n.id}
                  x={n.x}
                  y={n.y}
                  rx="14"
                  width="200"
                  height="132"
                  fill={n.id === active?.id ? "var(--primary)" : "var(--muted)"}
                />
              ))}
              <rect
                x={-view.x / view.z}
                y={-view.y / view.z}
                width={size.w / view.z}
                height={size.h / view.z}
                stroke="var(--signal)"
                fill="var(--signal)"
                fillOpacity=".06"
                vectorEffect="non-scaling-stroke"
              />
            </svg>
            <small className="flow-tip">
              {wire
                ? tr("点击输入端连接或断开执行依赖")
                : tr("双击添加 · 拖动平移 · Shift 框选")}
            </small>
          </>
        )}
        <div className="flow-dock">
          <button
            aria-pressed={drawer === "ai"}
            onClick={() => show(drawer === "ai" ? "" : "ai")}
          >
            <Sparkles size={16} />
            {tr("用 AI 调整步骤")}
          </button>
          <button
            aria-pressed={drawer === "log"}
            onClick={() => show(drawer === "log" ? "" : "log")}
          >
            <Terminal size={16} />
            {tr("执行日志")} · {Object.values(states ?? {}).filter(p=>p.state!=="running").length}/{total}
          </button>
        </div>
        {drawer && (
          <section className={"flow-float flow-" + drawer}>
            <header>
              <strong>
                {tr(
                  drawer === "library"
                    ? "节点库"
                    : drawer === "ai"
                      ? "用 AI 调整步骤"
                      : "执行日志",
                )}
              </strong>
              <button
                aria-label={tr("关闭")}
                onClick={() => {
                  show("");
                  link("");
                }}
              >
                <X size={16} />
              </button>
            </header>
            {drawer === "library" ? (
              <>
                {wire && (
                  <small>
                    {tr("上游依赖")} ·{" "}
                    {title(nodes.find((n) => n.id === wire)!)}
                  </small>
                )}
                <label>
                  <Search size={16} />
                  <input
                    autoFocus
                    placeholder={tr("搜索节点或驱动")}
                    value={query}
                    onChange={(e) => search(e.target.value)}
                    onKeyDown={(e) => {
                      if (
                        e.key === "Enter" &&
                        options.length &&
                        !e.nativeEvent.isComposing
                      ) {
                        e.preventDefault();
                        pick(options[0]);
                      }
                    }}
                  />
                </label>
                {!query.trim() && !!recent.length && <div className="node-recents">
                  <small>{tr("最近使用")}</small>
                  {recent.map(k=><button key={k} disabled={nodes.length>=24} onClick={()=>pick(k)}
                    title={tr(catalog[k].title)} aria-label={tr("最近使用")+" · "+tr(catalog[k].title)}>{icon(k)}</button>)}
                </div>}
                {Object.entries(nodeGroups).map(([group, caption])=>{
                  const matches=options.filter(k=>catalog[k].group===group);
                  if (!matches.length) return null;
                  const open=!!query.trim() || !folded.includes(group);
                  return <section className="node-group" key={group} data-group={group}>
                    <button className="node-group-title" aria-expanded={open} disabled={!!query.trim()}
                      onClick={()=>fold(open?[...folded,group]:folded.filter(g=>g!==group))}>
                      <ChevronRight size={14}/>{tr(caption)}<small>{matches.length}</small>
                    </button>
                    {open && matches.map(k=><button key={k} className="wf-row" disabled={!catalog[k].protected && nodes.length>=24}
                      onClick={()=>pick(k)}>
                      {icon(k)}<span><strong>{tr(catalog[k].title)}</strong>
                      <small>{tr(catalog[k].protected ? "系统节点 · 点击定位" : catalog[k].detail)}</small></span>
                      {catalog[k].protected ? <LockKeyhole size={14}/> : <Plus size={14}/>}
                    </button>)}
                  </section>
                })}
                {!options.length && <p>{tr("未找到匹配节点")}</p>}
                <small>
                  {nodes.length} / 24 · {tr("新节点自动连接汇总报告")}
                </small>
                {!wire && !!versions.length && (
                  <details>
                    <summary>{tr("插入已保存工作流")}</summary>
                    {versions
                      .filter((v) =>
                        v.name.toLowerCase().includes(query.toLowerCase()),
                      )
                      .map((v) => (
                        <button
                          key={v.id}
                          className="wf-row"
                          onClick={() => {
                            insert(v);
                            show("");
                          }}
                        >
                          <Workflow size={16} />
                          {v.name} · {v.id.slice(0, 8)}
                        </button>
                      ))}
                  </details>
                )}
              </>
            ) : drawer === "ai" ? (
              ai
            ) : (
              results || <p>{tr("暂无执行记录")}</p>
            )}
          </section>
        )}
      </div>
      {visible && (
        <aside className="wf-box flow-inspector" style={{ width: side }}>
          <div
            role="separator"
            tabIndex={0}
            aria-label={tr("调整属性面板宽度")}
            aria-orientation="vertical"
            aria-valuenow={side}
            aria-valuemin={240}
            aria-valuemax={520}
            onPointerDown={(e) =>
              e.currentTarget.setPointerCapture(e.pointerId)
            }
            onPointerMove={(e) => {
              if (e.currentTarget.hasPointerCapture(e.pointerId))
                setSide(
                  clamp(
                    e.currentTarget.parentElement!.getBoundingClientRect()
                      .right - e.clientX,
                    240,
                    520,
                  ),
                );
            }}
            onKeyDown={(e) => {
              if (["ArrowLeft", "ArrowRight"].includes(e.key)) {
                e.preventDefault();
                setSide(
                  clamp(side + (e.key === "ArrowLeft" ? 20 : -20), 240, 520),
                );
              }
            }}
          />
          {inspector(()=>toggle(false),()=>show("log"))}
        </aside>
      )}
    </div>
  );
}
