"use client";
import {ExtensionHistory} from "./extensions";
import { askConfirm, askText } from "@testos/ui/decision";
import { useState, useEffect, useRef, useContext, type ReactNode } from "react";
import { translate as tr, useLocale } from "@testos/i18n";
import { capabilities, type Step, type Kind } from "@testos/platform/workflow";
import {
  type SourceRecord,
  type Trace,
  type Profile,
  type Finding,
  directRows,
  liveJob,
  statusOf,
  compareRuns,
  inspectResults,
  sameTask,
  canVerify,
  eventName,
} from "@testos/platform/projects";
import {
  Activity,
  Archive,
  ArrowUpRight,
  ArrowRight,
  Box,
  Check,
  ChevronRight,
  ChevronDown,
  CircleAlert,
  Clock3,
  Copy,
  FileText,
  FolderOpen,
  GitBranch,
  Globe,
  Layers,
  LayoutGrid,
  List,
  MoreHorizontal,
  Play,
  Plus,

  Search,
  Settings2,
  Sparkles,
  Star,
  Square,
  Workflow,
  X,
  Radio,
  Maximize2,
  Minimize2,
  FileCheck2,
} from "lucide-react";
import {
  useProjects,
  Scoped,
  Overview,
  ProofImages,
  TaskList,
  TracePanel,
  IssueList,
  LinkRecord,
  Assets,
} from "./project-space";
import { PlanContext, useAgentPage } from "./workspace-agent";
import {inputLabels,inputUsage,valueOfInput} from "@testos/platform/inputs";
import {RunReport,Evidence} from "./workbench";
import { AssetDetail, LibraryFrame, ResizeHandle, useAssetSelection } from "./library-frame";
import { readSamples } from "@testos/platform/sample-data";
import { IntentComposer } from "./workspace";

type Scope = ReturnType<typeof useProjects>;
const primary = "button button-primary",
  secondary = "button button-secondary";
const names: Record<string, string> = {
  spaces: "项目",
  ai: "测试任务",
  execution: "执行中心",
  assets: "测试资产",
  issues: "问题中心",
  evidence: "测试报告",
};
const text: Record<string, string> = {
  done: "已完成",
  review: "待复核",
  blocked: "受阻",
  running: "执行中",
  queued: "等待执行",
  unknown: "状态待核实",
  saved: "未运行",
  pass: "通过",
  fail: "失败",
  verified: "已复核",
  again: "再次出现",
  retry: "待复测",
  skipped: "未执行",
};
const slug = (s: string) => s.slice(0, 8);
const nameOf = (t: Trace) =>
  (t.run?.debug ? tr("局部调试") + " · " : "") +
  (t.name &&
  !/^(未命名工作流|Untitled workflow|Unnamed workflow)$/i.test(t.name)
    ? t.name
    : (t.version?.nodes || t.run?.plan || [])
        .filter((n) => n.kind !== "report")
        .map((n) => n.alias || tr(capabilities[n.kind].title))
        .join(" + ") || tr("历史测试") + " · " + when(t.time));
const when = (s: string) =>
  !s || isNaN(+new Date(s))
    ? "—"
    : new Date(s).toLocaleString(document.documentElement.lang || "zh-CN", {
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      });
const steps = (t: Trace) => t.version?.nodes || t.run?.plan || [];
const idFor = (t: Trace) => JSON.stringify([t.project, t.task]);
function nativeStatus(x: SourceRecord) {
  if (x.status === "RUNNING") return "running";
  if (x.status === "PENDING") return "queued";
  if (x.status === "UNKNOWN") return "unknown";
  if (
    x.status === "ERROR" ||
    x.status === "CANCELLED" ||
    (x.validity && x.validity !== "VALID")
  )
    return "review";
  if (x.result === "FAIL") return "fail";
  if (x.result === "BLOCK" || x.decision === "BLOCK") return "blocked";
  return x.result === "PASS" ? "pass" : "review";
}
function phase(t: Trace) {
  if (!t.run) return "saved";
  const state = statusOf(t.run);
  if (state === "running" && !liveJob(t.id)) return "unknown";
  if (t.run.debug && state === "done") return "done";
  if (
    state === "done" &&
    inspectResults(t).total &&
    inspectResults(t).unknown === 0 &&
    inspectResults(t).fail === 0
  )
    return "pass";
  return state;
}
function Badge({ state }: { state: string }) {
  return (
    <span className="pc-badge" data-tone={state}>
      <i />
      {tr(text[state] || state)}
    </span>
  );
}
function usePref(key: string, initial: string) {
  const [value, set] = useState(() => {
    try {
      return localStorage.getItem(key) ?? initial;
    } catch {
      return initial;
    }
  });
  return [
    value,
    (v: string) => {
      set(v);
      try {
        localStorage.setItem(key, v);
      } catch {}
    },
  ] as const;
}
function IconButton({
  title,
  click,
  children,
  active,
}: {
  title: string;
  click: () => void;
  children: ReactNode;
  active?: boolean;
}) {
  return (
    <button
      type="button"
      title={tr(title)}
      aria-label={tr(title)}
      aria-pressed={active}
      className="pc-icon"
      onClick={click}
    >
      {children}
    </button>
  );
}
function Groups({
  id,
  page,
  count,
  children,
}: {
  id: string;
  page: string;
  count: number;
  children: ReactNode;
}) {
  const c = useProjects(),
    p = c.projects.find((a) => a.id === id);
  const [collapsed, set] = usePref(c.key + ".collapse." + page + "." + id, "0");
  if (c.id) return <div className="pc-single">{children}</div>;
  return (
    <section className="pc-group">
      <button
        className="pc-collapse"
        aria-expanded={collapsed !== "1"}
        onClick={() => set(collapsed === "1" ? "0" : "1")}
      >
        {collapsed === "1" ? <ChevronRight /> : <ChevronDown />}
        <Box />
        {p?.name || tr("项目不可用")}
        {p?.archived && " · " + tr("已归档")}
        {p && c.projects.filter((k) => k.name === p.name).length > 1 && (
          <small>{slug(id)}</small>
        )}{" "}
        <span>{count}</span>
      </button>
      {collapsed !== "1" && children}
    </section>
  );
}
function Drawer({
  label,
  close,
  children,
  wide = false,
}: {
  label: string;
  close: () => void;
  children: ReactNode;
  wide?: boolean;
}) {
  const panel = useRef<HTMLElement>(null);
  const [width,setWidth]=usePref("testos.inspector."+(wide?"wide":"standard"),wide?"1040":"550");
  const pixels=Math.max(380,Math.min(1320,Number(width)||550));
  useEffect(() => {
    const back = document.activeElement as HTMLElement | null;
    const el = panel.current;
    el?.focus();
    const key = (e: KeyboardEvent) => {
      if (
        document.querySelector(
          ".modal-backdrop,.px-shade,.agent-panel:not([hidden])",
        )
      )
        return;
      if (e.key === "Escape") close();
      if (e.key === "Tab" && el) {
        const items = Array.from(
          el.querySelectorAll<HTMLElement>(
            "button:not(:disabled),a[href],input,select,textarea,summary",
          ),
        ).filter((n) => n.offsetParent !== null);
        const first = items[0],
          last = items.at(-1);
        if (
          e.shiftKey &&
          (document.activeElement === first || document.activeElement === el)
        ) {
          e.preventDefault();
          last?.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first?.focus();
        }
      }
    };
    window.addEventListener("keydown", key);
    return () => {
      window.removeEventListener("keydown", key);
      back?.focus({ preventScroll: true });
    };
  }, []);
  return (
    <div
      className="pc-shade"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) close();
      }}
    >
      <aside
        className={"pc-drawer" + (wide ? " pc-wide" : "")}
        style={{width:"min("+pixels+"px,96vw)"}}
        role="dialog"
        aria-modal="true"
        aria-label={label}
        tabIndex={-1}
        ref={panel}
      >
        <ResizeHandle value={pixels} change={w=>setWidth(String(w))} min={380} max={1320} reset={wide?1040:550} reverse label="调整详情宽度"/>
        <header>
          <h2>{label}</h2>
          <IconButton title="关闭" click={close}>
            <X />
          </IconButton>
        </header>
        <div className="pc-scroll">{children}</div>
      </aside>
    </div>
  );
}
function Mini({ nodes }: { nodes: Step[] }) {
  if (!nodes.length) return <small>—</small>;
  const layers = new Map<string, number>();
  for (let i = 0; i < nodes.length; i++)
    for (const n of nodes)
      layers.set(
        n.id,
        n.after.reduce((a, k) => Math.max(a, (layers.get(k) ?? 0) + 1), 0),
      );
  const lanes = Array.from(new Set(layers.values()))
    .sort((a, b) => a - b)
    .map((d) => nodes.filter((n) => layers.get(n.id) === d));
  const coords = new Map<string, number[]>(),
    height = Math.max(...lanes.map((n) => n.length)) * 20;
  lanes.forEach((lane, i) =>
    lane.forEach((n, j) =>
      coords.set(n.id, [
        10 + i * 34,
        height / 2 + (j - (lane.length - 1) / 2) * 20,
      ]),
    ),
  );
  const label = nodes
    .map((n) => n.alias || tr(capabilities[n.kind].title))
    .join(" · ");
  return (
    <span className="pc-mini" aria-label={label} title={label} tabIndex={0}>
      <svg
        viewBox={"0 0 " + (lanes.length * 34 - 14) + " " + height}
        preserveAspectRatio="xMinYMid meet"
      >
        {nodes.map((n) =>
          n.after.map((k) => {
            const a = coords.get(k),
              b = coords.get(n.id)!;
            if (!a) return null;
            return (
              <path
                key={k + n.id}
                d={
                  "M" +
                  a.join(" ") +
                  " C" +
                  (a[0] + 16) +
                  " " +
                  a[1] +
                  " " +
                  (b[0] - 16) +
                  " " +
                  b[1] +
                  " " +
                  b.join(" ")
                }
                stroke="currentColor"
                strokeWidth={1.5}
                fill="none"
                opacity=".6"
              />
            );
          }),
        )}
        {nodes.map((n) => {
          const [x, y] = coords.get(n.id)!;
          return (
            <g key={n.id} transform={"translate(" + x + " " + y + ")"}>
              <rect
                x="-6"
                y="-6"
                width="12"
                height="12"
                rx="4"
                fill="var(--surface)"
                stroke={n.kind === "report" ? "var(--pc-teal)" : "currentColor"}
              />
              <circle
                r="2"
                fill={n.kind === "report" ? "var(--pc-teal)" : "currentColor"}
              />
            </g>
          );
        })}
      </svg>
      <span>{label}</span>
    </span>
  );
}
type Linked = SourceRecord & { project: string };
function sourceRows(c: Scope) {
  return directRows(c.info.rows, c.port.records || [])
    .map((e) => ({ ...e, project: c.ownerOf(e.source, e.id) }))
    .filter((e) =>
      c.id
        ? e.project === c.id
        : c.projects.some((a) => a.id === e.project),
    );
}
function Trend({ runs, related = [] }: { runs: Trace[]; related?: Linked[] }) {
  const c = useProjects();
  const recent = [
    ...runs.map((t) => ({
      id: t.id,
      state: phase(t),
      time: t.time,
      open: () => c.open(t, unfinished(phase(t)) ? "execution" : "evidence"),
    })),
    ...related
      .filter((e) => e.source !== "ai")
      .map((e) => ({
        id: e.id,
        state: nativeStatus(e),
        time: e.time,
        open: e.open,
      })),
  ]
    .sort((a, b) => (Date.parse(b.time) || 0) - (Date.parse(a.time) || 0))
    .slice(0, 24);
  return (
    <div className="px-trend pc-trend" aria-label={tr("最近运行状态")}>
      {Array.from({ length: 24 - recent.length }, (_, i) => (
        <i key={i} />
      ))}
      {recent.reverse().map((r, i) => (
        <button
          key={r.id + ":" + i}
          data-tone={r.state}
          title={when(r.time) + " · " + tr(text[r.state])}
          onClick={r.open}
        />
      ))}
    </div>
  );
}
function Facts({ row }: { row?: Trace }) {
  const c = useProjects();
  useAgentPage(
    c.id || row
      ? {
          id: "project-" + c.id + c.port.page + (row?.id || ""),
          title: tr(names[c.port.page] || "项目概览"),
          hint: tr("只共享当前视图的任务、执行和问题统计。"),
          facts: [
            "Tasks " + c.tasks.length,
            "Runs " + c.runs.length,
            "Open findings " + c.issues.filter((i) => !i.verified).length,
            "Repeated " + c.issues.filter((i) => i.events.length > 1).length,
            ...Object.values(row?.run?.items || {}).map(
              (s, i) =>
                "Step " +
                (i + 1) +
                " · " +
                s.state +
                " · " +
                (s.verdict || s.business || "—"),
            ),
          ],
        }
      : null,
  );
  return null;
}
export function ProjectHome() {
  const c = useProjects(),
    p = c.current!,
    planner = useContext(PlanContext);
  const [goal, setGoal] = useState("");
  return (
    <div className="os-home pc-home">
      <Facts />
      <section className="os-home-hero">
        <span className="os-eyebrow">TESTING WORKSPACE</span>
        <h1>{tr("今天，你想验证什么？")}</h1>
        {p.archived ? (
          <p>{tr("已归档")}</p>
        ) : (
          <IntentComposer
            goal={goal}
            change={setGoal}
            hint={p.name}
            limit={c.web ? 4000 : 1000}
            start={() =>
              goal.trim() && planner
                ? planner.start(goal.trim())
                : c.go({ page: "new" })
            }
          />
        )}
      </section>
      <div className="px-board pc">
        <div className="pc-homegrid">
          <section className="px-card">
            <header>
              <h2>{tr("继续工作")}</h2>
              <button onClick={() => c.go({ page: "ai" })}>
                {tr("测试任务")} →
              </button>
            </header>
            <Trend runs={c.runs} related={sourceRows(c)} />
            <TaskList rows={c.tasks.slice(0, 5)} />
          </section>
          <section className="px-card">
            <header>
              <h2>{tr("需要你关注")}</h2>
              <CircleAlert />
            </header>
            <button
              className="pc-note"
              onClick={() => c.go({ page: "issues" })}
            >
              {tr("待复核问题")}{" "}
              <strong>{c.issues.filter((f) => !f.verified).length}</strong>
              <ArrowUpRight />
            </button>
            <button
              className="pc-note"
              onClick={() => c.go({ page: "spaces", tab: "targets" })}
            >
              <Settings2 />
              {tr("项目设置")} · {p.name}
            </button>
          </section>
        </div>
      </div>
    </div>
  );
}
type Sheet = {
  kind: string;
  id?: string;
  t?: Trace;
  f?: Finding;
  source?: SourceRecord;
};
type Show = (s: Sheet) => void;
function ProjectGrid({
  list,
  show,
  view,
  external,
}: {
  list: Profile[];
  show: Show;
  view: string;
  external: Linked[];
}) {
  const c = useProjects();
  return (
    <section className={"pc-grid " + view}>
      {list.map((p, i) => {
        const related = external.filter((e) => e.project === p.id),
          native = related.filter((e) => e.source !== "ai");
        const runs = c.runs.filter((t) => t.project === p.id),
          n =
            related.length -
            native.length +
            c.tasks.filter((t) => t.project === p.id).length,
          open =
            native.filter((e) =>
              ["review", "fail", "blocked"].includes(nativeStatus(e)),
            ).length +
            c.issues.filter((f) => f.events[0].project === p.id && !f.verified)
              .length;
        const assessed = runs.filter(
          (r) =>
            !r.run?.debug &&
            (phase(r) === "pass" ||
              (phase(r) === "blocked" &&
                Object.values(r.run!.items).some(
                  (x) => x.business === "BLOCK" || x.verdict === "FAIL",
                ))),
        );
        const last = [...native, ...runs]
          .map((x) => x.time)
          .sort((a, b) => Date.parse(b) - Date.parse(a))[0];
        const measured = native.filter(
          (e) =>
            ["pass", "fail"].includes(nativeStatus(e)) || e.result === "BLOCK",
        );
        const pass =
          assessed.filter((r) => phase(r) === "pass").length +
          measured.filter((e) => nativeStatus(e) === "pass").length;
        const total = assessed.length + measured.length;
        return (
          <article key={p.id} className="pc-project" data-accent={i % 4}>
            <header>
              <button
                className="pc-ident"
                onClick={() =>
                  p.archived
                    ? show({ kind: "manage", id: p.id })
                    : c.activate(p.id)
                }
              >
                <span className="pc-glyph">
                  <Box />
                </span>
                <span>
                  <strong>{p.name}</strong>
                  <small>
                    {p.archived
                      ? tr("已归档")
                      : p.description ||
                        [
                          ...new Set(
                            p.targets.map((t) =>
                              tr(
                                {
                                  web: "网站",
                                  folder: "工程目录",
                                  api: "API",
                                  device: "设备",
                                }[t.kind],
                              ),
                            ),
                          ),
                        ].join(" · ") ||
                        tr("尚未登记对象")}
                    {c.projects.filter((x) => x.name === p.name).length > 1
                      ? " · " + slug(p.id)
                      : ""}
                  </small>
                </span>
              </button>
              <IconButton
                title="项目设置"
                click={() => show({ kind: "manage", id: p.id })}
              >
                <MoreHorizontal />
              </IconButton>
            </header>
            <div className="pc-activity">
              <div>
                <small>{tr("最近运行状态")}</small>
                <small>{last ? when(last) : tr("未运行")}</small>
              </div>
              <Trend runs={runs} related={related} />
            </div>
            <footer>
              <span title={tr("明确判定的运行通过占比")}>
                {tr("通过率")}{" "}
                <b>{total ? Math.round((100 * pass) / total) + "%" : "—"}</b>
              </span>
              <span>
                {tr("测试任务")} <b>{n}</b>
              </span>
              <span>
                {tr("待复核")} <b data-tone={open ? "blocked" : ""}>{open}</b>
              </span>
            </footer>
          </article>
        );
      })}
      {c.port.manage && list.length > 0 && !c.id && (
        <button className="pc-create" onClick={() => c.show(true)}>
          <Plus />
          {tr("新建项目")}
        </button>
      )}
    </section>
  );
}
function prep(t: Trace, tab?: string) {
  return { page: "new", tab, id: t.id, row: t };
}
function TaskRow({ t, show }: { t: Trace; show: Show }) {
  const c = useProjects(),
    same = c.rows.filter((a) => sameTask(a, t)),
    versions = same.filter((a) => a.version),
    last = same.find((a) => a.run),
    plan = versions[0] || t,
    enabled =
      !c.projects.find((p) => p.id === t.project)?.archived &&
      !!steps(plan).length &&
      !plan.run?.debug;
  return (
    <div className="pc-task pc-line">
      <button
        className="pc-ident"
        onClick={() =>
          enabled
            ? c.activate(t.project, prep(plan))
            : show({ kind: "task", t })
        }
      >
        <Workflow />
        <span>
          <strong>{nameOf(t)}</strong>
          <small>
            {when(t.time)}
            {t.goal ? " · " + t.goal : ""}
          </small>
        </span>
      </button>
      <Mini nodes={steps(plan)} />
      <span className="pc-ver">
        {versions.length ? "v" + versions.length : "—"}
      </span>
      <Badge state={last ? phase(last) : "saved"} />
      <div className="pc-flex">
        {enabled && (
          <IconButton
            title="预览并执行"
            click={() => c.activate(t.project, prep(plan, "preview"))}
          >
            <Play />
          </IconButton>
        )}
        <IconButton title="版本与操作" click={() => show({ kind: "task", t })}>
          <MoreHorizontal />
        </IconButton>
      </div>
    </div>
  );
}
function TaskPanel({ t, close }: { t: Trace; close: () => void }) {
  const c = useProjects(),
    same = c.rows.filter((a) => sameTask(a, t)),
    p = same.find((x) => x.version) || t,
    key = idFor(t),
    props = c.info.b.tasks?.[key] || {};
  const patch = (v: typeof props) =>
    c.change((b) => {
      b.tasks ??= {};
      b.tasks[key] = { ...b.tasks[key], ...v };
    });
  return (
    <>
      <h2>{nameOf(t)}</h2>
      <Mini nodes={steps(p)} />
      <div className="px-actions">
        {!c.projects.find((a) => a.id === t.project)?.archived && (
          <>
            <button
              className={secondary}
              onClick={async () => {
                const n = await askText(tr("任务名称"), tr("重命名任务"), {initial: nameOf(t), limit: 100});
                if (n) {
                  patch({ title: n.slice(0, 100) });
                  close();
                }
              }}
            >
              {tr("重命名")}
            </button>
            <button
              className={secondary}
              onClick={() => patch({ favorite: !props.favorite })}
            >
              <Star />
              {tr(props.favorite ? "取消收藏" : "收藏")}
            </button>
            {!!steps(p).length && !p.run?.debug && (
              <button
                className={secondary}
                onClick={() => c.activate(t.project, prep(p, "copy"))}
              >
                <Copy />
                {tr("复制任务")}
              </button>
            )}
            <button
              className={secondary}
              onClick={() => {
                patch({ archived: !props.archived });
                close();
              }}
            >
              <Archive />
              {tr(props.archived ? "恢复" : "归档")}
            </button>
          </>
        )}
      </div>
      <h3>{tr("同一任务的版本与执行")}</h3>
      <TaskList rows={same} />
    </>
  );
}

function Clock({
  start,
  end,
  live,
}: {
  start: string;
  end?: string;
  live: boolean;
}) {
  const [now, tick] = useState(Date.now);
  useEffect(() => {
    if (!live) return;
    const i = setInterval(() => tick(Date.now()), 1000);
    return () => clearInterval(i);
  }, [live]);
  const seconds = Math.max(
    0,
    Math.floor(
      ((end ? Date.parse(end) : live ? now : NaN) - Date.parse(start)) / 1000,
    ),
  );
  return (
    <time>
      {Number.isFinite(seconds)
        ? [
            Math.floor(seconds / 3600),
            Math.floor(seconds / 60) % 60,
            seconds % 60,
          ]
            .map((n) => String(n).padStart(2, "0"))
            .join(":")
        : "—"}
    </time>
  );
}
function FlowSteps({ t }: { t: Trace }) {
  const r = t.run!,
    state = phase(t);
  return (
    <div className="pc-steps">
      {Object.entries(r.labels).map(([id, kind], i) => {
        const proof = r.items[id];
        const s =
          proof?.business === "BLOCK" || proof?.verdict === "FAIL"
            ? "blocked"
            : proof?.state;
        return (
          <span key={id} data-tone={s === "running" ? state : s}>
            {s === "done" ? (
              <Check />
            ) : s === "blocked" ? (
              <CircleAlert />
            ) : s === "running" && state === "running" ? (
              <Radio />
            ) : (
              <span>{i + 1}</span>
            )}
            {tr(capabilities[kind as Kind]?.title || kind)}
          </span>
        );
      })}
    </div>
  );
}
function RunCard({ t }: { t: Trace }) {
  const c = useProjects(),
    r = t.run!,
    s = phase(t),
    job = liveJob(t.id),
    live = s === "running",
    items = Object.values(r.items),
    total=Object.keys(r.labels).length,
    finished=Object.keys(r.labels).filter(id=>r.items[id]&&r.items[id].state!=="running").length;
  return (
    <article className={"pc-run" + (live ? " live" : "")}>
      <header>
        <button className="pc-ident" onClick={() => c.open(t, "execution")}>
          <Activity />
          <strong>{nameOf(t)}</strong>
        </button>
        <div className="pc-flex">
          <Badge state={s} />
          <Clock start={r.time} end={r.finished} live={live} />
        </div>
      </header>
      {live&&total>0&&<progress className="pc-progress" max={total} value={finished} aria-label={tr("执行进度")}/>}
      <FlowSteps t={t} />
      <footer>
        <small>
          {live
            ? items.find((i) => i.state === "running")?.note
            : s === "unknown"
              ? tr("离开后无法确认执行状态，请核对原运行。")
              : when(t.time)}{" "}
          · {items.filter((i) => i.state === "done").length}/
          {Object.keys(r.labels).length} {tr("已完成")}
        </small>
        <div className="pc-flex">
          {job && !job.stopped && (
            <IconButton
              title="停止后续步骤"
              click={async () => {
                if (await askConfirm(tr("停止后续步骤") + "?", tr("停止后续步骤"), true)) {
                  job.stopped = true;
                  window.dispatchEvent(new Event(eventName));
                }
              }}
            >
              <Square />
            </IconButton>
          )}
          <button className="pc-link" onClick={() => c.open(t, "execution")}>
            {tr("查看执行")} <ArrowRight />
          </button>
        </div>
      </footer>
    </article>
  );
}
function SummaryRow({
  t,
  execution,
  compare,
}: {
  t: Trace;
  execution: boolean;
  compare: () => void;
}) {
  const c = useProjects(),
    r = t.run!,
    stats = inspectResults(t),
    open = () => c.open(t, execution ? "execution" : "evidence");
  return (
    <div className="pc-line pc-summary">
      <button className="pc-ident" onClick={open}>
        {execution ? <Activity /> : <FileText />}
        <span>
          <strong>{nameOf(t)}</strong>
          <small>
            {when(t.time)} · {r.build || slug(r.id)}
          </small>
        </span>
      </button>
      {execution ? (
        <Clock start={r.time} end={r.finished} live={false} />
      ) : (
        <div className="pc-smallgraph">
          <span>
            {tr("通过")} {stats.pass} / {stats.total}
          </span>
          <div>
            {[stats.pass, stats.fail, stats.unknown].map((n, i) => (
              <i key={i} style={{ flex: n }} />
            ))}
          </div>
        </div>
      )}
      <Badge state={phase(t)} />
      <div className="pc-flex">
        {!execution && (
          <IconButton title="对比报告" click={compare}>
            <GitBranch />
          </IconButton>
        )}
        <IconButton
          title={execution ? "查看执行" : "查看完整报告"}
          click={open}
        >
          <ChevronRight />
        </IconButton>
      </div>
    </div>
  );
}
function Distribution({ t }: { t: Trace }) {
  const { pass, unknown, fail, total } = inspectResults(t);
  const a = total ? (pass / total) * 100 : 0,
    b = total ? ((pass + fail) / total) * 100 : 0;
  return (
    <div className="pc-distribution">
      <div
        className="pc-ring"
        title={tr("明确通过的步骤占比")}
        style={{
          background:
            "conic-gradient(var(--pc-teal) " +
            a +
            "%,var(--danger) " +
            a +
            "% " +
            b +
            "%,var(--border-strong) " +
            b +
            "%)",
        }}
      >
        <b>{total ? Math.round(a) + "%" : "—"}</b>
      </div>
      {[
        [tr("测试步骤"), total],
        [tr("通过"), pass],
        [tr("失败或受阻"), fail],
        [tr("未验证"), unknown],
      ].map(([name, n]) => (
        <div key={name}>
          <b>{n}</b>
          <small>{name}</small>
        </div>
      ))}
    </div>
  );
}
function WorkflowReport({t}:{t:Trace}){
  const project=useProjects().projects.find(p=>p.id===t.project);
  const r=t.run!;
  const keys=Object.keys(r.labels).filter(k=>r.labels[k]!=="report");
  const [selected,pick]=useState<number>();
  const anchor=useRef<HTMLDivElement>(null);
  const lines=keys.map((k,id)=>{
    const item=r.items[k], n=r.plan?.find(s=>s.id===k);
    const status=!item||item.state==="skipped"?"NOT_RUN":item.state==="running"?"RUNNING":
      item.state==="blocked"||item.verdict==="FAIL"||item.business==="BLOCK"||item.note==="BLOCK"?"BLOCK":
      item.state!=="done"||item.verdict==="INCONCLUSIVE"?"INCONCLUSIVE":item.verdict||item.business||"NOT_ASSESSED";
    return {id,label:tr(capabilities[r.labels[k] as Kind]?.title||r.labels[k]),status,
      expected:n?.kind==="assertion"?tr("发现问题")+" = 0 · "+tr("已验证控件")+" ≥ "+(n.minimum??0):undefined,
      observed:item?.output?item.detail:item?.note,source:[r.goalRef,...(n?.inputs||[]).map(i=>(i.code||tr(inputLabels[i.kind]))+" v"+i.version)].filter(Boolean).join(" · "),note:item?.detail||item?.note,raw:item};
  });
  const metrics:Record<string,unknown>={};
  const gaps:string[]=[];
  keys.forEach((k,i)=>{
    const out=r.items[k]?.output;
    const value=r.items[k]?.measurement;
    if(value?.type==="metric.v1"&&Number.isSafeInteger(value.value))
      metrics[(i+1)+" · "+lines[i].label]={[value.field]:value.value};
    if(out){
      const {registered,loaded,verified,failed,gaps:missing,findings,expected}=out;
      metrics[(i+1)+" · "+lines[i].label]={registered,loaded,verified,failed,gaps:missing,findings,expected};
      if(missing)gaps.push(lines[i].label+" · "+tr("采集缺口")+" "+missing);
    }
  });
  for(const ref of new Set((r.plan||[]).flatMap(n=>n.inputs?.filter(i=>i.kind==="requirement").map(i=>i.id)??[]))){
    const covered=(r.plan||[]).filter(n=>n.inputs?.some(i=>i.id===ref));
    const req=covered[0].inputs!.find(i=>i.id===ref)!;
    const basis=req.code+" v"+req.version;
    metrics[basis]={linked:covered.length,assessed:covered.filter(n=>["PASS","FAIL","BLOCK"].includes(lines[keys.indexOf(n.id)]?.status)&&r.items[n.id]?.state!=="blocked").length};
    if(covered.some(n=>!["PASS","FAIL","BLOCK"].includes(lines[keys.indexOf(n.id)]?.status)||r.items[n.id]?.state==="blocked"))
      gaps.push(basis+" · "+tr("存在未判定步骤，请核对原始报告。"));
  }
  if(r.debug)gaps.push(tr("局部结果不能替代完整回归。"));
  const proof=selected===undefined?undefined:r.items[keys[selected]];
  return <>
   <RunReport title={nameOf(t)} id={r.id} states={[tr(text[phase(t)]||phase(t))]}
    fields={[[tr("项目"),r.owner?.name||project?.name||tr("历史记录")],[tr("版本"),r.versionId||tr("运行快照")],
      [tr("执行时间"),when(t.time)],[tr("需求编号"),r.goalRef||"—"],[tr("计划指纹"),r.digest||"—"],
      ...(r.plan||[]).flatMap((n,index)=>(n.inputs||[]).map(i=>[
       "#"+(index+1)+" · "+tr(inputLabels[i.kind])+" v"+i.version+" · "+tr(inputUsage[i.kind]),valueOfInput(n,i)] as [string,string]))]}
    rows={lines} gaps={gaps} observations={Object.keys(metrics).length?metrics:undefined}
    inspect={id=>{pick(id);requestAnimationFrame(()=>anchor.current?.scrollIntoView({block:"start"}))}}>
    <p>{tr("按步骤统计，发布结论请核对原始报告。")}</p>
   </RunReport>
   <div ref={anchor}>{selected!==undefined&&<Evidence description={tr("按步骤统计，发布结论请核对原始报告。")} rows={lines}
     active={selected} onPick={pick} viewer={<div className="ev-code">
      <strong>{lines[selected]?.label}</strong><p>{proof?.detail||proof?.note||tr("未执行")}</p>
      {proof?.output&&proof.id&&<ProofImages key={proof.id} ticket={proof.id} images={proof.output.images}/>}
      <code>{proof?.hash}</code>
     </div>}/>}</div>
  </>
}
function ReportCard({ t, compare }: { t: Trace; compare: () => void }) {
  const c = useProjects(),
    r = t.run!,
    state = phase(t);
  return (
    <article className="pc-report">
      <header>
        <button className="pc-ident" onClick={() => c.open(t, "evidence")}>
          <FileCheck2 />
          <span>
            <strong>{nameOf(t)}</strong>
            <small>
              {when(t.time)} ·{" "}
              {r.owner?.targets[0]?.environment || tr("运行快照")} {r.build}
            </small>
          </span>
        </button>
        <Badge state={state} />
      </header>
      <Distribution t={t} />
      <footer>
        <small>{tr("按步骤统计，发布结论请核对原始报告。")}</small>
        <div className="pc-flex">
          <button className="pc-link" onClick={compare}>
            {tr("对比报告")}
          </button>
          <button className={secondary} onClick={() => c.open(t, "evidence")}>
            {tr("查看完整报告")}
            <ArrowRight />
          </button>
        </div>
      </footer>
    </article>
  );
}
function Compare({ t }: { t: Trace }) {
  const c = useProjects(),
    others = c.runs.filter(
      (a) => sameTask(a, t) && a.id !== t.id && !unfinished(phase(a)),
    );
  const [target, pick] = useState(
    (others.find((r) => compareRuns(t, r)) || others[0])?.id || "",
  );
  const r = others.find((x) => x.id === target);
  if (!r) return <p>{tr("该任务没有其他已结束的运行。")}</p>;
  const comparable = compareRuns(t, r);
  return (
    <>
      <h3>
        {nameOf(t)} · {when(t.time)}
      </h3>
      <Distribution t={t} />
      <select value={target} onChange={(e) => pick(e.target.value)}>
        {others.map((x) => (
          <option key={x.id} value={x.id}>
            {when(x.time)} · {x.run?.build || slug(x.id)}
          </option>
        ))}
      </select>
      <Distribution t={r} />
      <p>
        {tr(
          comparable
            ? "计划摘要与对象一致，仅比较步骤记录。"
            : "计划或对象不同，不能据此判断回归。",
        )}
      </p>
      {comparable &&
        Object.entries(t.run!.labels).map(([id, k]) => {
          const from = r.run!.items[id],
            to = t.run!.items[id];
          return (
            <div className="pc-note" key={id}>
              {tr(capabilities[k as Kind]?.title || k)}
              <small>
                {from?.verdict || from?.business || from?.state || "—"} →{" "}
                {to?.verdict || to?.business || to?.state || "—"}
              </small>
            </div>
          );
        })}
      <button className={secondary} onClick={() => c.open(r, "evidence")}>
        {tr("查看原始报告")}
      </button>
    </>
  );
}
function AgentButton() {
  const a = useContext(PlanContext);
  return a ? (
    <button className={secondary} onClick={() => a.open()}>
      <Sparkles />
      {tr("请 Agent 解读")}
    </button>
  ) : null;
}
function Details({
  t,
  execution,
  show,
}: {
  t: Trace;
  execution: boolean;
  show: Show;
}) {
  const c = useProjects(),
    r = t.run!,
    [selected, select] = useState(""),
    [full, expand] = useState(false);
  const items = Object.entries(r.items),
    id =
      selected ||
      items.find(
        ([, v]) =>
          v.state === "running" ||
          v.state === "blocked" ||
          v.business === "BLOCK",
      )?.[0] ||
      items[0]?.[0];
  const v = r.items[id],
    output = v?.output;
  useEffect(() => {
    if (!full) return;
    const escape = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !document.querySelector(".agent-panel"))
        expand(false);
    };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [full]);
  const records =
    c.port.records?.filter(
      (a) =>
        a.source !== "ai" &&
        !!a.id &&
        items.some(([, item]) => item.id === a.id),
    ) || [];
  return (
    <div className={"pc-detail" + (full ? " pc-full" : "")}>
      <header>
        <div className="pc-flex">
          {full && <strong>{nameOf(t)}</strong>}
          <Badge state={phase(t)} />
          <Clock
            start={t.time}
            end={r.finished}
            live={phase(t) === "running"}
          />
        </div>
        <div className="pc-flex">
          <AgentButton />
          {execution ? (
            <IconButton
              title={full ? "退出全屏" : "全屏"}
              click={() => expand(!full)}
            >
              {full ? <Minimize2 /> : <Maximize2 />}
            </IconButton>
          ) : (
            <>
              <button
                className={secondary}
                onClick={() => show({ kind: "compare", t })}
              >
                <GitBranch />
                {tr("对比报告")}
              </button>

            </>
          )}
        </div>
      </header>
      {execution ? (
        <section className="pc-console">
          <aside>
            <h3>{tr("执行步骤")}</h3>
            {Object.entries(r.labels).map(([key, k]) => (
              <button
                key={key}
                onClick={() => select(key)}
                aria-pressed={key === id}
              >
                <i data-tone={r.items[key]?.state} />
                {tr(capabilities[k as Kind]?.title || k)}
              </button>
            ))}
          </aside>
          <div className="pc-monitor">
            <Activity />
            <h2>{tr(capabilities[r.labels[id] as Kind]?.title || "执行")}</h2>
            <p>
              {v?.note || tr(phase(t) === "unknown" ? "状态待核实" : "未执行")}
            </p>
            {output && v?.id && (
              <ProofImages key={v.id} ticket={v.id} images={output.images} />
            )}
            {v?.detail && <pre>{v.detail}</pre>}
            {output && (
              <div className="pc-counters">
                {[
                  [tr("已验证控件"), output.verified],
                  [tr("发现问题"), output.findings],
                  [tr("采集缺口"), output.gaps],
                ].map(([s, n]) => (
                  <span key={s}>
                    {s}
                    <b>{n}</b>
                  </span>
                ))}
              </div>
            )}
            {phase(t) === "unknown" && (
              <small>{tr("离开后无法确认执行状态，请核对原运行。")}</small>
            )}
          </div>
          <section>
            <h3>{tr("执行日志")}</h3>
            {items.map(([key, item]) => (
              <p key={key}>
                <time>{when(item.observedAt || "")}</time>　
                {tr(capabilities[r.labels[key] as Kind]?.title || "节点")}　
                {item.note}
              </p>
            ))}
          </section>
        </section>
      ) : (
        <WorkflowReport key={r.id} t={t}/>
      )}
      {records.length > 0 && (
        <div className="px-actions">
          {records.map((a) => (
            <button className={secondary} key={a.id} onClick={a.open}>
              <FileText />
              {tr("查看原始报告")} · {a.name}
            </button>
          ))}
        </div>
      )}
      <TracePanel row={t} />
    </div>
  );
}
function problem(f: Finding) {
  const t = f.events[0],
    v = t.run!.items[f.node],
    k = t.run!.labels[f.node];
  const type =
    v.verdict === "FAIL"
      ? "验收检查"
      : v.business === "BLOCK" || v.note === "BLOCK"
        ? "测试受阻"
        : "执行异常";
  const reason =
    v.note === "BLOCK"
      ? tr("存在未通过的检查，请核对用例证据")
      : v.note === "FAIL"
        ? tr("未达到验收标准")
        : v.note;
  return {
    type,
    reason,
    title: tr(capabilities[k as Kind]?.title || k) + " · " + reason,
  };
}
function issueState(c: Scope, f: Finding) {
  return f.verified
    ? "verified"
    : f.note
      ? "again"
      : c.runs.some((r) => canVerify(f.events[0], r, f.node))
        ? "retry"
        : "review";
}
function ProblemCard({ f, show }: { f: Finding; show: Show }) {
  const c = useProjects(),
    t = f.events[0],
    a = problem(f);
  return (
    <button
      className="pc-line pc-problem"
      onClick={() => show({ kind: "problem", f })}
    >
      <CircleAlert
        data-tone={
          f.verified ? "done" : a.type === "执行异常" ? "review" : "blocked"
        }
      />
      <span>
        <strong>
          {c.info.b.priority?.[f.id] && (
            <b className="pc-rank">{c.info.b.priority[f.id]}</b>
          )}
          {a.title}
        </strong>
        <small>
          {nameOf(t)} · {tr(a.type)} · {when(t.time)}
        </small>
      </span>
      <small>× {f.events.length}</small>
      <Badge state={issueState(c, f)} />
      <ChevronRight />
    </button>
  );
}
function ProblemBody({ f }: { f: Finding }) {
  const c = useProjects(),
    t = f.events[0],
    v = t.run!.items[f.node],
    step = steps(t).find((n) => n.id === f.node),
    [note, say] = useState("");
  const expectation =
    step?.kind === "assertion"
      ? tr("问题数为零，至少验证交互次数") + " " + (step.minimum ?? 0)
      : tr("请核对原始计划与验收依据");
  return (
    <>
      <h2>{problem(f).title}</h2>
      <label className="pc-note">
        {tr("优先级")}
        <select
          value={c.info.b.priority?.[f.id] || ""}
          onChange={(e) => {
            const value = e.target.value;
            c.change((b) => {
              b.priority ??= {};
              b.priority[f.id] = value;
            });
          }}
        >
          <option value="">{tr("未定级")}</option>
          {["P0", "P1", "P2", "P3"].map((n) => (
            <option key={n}>{n}</option>
          ))}
        </select>
      </label>
      <section className="px-card">
        <h3>{tr("预期结果")}</h3>
        <p>{expectation}</p>
        <h3>{tr("实际结果")}</h3>
        <p>{v.note}</p>
        <div className="px-actions">
          <AgentButton />
          <button
            className={secondary}
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(
                  [
                    tr("请核对失败证据，保持验收标准不变，修复后发起复测。"),
                    "Run " + t.id,
                    "Node " + f.node,
                    "Outcome " + (v.verdict || v.business || v.state),
                  ].join("\n"),
                );
                say(tr("已复制脱敏交接信息"));
              } catch {
                say(tr("无法访问剪贴板"));
              }
            }}
          >
            <Copy />
            {tr("复制 Agent 修复请求")}
          </button>
        </div>
        {note && <small>{note}</small>}
      </section>
      {v.output && v.id && (
        <ProofImages key={v.id} ticket={v.id} images={v.output.images} />
      )}
      <IssueList only={f.id} />
    </>
  );
}
function External({
  e,
  show,
  page,
}: {
  e: SourceRecord;
  show: Show;
  page: string;
}) {
  const state = e.source === "ai" ? e.status : nativeStatus(e);
  return (
    <div className="pc-line pc-external">
      <button
        className="pc-ident"
        onClick={() =>
          page === "issues" ? show({ kind: "record", source: e }) : e.open()
        }
      >
        {e.source === "ai" ? (
          <Sparkles />
        ) : page === "execution" ? (
          <Activity />
        ) : (
          <FileText />
        )}
        <span>
          <strong>{e.name}</strong>
          <small>
            {when(e.time)} ·{" "}
            {e.environment || tr(e.source === "desktop" ? "本机" : "团队")}{" "}
            {e.validity} {e.decision}
          </small>
        </span>
      </button>
      <LinkRecord type={e.source} record={e.id} related={e.related} />
      <Badge state={state} />
      <IconButton title="查看详情" click={e.open}>
        <ChevronRight />
      </IconButton>
    </div>
  );
}
const unfinished = (s: string) => ["running", "unknown", "queued"].includes(s);

const includes = (query: string, ...values: unknown[]) =>
  values
    .join(" ")
    .toLocaleLowerCase()
    .includes(query.trim().toLocaleLowerCase());
function initialBranch(c: Scope, ids: string[]) {
  return (
    c.projects.find(
      (p) =>
        c.port.root &&
        p.targets.some((t) => t.kind === "folder" && t.value === c.port.root),
    )?.id || ids[0]
  );
}
function snapshotIndex(rows: Trace[]){
  const snapshots=new Map<string,{key:string;title:string;kind:string;label:string;value:string;version:number;rows:Trace[]}>();
  for(const row of rows){
    for(const node of steps(row))for(const input of node.inputs||[]){
      const value=valueOfInput(node,input)||"";
      const key=JSON.stringify([row.scope,input.id,input.version,input.kind,value]);
      let item=snapshots.get(key);
      if(!item){
        const label=tr(inputLabels[input.kind]);
        item={key,title:input.kind==="requirement"?input.code||label:label+" · "+slug(input.id),kind:input.kind,label,value,version:input.version,rows:[]};
        snapshots.set(key,item);
      }
      if(item.rows.at(-1)!==row)item.rows.push(row);
    }
  }
  return [...snapshots.values()];
}

function LibraryRows({p,rows,category,query,show}:{
  p:Profile;rows:Trace[];category:string;query:string;show:Show;
}){
  const ctx=useAssetSelection()!;
  const c=useProjects();
  const [mode,filter]=useState("");
  const refs=(list:Trace[])=>new Set(list.map(row=>JSON.stringify([row.scope,row.task]))).size;
  type Item={id:string;name:string;caption:string;info:string;usage:Trace[];content:ReactNode;icon:typeof Box;action?:ReactNode;mini?:Step[]};
  let data:Item[];
  const manage=<button className={secondary} onClick={()=>show({kind:"manage",id:p.id})}><Settings2/>{tr("管理测试对象")}</button>;
  if(category==="targets"){
    data=p.targets.map(t=>{
      const type=tr(({web:"网站",folder:"工程目录",device:"设备",api:"API"})[t.kind]);
      return {id:t.id,name:t.name,caption:t.value,info:t.environment,icon:t.kind==="folder"?FolderOpen:Globe,
        usage:rows.filter(row=>(row.version?.owner||row.run?.owner)?.targets.some(v=>v.id===t.id&&v.kind===t.kind&&v.value===t.value)),
        content:<><small>{type} · {t.environment}</small><code>{t.value}</code></>,action:manage};
    });
  }else if(category==="templates"){
    data=rows.filter(row=>row.version).map(row=>({
      id:JSON.stringify([row.scope,row.id]),name:nameOf(row),caption:when(row.time)+" · "+slug(row.id),info:tr("已保存"),icon:Workflow,mini:steps(row),
      usage:rows.filter(v=>v.run?.versionId===row.id&&sameTask(row,v)),
      content:<><small>{when(row.time)}</small><code>{row.id}</code><Mini nodes={steps(row)}/>
        <ol>{steps(row).map(n=><li key={n.id}>{n.alias||tr(capabilities[n.kind].title)}</li>)}</ol></>,
      action:<button className={primary} onClick={()=>c.open(row,"ai")}>{tr("查看版本")}<ArrowUpRight/></button>
    }));
  }else{
    data=snapshotIndex(rows).map(item=>{
      const samples=item.kind==="samples"?readSamples(item.value):[];
      const pages=item.kind==="dataset"?item.value.split(", "):[];
      return {id:item.key,name:item.title,info:"v"+item.version,icon:Layers,
        caption:item.kind==="samples"?tr("边界样本")+" · "+samples.length:item.value,usage:item.rows,
        content:<><small>{item.label} · v{item.version}</small>
          {samples.length||pages.length?<table className="lib-table"><thead><tr>
            {samples.length?<><th>input</th><th>expected</th></>:<th>{tr("页面路径")}</th>}
          </tr></thead><tbody>
            {samples.map(r=><tr key={r.input}><td>{r.input}</td><td>{String(r.expected)}</td></tr>)}
            {pages.map(path=><tr key={path}><td>{path}</td></tr>)}
          </tbody></table>:<p>{item.value}</p>}</>};
    });
  }
  const list=data.filter(r=>includes(query,r.name,r.caption,r.info)&&(!mode||(mode==="linked")===(r.usage.length>0)));
  const selected=list.find(item=>item.id===ctx.id);
  const versions=category==="templates";
  return <>
    <div className="lib-actions">
      <div className="pc-seg">{[["","全部"],["linked",versions?"有运行记录":"有引用"],["none",versions?"无运行记录":"未找到引用"]].map(([key,label])=>
        <button key={key} aria-pressed={mode===key} onClick={()=>{filter(key);ctx.pick("")}}>{tr(label)}</button>)}</div>
      {category==="targets"&&manage}
    </div>
    <div className="lib-items">
      {list.map(item=><div key={item.id} className="lib-entry" data-selected={ctx.id===item.id}>
        <button className="pc-note" aria-pressed={ctx.id===item.id} onClick={()=>ctx.pick(item.id)}>
          <span className="lib-icon"><item.icon/></span>
          <span><strong>{item.name}</strong><small>{item.caption}</small></span>
          <small>{item.info}</small>
          <small className="lib-count">{tr(versions?"执行":"关联任务")} · {versions?item.usage.length:refs(item.usage)}</small>
          <ChevronRight/>
        </button>
        {item.mini&&<Mini nodes={item.mini}/>}
      </div>)}
      {!list.length&&<div className="lib-empty"><Layers/><p>{tr(query||mode?"没有匹配的记录":category==="targets"?"尚未登记对象":versions?"暂无工作流记录":"保存含输入的工作流后，可在这里查看输入快照")}</p></div>}
    </div>
    {selected&&<AssetDetail title={selected.name}>
      {selected.content}
      {selected.action}
      <h3>{tr(versions?"执行记录":"引用记录")} · {selected.usage.length}</h3>
      {!selected.usage.length?<small>{tr("当前项目中没有匹配记录")}</small>:<TaskList rows={selected.usage}/>}
    </AssetDetail>}
  </>
}
function Library({
  children,
  query,
  show,
}: {
  children: ReactNode;
  query: string;
  show: Show;
}) {
  const c = useProjects(),
    key = c.key + ".tree." + c.id;
  const ids = c.id ? [c.id] : c.projects.map((p) => p.id);
  const [picked, pick] = usePref(key, c.id || initialBranch(c, ids)),
    [type, choose] = usePref(key + ".type", "targets");
  const selected = ids.includes(picked) ? picked : ids[0],
    p = c.projects.find((x) => x.id === selected);

  const root=c.port.root;
  const folder=root?.split(/[\\/]/).filter(Boolean).pop();
  const unmatched=!!root&&!c.web&&!c.id&&!c.projects.some(a=>a.targets.some(t=>t.kind==="folder"&&t.value===root));
  const linkFolder=unmatched&&folder&&<button className={secondary} onClick={()=>{
    const id=crypto.randomUUID();
    if(c.save({id,name:folder,workspace:"local",targets:[{id:crypto.randomUUID(),kind:"folder",name:folder,value:root,environment:"local"}]})){
      pick(id);choose("rules");
    }
  }}><Plus/>{tr("从当前目录创建项目")} · {folder}</button>;
  if(!p)return <div className="pc-empty">
    <h3>{tr("请选择所属项目")}</h3>
    {linkFolder}
    <button className={secondary} onClick={()=>c.go({page:"spaces"})}>{tr("管理项目")}</button>
  </div>;
  const category = type,
    rows = c.rows.filter((t) => t.project === selected);
  const sources: Record<string, string> = c.web
    ? {
        requirements: "测试需求",
        "test-cases": "测试用例",
        datasets: "测试数据",
      }
    : { rules: "候选需求", tests: "测试文件" };
  const options: Record<string, string> = {
    targets: "测试对象",
    ...sources,
    templates: "工作流版本",
    inputs: "输入快照",
    goals: "需求与任务",
    notes: "项目笔记",
  };
  const active =
    c.web ||
    !!p?.targets.some((t) => t.kind === "folder" && t.value === c.port.root) ||
    (!selected &&
      !c.projects.some((x) =>
        x.targets.some((t) => t.kind === "folder" && t.value === c.port.root),
      ));
  const localType =
    selected && Object.hasOwn(options, category)
      ? category
      : Object.hasOwn(sources, type)
        ? type
        : "templates";
  const counts=(entry:Profile)=>{
    const items=c.rows.filter(r=>r.project===entry.id);
    return {targets:entry.targets.length,templates:items.filter(t=>t.version).length,
      goals:new Set(items.map(t=>t.goal).filter(Boolean)).size,notes:entry.notes?.trim()?1:0,
      inputs:snapshotIndex(items).length};
  };
  return <LibraryFrame storage={key} projects={c.projects.filter(item=>ids.includes(item.id))}
    project={p} options={options} type={localType} choose={choose} open={pick} counts={counts} extra={linkFolder} query={query}>
    <Scoped id={selected} category={localType} query={query} key={JSON.stringify([selected,localType])}>
      {["targets","templates","inputs"].includes(localType)&&
        <LibraryRows p={p} rows={rows} category={localType} query={query} show={show}/>}
      {(localType==="goals"||localType==="notes")&&<Assets/>}
      {localType in sources && (active && !p.archived?children:
        <div className="lib-empty"><FolderOpen/><p>{tr(p.archived?"已归档":"请先打开与项目关联的工程目录。")}</p>
          {!p.archived&&c.port.openFolder&&<button className={secondary} onClick={c.port.openFolder}>{tr("打开项目")}</button>}</div>)}
    </Scoped>
  </LibraryFrame>;
}
function menu(
  value: string,
  set: (s: string) => void,
  options: Record<string, string>,
) {
  return (
    <select
      value={value}
      aria-label={tr(Object.values(options)[0])}
      onChange={(e) => set(e.target.value)}
    >
      {Object.entries(options).map(([k, title]) => (
        <option key={k} value={k}>
          {tr(title)}
        </option>
      ))}
    </select>
  );
}
function Empty({
  page,
  filtered,
  clear,
}: {
  page: string;
  filtered: boolean;
  clear: () => void;
}) {
  const c = useProjects();
  return (
    <div className="pc-empty">
      <Layers />
      <h3>
        {tr(
          filtered
            ? "没有匹配的记录"
            : page === "issues"
              ? "暂无失败或阻塞记录"
              : page === "spaces"
                ? "新建项目"
                : "暂无工作流记录",
        )}
      </h3>
      <p>
        {tr(
          filtered
            ? "试试其他名称或清除筛选条件。"
            : page === "evidence"
              ? "测试结束后，可在这里核对结果与原始证据。"
              : page === "issues"
                ? "未发现问题不代表测试已覆盖全部需求。"
                : page === "spaces"
                  ? "创建项目以管理多个测试目标，或在画布中开始设计测试。"
                  : "从新建测试开始，保存工作流或确认执行。",
        )}
      </p>
      {!filtered &&
        !c.current?.archived &&
        page !== "spaces" &&
        page !== "ai" && (
          <button
            className={secondary}
            onClick={() =>
              c.go({ page: page === "issues" ? "execution" : "new" })
            }
          >
            {tr(page === "issues" ? "执行中心" : "新建测试")}
          </button>
        )}
      {filtered && (
        <button className={secondary} onClick={clear}>
          {tr("清除筛选")}
        </button>
      )}
    </div>
  );
}
export function Portfolio({
  children,
  page,
}: {
  children: ReactNode;
  page: string;
}) {
  const c = useProjects(),
    jump = c.jump,
    index = c.info.b,
    p = c.current,
    prefs = c.key + "." + page + "." + c.id;
  useLocale();
  const [priority, rank] = useState("");
  const [query, search] = useState(""),
    [state, filter] = useState(""),
    [kind, choose] = useState(""),
    [sort, order] = useState(""),
    [view, display] = usePref(c.key + ".catalog", "cards");
  const [sheet, set] = useState<Sheet | null>(() =>
    page === "spaces" && !c.id && c.port.inspectPanel ? { kind: "tool" } : null,
  );
  const row = c.rows.find((x) => x.id === jump?.id && (!jump.row || x.project === jump.row.project && x.scope === jump.row.scope && x.task === jump.row.task)),
    detail =
      row && (page === "execution" || page === "evidence" || page === "ai");
  const opt: Sheet | null =
    sheet ||
    (jump?.tab === "targets" && p ? { kind: "manage", id: p.id } : null);
  const show = (s: Sheet) => set(s);
  function close() {
    set(null);
    if (jump?.tab) c.go({ page });
  }
  const scroller = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (jump?.id) set(null);
    const scroll = scroller.current?.closest(".os-main");
    if (!scroll) return;
    const key = prefs + ".scroll" + (jump?.id || "");
    const frame = requestAnimationFrame(() => {
      scroll.scrollTop = Number(sessionStorage.getItem(key) || 0);
    });
    const save = () => sessionStorage.setItem(key, String(scroll.scrollTop));
    scroll.addEventListener("scroll", save);
    return () => {
      cancelAnimationFrame(frame);
      scroll.removeEventListener("scroll", save);
    };
  }, [jump?.id]);
  const legacySources=!c.id && (page==="spaces"||page==="evidence")
    ? directRows(c.info.rows,c.port.records||[]).filter(e=>!c.ownerOf(e.source,e.id) &&
        (page==="spaces"||e.source!=="ai"&&!unfinished(nativeStatus(e)))) : [];
  const external = sourceRows(c);
  const native = external.filter((e) => e.source !== "ai");
  const projects = c.projects.filter(
    (a) =>
      (!p || p.id === a.id) &&
      includes(query, a.name, a.description, ...a.targets.map((t) => t.name)) &&
      (!state || !!a.archived === (state === "archived")),
  );
  const latest = (id: string) =>
    [...c.rows, ...external]
      .filter((r) => r.project === id)
      .reduce((n, r) => Math.max(n, Date.parse(r.time) || 0), 0);
  projects.sort((a, b) =>
    sort === "name"
      ? a.name.localeCompare(b.name)
      : latest(b.id) - latest(a.id),
  );
  const ids = c.id ? [c.id] : c.projects.map((q) => q.id);
  const project = (id: string) => c.projects.find((a) => a.id === id);
  const taskMeta = (r: Trace) => index.tasks?.[idFor(r)] || {};
  const match = (t: Trace) =>
    includes(
      query,
      nameOf(t),
      t.goal,
      project(t.project)?.name,
      t.id,
      t.run?.build,
    );
  const taskRows = (
    jump?.task
      ? c.rows.filter(
          (t) =>
            t.task === jump.task &&
            (!jump.row || jump.row.project === t.project),
        )
      : c.tasks
  ).filter((t) => {
    const props = taskMeta(t);
    return (
      match(t) &&
      (!kind || steps(t).some((n) => n.kind === kind)) &&
      (jump?.task ||
        (state === "archived"
          ? props.archived
          : !props.archived && (state !== "favorite" || props.favorite)))
    );
  });
  const runRows = c.runs.filter(
    (t) =>
      match(t) &&
      (!state || phase(t) === state) &&
      (page !== "evidence" || !unfinished(phase(t))),
  );
  const findings = c.issues.filter(
    (f) =>
      (!priority || index.priority?.[f.id] === priority) &&
      (!row || f.events.some((t) => t.id === row.id)) &&
      (!state || issueState(c, f) === state) &&
      (!kind || problem(f).type === kind) &&
      (match(f.events[0]) || includes(query, problem(f).title)),
  );
  function group(id: string) {
    const independent = external.filter(
      (e) =>
        !jump?.task &&
        e.project === id &&
        includes(query, e.name, project(id)?.name, e.id, e.environment) &&
        (page === "ai"
          ? e.source === "ai" && !kind && !state
          : e.source !== "ai" &&
            (page === "issues"
              ? !priority &&
                (!state || state === "review") &&
                !kind &&
                ["fail", "blocked", "review"].includes(nativeStatus(e))
              : (!state || state === nativeStatus(e)) &&
                (page !== "evidence" || !unfinished(nativeStatus(e))))),
    );
    const entries = (page === "ai" ? taskRows : runRows).filter(
      (t) => t.project === id,
    );
    const bugs = findings.filter((f) => f.events[0].project === id);
    const count =
      (page === "issues" ? bugs.length : entries.length) + independent.length;
    if (!count) return null;
    const merged = [
      ...entries.map((t) => ({ time: t.time, t, e: undefined })),
      ...independent.map((e) => ({ time: e.time, e, t: undefined })),
    ];
    merged.sort((a, b) => {
      const score = (x: typeof a) =>
        page === "execution"
          ? Number(unfinished(x.t ? phase(x.t) : nativeStatus(x.e!)))
          : 0;
      return (
        score(b) - score(a) ||
        (sort === "name"
          ? (a.t ? nameOf(a.t) : a.e!.name).localeCompare(
              b.t ? nameOf(b.t) : b.e!.name,
            )
          : (+new Date(b.time) || 0) - (+new Date(a.time) || 0))
      );
    });
    const feature = merged.find((a) => a.t && !unfinished(phase(a.t)))?.t;
    return (
      <Groups key={id} page={page} id={id} count={count}>
        {page === "issues" ? (
          <>
            {bugs.map((f) => (
              <ProblemCard key={f.id} f={f} show={show} />
            ))}
            {independent.map((e, i) => (
              <External e={e} key={e.id || i} show={show} page={page} />
            ))}
          </>
        ) : (
          <>
            {page === "ai" && !jump?.task && entries.length > 0 && (
              <div className="pc-task pc-line pc-label">
                {["任务名称", "工作流", "版本", "最近结果", "操作"].map((k) => (
                  <span key={k}>{tr(k)}</span>
                ))}
              </div>
            )}
            {merged.map(({ t, e }, i) =>
              e ? (
                <External
                  e={e}
                  key={"direct" + (e.id || i)}
                  show={show}
                  page={page}
                />
              ) : !t ? null : page === "ai" ? (
                jump?.task ? (
                  <TaskList key={t.id} rows={[t]} />
                ) : (
                  <TaskRow key={t.id} t={t} show={show} />
                )
              ) : t !== feature && !unfinished(phase(t)) ? (
                <SummaryRow
                  key={t.id}
                  t={t}
                  execution={page === "execution"}
                  compare={() => show({ kind: "compare", t })}
                />
              ) : page === "execution" ? (
                <RunCard key={t.id} t={t} />
              ) : (
                <ReportCard
                  t={t}
                  key={t.id}
                  compare={() => show({ kind: "compare", t })}
                />
              ),
            )}
          </>
        )}
      </Groups>
    );
  }
  const groups =
    ["issues", "execution", "evidence", "ai"].includes(page) && !detail
      ? ids.map(group).filter(Boolean)
      : [];
  const counters =
    page === "execution"
      ? [
          ...c.runs.map((t) => ({ state: phase(t), end: t.run?.finished })),
          ...native.map((e) => ({ state: nativeStatus(e), end: e.end })),
        ]
      : [];
  const extra = c.port.recordsError || c.port.error;
  const sheetProject = project(opt?.id || "");
  const tool =
    page === "spaces"
      ? c.web
        ? "工作空间管理"
        : "本机工程"
      : c.web
        ? "浏览器业务计划"
        : "项目补测";
  const selectedIssue = opt?.f && c.issues.find((x) => x.id === opt.f?.id);
  const archive = p?.archived;
  return (
    <div className="px-board pc" ref={scroller} data-center={page}>
      <Facts row={selectedIssue?.events[0] || row} />
      <header className="pc-head">
        <div>
          <small>
            {
              (
                {
                  spaces: "PROJECTS",
                  ai: "TEST STUDIO",
                  execution: "MISSION CONTROL",
                  assets: "TEST LIBRARY",
                  issues: "ISSUES",
                  evidence: "QUALITY INSIGHTS",
                } as Record<string, string>
              )[page]
            }
          </small>
          <h1>{tr(names[page])}</h1>
        </div>
        <div className="pc-flex">
          {(detail || jump?.task || row) && (
            <button className={secondary} onClick={() => c.go({ page })}>
              {tr("返回列表")}
            </button>
          )}
          {page === "spaces" && (
            <>
              {!c.id && c.port.openFolder && (
                <button className={secondary} onClick={c.port.openFolder}>
                  <FolderOpen />
                  {tr("打开项目")}
                </button>
              )}
              {!c.id && (
                <button
                  className={secondary}
                  onClick={() => show({ kind: "tool" })}
                >
                  {tr(tool)}
                </button>
              )}
              {c.port.manage && (
                <button className={primary} onClick={() => c.show(true)}>
                  <Plus />
                  {tr("新建项目")}
                </button>
              )}
            </>
          )}
          {page === "ai" && !archive && !detail && (
            <>
              {(c.web ||
                !p ||
                p.targets.some(
                  (t) => t.kind === "folder" && t.value === c.port.root,
                )) && (
                <button
                  className={secondary}
                  onClick={() => show({ kind: "tool" })}
                >
                  {tr(tool)}
                </button>
              )}
              <button className={primary} onClick={() => c.go({ page: "new" })}>
                <Plus />
                {tr("新建测试")}
              </button>
            </>
          )}
          {page === "execution" &&
            counters.some((x) => x.state === "running") && (
              <span className="pc-live">
                <Radio />
                {tr("执行中")}
              </span>
            )}
          {page === "evidence" && !detail && runRows.length > 0 && (
            <button
              className={secondary}
              onClick={() =>
                show({
                  kind: "compare",
                  t:
                    runRows.find((t) =>
                      c.runs.some(
                        (a) =>
                          a.id !== t.id &&
                          sameTask(t, a) &&
                          !unfinished(phase(a)),
                      ),
                    ) || runRows[0],
                })
              }
            >
              <GitBranch />
              {tr("对比报告")}
            </button>
          )}
        </div>
      </header>
      {(c.message || extra || c.info.broken > 0) && (
        <p role="status">
          {c.message || extra || tr("部分本地记录无法读取，已保留原数据。")}
        </p>
      )}
      {!c.id && !detail && (page==="spaces" && c.legacy.length>0 || legacySources.length>0) && (
        <details className="pc-unowned">
          <summary>{tr(page==="spaces"?"关联历史记录":"查看独立报告")} · {legacySources.length+(page==="spaces"?c.legacy.length:0)}</summary>
          {page==="spaces"&&<>
            <p>{tr("选择所属项目后，历史记录会显示在对应列表中。原始证据保持不变。")}</p>
            {c.legacy.length>0&&<TaskList rows={c.legacy}/>}
            {c.legacy.filter(t=>t.run).map(t=><details key={t.id}>
              <summary>{tr("查看原始记录")} · {nameOf(t)} · {when(t.time)}</summary>
              <TracePanel row={t}/>
            </details>)}
          </>}
          {legacySources.map((e,i)=><External key={e.id||i} e={e} show={show} page={page}/>)}
        </details>
      )}
      {detail && row ? (
        row.run ? (
          <Details
            key={row.id}
            execution={page === "execution"}
            t={row}
            show={show}
          />
        ) : (
          <TracePanel row={row} />
        )
      ) : (
        <>
          {page === "execution" && (
            <div className="pc-counters">
              {[
                [
                  "执行中",
                  counters.filter((x) => x.state === "running").length,
                ],
                [
                  "等待执行",
                  counters.filter((x) => x.state === "queued").length,
                ],
                [
                  "今日结束",
                  counters.filter(
                    (x) =>
                      x.end &&
                      new Date(x.end).toDateString() ===
                        new Date().toDateString(),
                  ).length,
                ],
                [
                  "状态待核实",
                  counters.filter((x) => x.state === "unknown").length,
                ],
              ].map(([label, count], i) => (
                <span key={label}>
                  <small>{tr(String(label))}</small>
                  <b>{count}</b>
                  {i === 0 ? (
                    <Activity />
                  ) : i === 1 ? (
                    <Clock3 />
                  ) : i === 2 ? (
                    <Check />
                  ) : (
                    <CircleAlert />
                  )}
                </span>
              ))}
            </div>
          )}
          <div className="pc-tools">
            <label>
              <Search />
              <input
                placeholder={tr("搜索") + " " + tr(names[page])}
                value={query}
                onChange={(e) => search(e.target.value)}
              />
            </label>
            {page === "spaces" && (
              <>
                {menu(state, filter, {
                  "": "全部状态",
                  active: "使用中",
                  archived: "已归档",
                })}
                {menu(sort, order, { "": "最近活动", name: "名称" })}
                <div className="pc-seg">
                  <IconButton
                    title="卡片"
                    active={view === "cards"}
                    click={() => display("cards")}
                  >
                    <LayoutGrid />
                  </IconButton>
                  <IconButton
                    title="列表"
                    active={view === "list"}
                    click={() => display("list")}
                  >
                    <List />
                  </IconButton>
                </div>
              </>
            )}
            {page === "ai" && (
              <>
                {menu(kind, choose, {
                  "": "全部类型",
                  ui: "UI 测试",
                  suite: "代码测试",
                  performance: "性能测试",
                  regression: "业务回归",
                })}
                {menu(state, filter, {
                  "": "当前任务",
                  favorite: "收藏",
                  archived: "已归档",
                })}
                {menu(sort, order, { "": "最近更新", name: "名称" })}
              </>
            )}
            {page === "issues" && (
              <>
                {menu(priority, rank, {
                  "": "优先级",
                  P0: "P0",
                  P1: "P1",
                  P2: "P2",
                  P3: "P3",
                })}
                {menu(kind, choose, {
                  "": "全部类型",
                  验收检查: "验收检查",
                  测试受阻: "测试受阻",
                  执行异常: "执行异常",
                })}
                {menu(state, filter, {
                  "": "全部状态",
                  review: "待复核",
                  retry: "待复测",
                  verified: "已复核",
                  again: "再次出现",
                })}
              </>
            )}
            {(page === "execution" || page === "evidence") &&
              menu(state, filter, {
                "": "全部状态",
                ...(page === "execution"
                  ? {
                      running: "执行中",
                      queued: "等待执行",
                      unknown: "状态待核实",
                    }
                  : {}),
                blocked: "受阻",
                pass: "通过",
                fail: "失败",
                done: "已完成",
                review: "待复核",
              })}
          </div>
          {page === "assets" ? (
            <><ExtensionHistory/><Library show={show} query={query}>
              {children}
            </Library></>
          ) : page === "spaces" ? (
            <>
              <ProjectGrid
                list={projects}
                show={show}
                view={view}
                external={external}
              />
              {!projects.length && (
                <Empty
                  page={page}
                  filtered={!!query || !!state}
                  clear={() => {
                    search("");
                    filter("");
                  }}
                />
              )}

            </>
          ) : groups.length ? (
            groups
          ) : (
            <Empty
              page={page}
              filtered={!!query || !!state || !!kind || !!priority}
              clear={() => {
                search("");
                filter("");
                choose("");
                rank("");
              }}
            />
          )}
        </>
      )}
      {["evidence", "execution"].includes(page) && !detail && (
        <div className="pc-utilities">{children}</div>
      )}
      {opt && (
        <Drawer
          label={tr(
            (
              {
                manage: "项目设置",
                tool,
                problem: "问题详情",
                record: "原始记录",
                task: "版本与操作",
                compare: "对比报告",
              } as Record<string, string>
            )[opt.kind],
          )}
          close={close}
          wide={opt.kind === "tool"}
        >
          {c.message && <p role="status">{c.message}</p>}
          {opt.kind === "manage" && sheetProject && (
            <Scoped id={sheetProject.id}>
              <h2>{sheetProject.name}</h2>
              <Overview />
            </Scoped>
          )}
          {opt.kind === "tool" && children}
          {opt.kind === "task" && opt.t && (
            <TaskPanel t={opt.t} close={close} />
          )}
          {opt.kind === "problem" && selectedIssue && (
            <ProblemBody f={selectedIssue} />
          )}
          {opt.kind === "record" && opt.source && (
            <>
              <h2>{opt.source.name}</h2>
              <p>
                {opt.source.status} · {opt.source.result} {opt.source.validity}
              </p>
              <button className={secondary} onClick={opt.source.open}>
                {tr("查看原始报告")}
              </button>
            </>
          )}
          {opt.kind === "compare" && opt.t && <Compare t={opt.t} />}
        </Drawer>
      )}
    </div>
  );
}
