"use client";
import { askConfirm, askText } from "@testos/ui/decision";
import { VisualReview } from "./visual-review";
import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { translate as tr, useLocale } from "@testos/i18n";
import {
  book,
  blank,
  collect,
  eventName,
  findings,
  patch,
  ref,
  summaryOf,
  statusOf, liveJob,
  canVerify,
  localURL,
  targetValue, targetIdentity,
  type Profile,
  type ProjectBook,
  type Target,
  type Trace,
  type SharedRun,
} from "@testos/platform/projects";
import {Portfolio,ProjectHome} from "./portfolio";
import { capabilities } from "@testos/platform/workflow";

import {
  ArrowRight,
  ArrowUpRight,
  Box,
  ChevronDown,
  ChevronRight,
  FolderOpen,
  Plus,
  Layers,
  Activity,
  FileText,
  AlertTriangle,
  Search,
  Globe,
  Archive,
  X,
  RefreshCw,
} from "lucide-react";

type Team = { id: string; name: string; workspace_id: string; status?: string };
type Port = {
  localOnly?: boolean;
  records?:import("@testos/platform/projects").SourceRecord[];
  recordsError?:string;
  evidence?:import("@testos/platform/ui-tour").TourPort;
  openFolder?:()=>void;
  inspectPanel?:boolean;
  scope: string;
  page: string;
  visit: (page: string) => void;
  root?: string;
  pick?: () => Promise<string>;
  teams?: Team[];
  workspaces?: { id: string; name: string }[];
  refreshDirectory?: () => void;
  manage?: boolean;
  create?: (name: string, workspace: string) => Promise<Team>;
  edit?: (item: Team) => Promise<void>;
  share?: (row: SharedRun) => Promise<unknown>;
  pull?: (id: string) => Promise<SharedRun[]>;
  error?: string;
};
type Jump = {
  page: string;
  id?: string;
  task?: string;
  tab?: string;
  target?: Target;
  row?: Trace;
};
function useIndex(port: Port) {
  const web = !!port.teams;
  const key = "testos.project-index.1." + (web ? port.scope : "desktop");
  const [revision, reload] = useState(0);
  const [focus, setFocus] = useState<Jump>({ page: "" });
  const [id, select] = useState(
    () => sessionStorage.getItem(key + ".selected") || "",
  );
  const [message, say] = useState("");
  const [dialog, show] = useState(false);
  const [pending, setPending] = useState(false);
  useEffect(() => {
    const refresh = () => reload((i) => i + 1);
    window.addEventListener(eventName, refresh);
    window.addEventListener("storage", refresh);
    return () => {
      window.removeEventListener(eventName, refresh);
      window.removeEventListener("storage", refresh);
    };
  }, []);
  useEffect(() => {
    if (focus.page === port.page) setPending(false);
    else if (!pending) setFocus({ page: "" });
  }, [port.page, pending]);
  const data = useMemo(() => {
    try {
      const b = book(key);
      return { b, ...collect(port.scope, b), invalid: false };
    } catch {
      return { b: blank(), rows: [], broken: 1, invalid: true };
    }
  }, [revision, key, port.scope]);
  const projects =
    port.teams?.map((team) => ({
      ...data.b.projects.find((p) => p.id === team.id),
      id: team.id,
      workspace: team.workspace_id,
      name: team.name,
      archived: team.status === "SUSPENDED",
      targets: data.b.projects.find((p) => p.id === team.id)?.targets || [],
    })) ?? data.b.projects;
  const current = projects.find((p) => p.id === id);
  const allRows=data.rows.map(row=>{
    const title=data.b.tasks?.[JSON.stringify([row.project,row.task])]?.title;
    return title?{...row,name:title}:row
  });
  const legacy = allRows.filter(r=>!r.project);
  const rows = allRows.filter((row) =>
    id
      ? row.project === id && !!current
      : projects.some((p) => p.id === row.project),
  );
  const runs = rows.filter((r) => r.run);
  const issues = findings(rows, data.b);
  const tasks=Array.from(new Map([...rows].reverse().map(r=>[JSON.stringify([r.project,r.task]),r])).values()).reverse();
  function go(j: Jump) {
    say("");
    setFocus(j);
    setPending(port.page !== j.page);
    if (port.page !== j.page) port.visit(j.page);
  }
  function activate(value: string, j: Jump = { page: "home" }) {
    sessionStorage.setItem(key + ".selected", value);
    select(value);
    show(false);
    go(j);
  }
  function change(fn: (b: ProjectBook) => void) {
    try {
      patch(key, fn);
      say("");
      return true;
    } catch (e) {
      say(tr("无法保存项目索引，请检查存储空间。") + " " + String(e));
      return false;
    }
  }
  function save(p: Profile) {
    return change((b) => {
      b.projects = [p, ...b.projects.filter((a) => a.id !== p.id)];
    });
  }
  async function create(name: string, workspace: string) {
    if (!name.trim()) return;
    try {
      const t = await port.create?.(name.trim(), workspace);
      const item = {
        id: t?.id ?? crypto.randomUUID(),
        name: t?.name ?? name.trim(),
        workspace: t?.workspace_id ?? "local",
        targets: [],
      };
      if (save(item)) activate(item.id, { page: "spaces", tab: "targets" });
    } catch (e) {
      say(String(e));
    }
  }
  async function assign(row: Trace, value: string) {
    if (
      !value ||
      !projects.some((p) => p.id === value && !p.archived) ||
      row.project
    )
      return;
    if (
      !await askConfirm(
        tr("将此任务的历史记录关联到所选项目？原始证据保持不变。"),
        tr("确认关联"),
      )
    )
      return;
    change((b) => {
      const k = ref(row.scope, {taskId:row.task,id:row.id});
      if (b.assigned[k]) throw Error("Already assigned");
      b.assigned[k] = value;
    });
  }
  function open(row: Trace, page: string) {
    if(page==="evidence"&&row.run&&statusOf(row.run)==="running")page="execution";
    const j = { page, id: row.id, task: row.task, row };
    if (row.project !== id && (id||page==="new")) activate(row.project, j);
    else go(j);
  }
  const legacyKey=(type:string,id:string)=>JSON.stringify(["link",type,id]);
  function ownerOf(type:string,id:string){
    if(type==="run"||type==="desktop"){
      const owners=new Set(data.rows.filter(r=>r.run&&r.project&&Object.values(r.run.items).some(item=>item.id===id)).map(r=>r.project));
      if(owners.size===1)return [...owners][0];
    }
    return data.b.assigned[legacyKey(type,id)]||"";
  }
  function bind(type:string,record:string,project=id,related:string[]=[]){
    if(!project||!record)return;
    return change(b=>{
      const add=(kind:string,reference:string)=>{
        const k=legacyKey(kind,reference);
        if(b.assigned[k]&&b.assigned[k]!==project)throw Error(tr("记录已归属其他项目"));
        b.assigned[k]=project
      }
      add(type,record);related.forEach(run=>add("run",run))
    })
  }
  const jump = port.page === focus.page ? focus : undefined;
  return {
    port,
    web,
    key,
    projects,
    current,
    id,
    rows,
    runs,
    tasks,
    issues,
    legacy,
    info: data,
    activate,
    change,
    save,
    assign,
    open,ownerOf,bind,
    create,
    jump,
    go,
    message,
    say,
    dialog,
    show,
  };
}
type State = ReturnType<typeof useIndex> & {category?:string;query?:string};
const Context = createContext<State | null>(null);
export const useProjects = () => useContext(Context)!;
export function ProjectProvider({
  port,
  children,
}: {
  port: Port;
  children: ReactNode;
}) {
  const state = useIndex(port);
  return <Context.Provider value={state}>{children}</Context.Provider>;
}
const short = (id?: string) => id?.slice(0, 8) || "—";
const stamp = (s: string) => new Date(s).toLocaleString(document.documentElement.lang||"zh-CN",{dateStyle:"short",timeStyle:"short",hour12:false});
const btn = "button button-secondary",
  main = "button button-primary";
export function ProjectSelector({ disabled }: { disabled?: boolean }) {
  const ctx = useProjects();
  const [open, toggle] = useState(false),
    [search, filter] = useState("");
  useEffect(() => {
    function close(e: Event) {
      if (!(e.target as Element)?.closest(".px-select")) toggle(false);
    }
    function key(e: KeyboardEvent) {
      if (e.key === "Escape") toggle(false);
    }
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("pointerdown", close);
      document.removeEventListener("keydown", key);
    };
  }, []);
  if (!ctx) return null;
  const { projects, current, activate, show, go, id, port } = ctx;
  async function pick(value: string) {
    if (port.page==="new" && value!==id && document.querySelector(".flow-space") && !await askConfirm(tr("切换项目前请先保存工作流。离开当前画布？"), tr("切换项目"))) return;
    toggle(false);
    filter("");
    if (value !== id) activate(value,{page:pages[port.page]?port.page:"home"});
  }
  return (
    <div className="px-select">
      <button
        type="button"
        className="px-switch"
        disabled={disabled}
        title={tr("切换项目")}
        aria-expanded={open}
        onClick={() => toggle(!open)}
      >
        <Box size={15} />
        <span>{current?.name || (id ? tr("项目不可用") : tr("全部项目"))}</span>
        <ChevronDown size={13} />
      </button>
      {open && (
        <div className="px-menu">
          <label>
            <Search size={15} />
            <input
              autoFocus
              value={search}
              onChange={(e) => filter(e.target.value)}
              placeholder={tr("搜索项目")}
            />
          </label>
          <button onClick={() => pick("")} aria-pressed={!id}>
            <Layers size={15} />
            {tr("全部项目")}
          </button>
          <div>
            {projects
              .filter(
                (p) =>
                  !p.archived &&
                  (p.name + " " + p.id)
                    .toLowerCase()
                    .includes(search.toLowerCase()),
              )
              .map((p) => (
                <button
                  key={p.id}
                  aria-pressed={p.id === id}
                  onClick={() => pick(p.id)}
                >
                  <Box size={15} />
                  <span>{p.name}</span>
                  <small>{short(p.id)}</small>
                </button>
              ))}
          </div>
          {port.manage && (
            <button
              onClick={() => {
                toggle(false);
                show(true);
              }}
            >
              <Plus size={15} />
              {tr("新建项目")}
            </button>
          )}
          <button
            onClick={() => {
              toggle(false);
              activate("", { page: "spaces" });
            }}
          >
            <FolderOpen size={15} />
            {tr("管理项目")}
          </button>
        </div>
      )}
    </div>
  );
}
export function ProjectDialog() {
  const ctx = useProjects();
  const [busy, setBusy] = useState(false);
  if (!ctx?.dialog) return null;
  const { show, port, web, create, message, activate } = ctx;
  const noSpace = web && !port.workspaces?.length;
  return (
    <div
      className="px-shade"
      onKeyDown={(e) => {
        if (!busy && e.key === "Escape") show(false);
      }}
    >
      <form
        role="dialog"
        aria-modal="true"
        aria-label={tr("新建项目")}
        className="px-dialog"
        onSubmit={async (e) => {
          e.preventDefault();
          const data = new FormData(e.currentTarget);
          setBusy(true);
          try {
            await create(
              String(data.get("name")),
              String(data.get("workspace") || "local"),
            );
          } finally {
            setBusy(false);
          }
        }}
      >
        <header>
          <strong>{tr("新建项目")}</strong>
          <button
            className={btn}
            type="button"
            disabled={busy}
            onClick={() => show(false)}
            aria-label={tr("关闭")}
          >
            <X size={16} />
          </button>
        </header>
        {noSpace ? (
          <button
            type="button"
            className={btn}
            onClick={() => activate("", { page: "spaces" })}
          >
            {tr("请先创建工作空间")}
          </button>
        ) : (
          <>
            <label>
              {tr("项目名称")}
              <input
                name="name"
                autoFocus
                maxLength={128}
                required
                pattern=".*\S.*"
              />
            </label>
            {web && (
              <label>
                {tr("工作空间")}
                <select required name="workspace">
                  {port.workspaces?.map((w) => (
                    <option key={w.id} value={w.id}>
                      {w.name}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <button className={main} disabled={busy}>
              {tr("创建项目")}
            </button>
          </>
        )}
        {message && <div role="alert">{message}</div>}
      </form>
    </div>
  );
}

const pages: Record<string, string> = {
  home: "项目概览",
  spaces: "项目",
  ai: "测试任务",
  execution: "执行中心",
  assets: "测试资产",
  issues: "问题中心",
  evidence: "测试报告",
};
const shownState=(r:NonNullable<Trace["run"]>)=>statusOf(r)==="running"&&!liveJob(r.id)?"unknown":statusOf(r);
const states = {
  unknown:"状态待核实",
  skipped: "未执行",
  blocked: "受阻",
  running: "执行中",
  review: "待复核",
  done: "已完成",
};
const titleOf = (row: Trace) =>
  row.name || tr("未命名工作流") + " · " + short(row.task);
const nodeName = (row: Trace, id: string) =>
  tr(
    capabilities[row.run!.labels[id] as keyof typeof capabilities]?.title ||
      "节点",
  );
export function TaskList({ rows }: { rows: Trace[] }) {
  const c = useProjects();
  return (
    <div className="px-list">
      {!rows.length && <p>{tr("暂无工作流记录")}</p>}
      {rows.map((row) => (
        <div key={row.id} className="px-row">
          <button
            className="px-ref"
            disabled={!row.project}
            onClick={() => c.open(row, row.run ? "evidence" : "ai")}
          >
            {row.run ? <Activity size={16} /> : <Layers size={16} />}
            <span>
              <strong>{titleOf(row)}</strong>
              <small>
                {c.projects.find((p) => p.id === row.project)?.name ||
                  tr("历史记录")}{" "}
                · {row.run?tr("执行"):tr("版本")} · {stamp(row.time)}
              </small>
            </span>
            {row.run ? (
              <b data-state={shownState(row.run)}>
                {tr(states[shownState(row.run)])}
              </b>
            ) : (
              <b>{tr("已保存")}</b>
            )}
            <ChevronRight size={15} />
          </button>
          {!row.project && (
            <select
              aria-label={tr("关联项目")}
              value=""
              onChange={(e) => c.assign(row, e.target.value)}
            >
              <option value="">{tr("关联项目")}</option>
              {c.projects
                .filter((p) => !p.archived)
                .map((p) => (
                  <option value={p.id} key={p.id}>
                    {p.name} · {short(p.id)}
                  </option>
                ))}
            </select>
          )}
        </div>
      ))}
    </div>
  );
}
function detailText(text?:string){
  if(!text || text[0]!=="{")return text;
  try {
    const entries=Object.entries(JSON.parse(text));
    if(entries.length && entries.every(([,count])=>typeof count==="number"))
      return entries.map(([key,count])=>key+" × "+count).join("  ·  ");
  } catch { /* Preserve non-JSON details verbatim. */ }
  return text;
}
export function IssueList({ run,only }: { run?: Trace;only?:string }) {
  const c = useProjects();
  const issues = c.issues.filter(
    (i) => (!only||only===i.id) && (!run || i.events.some((v) => v.id === run.id)),
  );
  return (
    <div>
      {!issues.length && <p>{tr("暂无失败或阻塞记录")}</p>}
      {issues.map((f) => {
        const last = f.events[0],
          first = f.events[f.events.length - 1];
        const match = c.runs.find((v) => canVerify(last, v, f.node));
        return (
          <article className="px-issue" key={f.id}>
            <header>
              <strong>
                {titleOf(last)} / {nodeName(last, f.node)}
              </strong>
              <b data-state={f.verified ? "done" : "blocked"}>
                {tr(f.verified ? "已复核" : f.note ? "再次出现" : "待复核")} ·{" "}
                {f.events.length}
              </b>
            </header>
            {!only&&<p>{last.run!.items[f.node].note}</p>}
            {last.run!.items[f.node].detail&&<pre>{detailText(last.run!.items[f.node].detail)}</pre>}
            <div className="px-actions">
              <button className={btn} onClick={() => c.open(first, "evidence")}>
                {tr("首次发现")} {short(first.id)}
              </button>
              {last!==first&&<button className={btn} onClick={() => c.open(last, "evidence")}>
                {tr("最近一次")} {short(last.id)}
              </button>}
              {last.run?.plan && !last.run.debug && !c.projects.find(p=>p.id===last.project)?.archived && (
                <button className={btn} onClick={() => c.open(last, "new")}>
                  {tr("复测此问题")}
                </button>
              )}
              {f.verified ? (
                <button
                  className={btn}
                  onClick={() => c.open(f.verified!, "evidence")}
                >
                  {tr("复测记录")} {short(f.verified.id)}
                </button>
              ) : (
                match && !c.current?.archived && (
                  <button
                    className={btn}
                    onClick={async () => {
                      const note = await askText(
                        tr("核对原失败与复测证据后，填写复核说明"),
                        tr("复核说明"), {limit: 500, multiline: true},
                      );
                      if (note)
                        c.change((b) => {
                          b.reviewed[f.id] = {
                            note: note.slice(0, 500),
                            run: match.id,
                            date: new Date().toISOString(),
                          };
                        });
                    }}
                  >
                    {tr("确认复核")} {short(match.id)}
                  </button>
                )
              )}
            </div>
            {f.note && <p>{f.note}</p>}
            <details>
              <summary>
                {tr("出现记录")} · {f.events.length}
              </summary>
              <TaskList rows={f.events} />
            </details>
          </article>
        );
      })}
    </div>
  );
}
export function ProofImages({ticket,images}:{ticket:string;images:{key:string;sha256:string}[]}){
  if(!images?.length)return null;
  return <ImagePicker key={JSON.stringify([ticket,images])} ticket={ticket} images={images}/>;
}
function ImagePicker({ticket,images}:{ticket:string;images:{key:string;sha256:string}[]}){
  const c=useProjects();
  const [preview,show]=useState<{src:string;hints:unknown;send:(r:Record<string,unknown>)=>Promise<Record<string,any>>}>();
  const [notice,warn]=useState(""),[busy,setBusy]=useState(false);
  const [chosen,pick]=useState(0);
  if(!c.port.evidence||!images?.length)return null;
  async function load(){
    const img=images[chosen];
    const code=c.web?await askText(tr("本机配对码"), tr("查看证据"), {secret:true}):"";
    if(c.web&&!code)return;
    warn("");setBusy(true);
    try{
      const send=(r:Record<string,unknown>)=>c.port.evidence!(r,code||"");
      const value=await send({action:"image",ticket,key:img.key,sha:img.sha256,hints:true})
      if(typeof value.image!=="string"||!value.image.startsWith("data:image/png;base64,"))throw Error()
      show({src:value.image,hints:value.hints,send})
    }catch{warn(tr("无法核对原始记录"))}finally{setBusy(false)}
  }
  return <div className="pc-images"><div className="px-actions">
    {images.length>1&&<select disabled={busy} aria-label={tr("证据截图")} value={chosen} onChange={e=>{show(undefined);warn("");pick(Number(e.target.value))}}>
      {images.map((item,i)=><option key={i} value={i}>{item.key}</option>)}</select>}
    <button disabled={busy} className={btn} onClick={()=>preview?show(undefined):void load()}>{tr(preview?"关闭":"查看截图")}</button>
  </div>{notice&&<p role="status">{notice}</p>}{preview&&<>
    <img src={preview.src} alt={images[chosen].key}/>
    <VisualReview send={preview.send} image={{ticket,key:images[chosen].key,sha:images[chosen].sha256,hints:preview.hints}}/>
  </>}</div>
}
export function TracePanel({ row }: { row: Trace }) {
  const c = useProjects(),
    r = row.run,
    owner = (r || row.version)?.owner;
  const related = c.rows.filter(
    (v) => v.task === row.task && v.project === row.project,
  );
  const archived = c.projects.find(p=>p.id===row.project)?.archived;
  const version = related.find((v) => v.version && v.id === r?.versionId);
  const parent = related.find((v) => v.id === (r?.retestOf || r?.parent));
  const [notice, info] = useState("");
  const replay = !archived && (!r || (r.plan && !r.debug && statusOf(r) !== "running")) && (
    <button className={main} onClick={() => c.open(row, "new")}>
      {tr(r ? "载入原计划复测" : "打开工作流")} <ArrowRight size={14} />
    </button>
  );
  return (
    <section className="px-card px-trace">
      <header>
        <h2>{titleOf(row)}</h2>
      </header>
      <div className="px-links">
        <button disabled={!row.project} onClick={() => c.activate(row.project,{page:"spaces"})}>
          {owner?.name || c.projects.find(p=>p.id===row.project)?.name || tr("历史记录")}
        </button>{" "}
        /
        <button disabled={!row.project} onClick={() => c.go({ page: "ai", task: row.task, row })}>
          {tr("测试任务")} {short(row.task)}
        </button>{" "}
        /
        {version ? (
          <button onClick={() => c.open(version, "ai")}>
            {tr("版本")} {short(version.id)}
          </button>
        ) : (
          <span>{r ? tr("运行快照") : tr("版本") + " " + short(row.id)}</span>
        )}
        {r && (
          <>
            {" "}
            /{" "}
            <button onClick={() => c.open(row, "execution")}>
              {tr("执行")} {short(r.id)}
            </button>{" "}
            /{" "}
            {statusOf(r)==="running"?tr("尚未结束"):<button onClick={() => c.open(row, "evidence")}>
              {tr("测试报告")}
            </button>}
          </>
        )}
      </div>
      {row.goal && (
        <p>
          {tr("需求编号")} · {row.goal}
        </p>
      )}
      {owner?.targets.map((t) => (
        <p key={t.id}>
          {t.name} · {t.environment} · {t.value}
        </p>
      ))}
      {parent && (
        <button className={btn} onClick={() => c.open(parent, "evidence")}>
          {tr("原始运行")} {short(parent.id)}
        </button>
      )}
      {r ? (
        <>
          <p>
            {stamp(row.time)} · {tr(states[shownState(r)])}{" "}
            {r.debug && " · " + tr("局部调试")} {r.build} {r.commit}
          </p>
          {Object.entries(r.items).map(([key, v]) => (
            <div className="px-proof" key={key} data-state={v.state}>
              <strong>
                {nodeName(row, key)} · {tr(states[v.state==="running"?shownState(r):v.state])}
              </strong>
              {v.note&&v.note!==tr(states[v.state])&&<p>{v.note}</p>}
              {v.detail&&<pre>{detailText(v.detail)}</pre>}
              {v.output&&v.id&&<ProofImages ticket={v.id} images={v.output.images}/>}
              {v.output?.images.map((i) => (
                <code key={i.key}>
                  {i.key} · {i.sha256}
                </code>
              ))}
              {v.id && (
                <code>
                  {v.id} {v.hash}
                </code>
              )}
            </div>
          ))}
          <details>
            <summary>{tr("运行编号与计划指纹")}</summary>
            <code>
              {r.id} · SHA256 {r.digest}
            </code>
          </details>
          <p>
            {tr(
              "本机索引仅供定位，结论以原始报告为准。离开后运行中状态需另行核对。",
            )}
          </p>
          <div className="px-actions">
            {c.issues.some((f) => f.events.some((v) => v.id === row.id)) && (
              <button className={btn} onClick={() => c.open(row, "issues")}>
                {tr("查看关联问题")} <ArrowUpRight size={14} />
              </button>
            )}
            {c.port.share &&
              row.project &&
              !archived &&
              statusOf(r) !== "running" && (
                <button
                  className={btn}
                  onClick={async () => {
                    if (
                      !await askConfirm(
                        tr(
                          "仅分享项目、任务、版本、运行编号、计划指纹、时间和状态计数。团队可见，不含源码与报告正文。",
                        ),
                        tr("确认分享"),
                      )
                    )
                      return;
                    try {
                      await c.port.share!(summaryOf(row, row.project));
                      info(tr("已共享运行摘要"));
                    } catch (e) {
                      info(String(e));
                    }
                  }}
                >
                  {tr("共享运行摘要")}
                </button>
              )}
            {replay}
          </div>
          {notice && <span role="status">{notice}</span>}
        </>
      ) : (
        <p>
          {row.version?.nodes
            .map((n) => tr(capabilities[n.kind].title))
            .join(" → ")}
        </p>
      )}
      {!r && replay}
      <h3>{tr("同一任务的版本与执行")}</h3>
      <TaskList rows={related.filter((x) => x.id !== row.id)} />
    </section>
  );
}
export function Targets() {
  const c = useProjects(),
    p = c.current!;
  const [kind, type] = useState<Target["kind"]>("web"),
    [value, write] = useState(""),
    [edit, choose] = useState<Target>();
  const [name, label] = useState(""),
    [environment, env] = useState("test");
  function set(t?: Target) {
    choose(t);
    type(t?.kind || "web");
    label(t?.name || "");
    env(t?.environment || "test");
    write(t?.value || "");
  }
  const options = {
    web: "网站",
    api: "API",
    folder: "工程目录",
    device: "设备",
  };
  return (
    <section className="px-card">
      <header>
        <h2>{tr("测试对象与环境")}</h2>
        <small>{p.targets.length}</small>
      </header>
      <p>
        {tr("登记对象不会授予访问权限。网站巡检仅支持已授权的本机 HTTP 地址。")}
      </p>
      {p.targets.map((t) => (
        <div className="px-row" key={t.id}>
          <div className="px-ref">
            {t.kind === "folder" ? (
              <FolderOpen size={17} />
            ) : (
              <Globe size={17} />
            )}
            <span>
              <strong>
                {t.name} · {tr(options[t.kind])}
              </strong>
              <small>
                {t.environment} · {t.value}
              </small>
            </span>
          </div>
          {!p.archived && (
            <>
              <button className={btn} onClick={() => set(t)}>
                {tr("编辑")}
              </button>
              {((t.kind === "folder" && !c.web) ||
                (t.kind === "web" && localURL(t.value))) && (
                <button
                  className={btn}
                  onClick={() => c.go({ page: "new", target: t })}
                >
                  {tr("新建测试")}
                </button>
              )}
              <button
                className={btn}
                onClick={async () => {
                  if (await askConfirm(tr("移除此对象？历史快照保持不变。"), tr("移除"), true))
                    c.save({
                      ...p,
                      targets: p.targets.filter((x) => x.id !== t.id),
                    });
                }}
              >
                {tr("移除")}
              </button>
            </>
          )}
        </div>
      ))}
      {!p.archived && (
        <form
          className="px-form"
          onSubmit={(e) => {
            e.preventDefault();
            const v = targetValue(kind, value);
            if (!v || !name.trim() || !environment.trim())
              return c.say(
                tr("请填写名称、环境及不含凭据和查询参数的有效地址。"),
              );
            if (
              kind === "folder" &&
              c.projects.some(
                (other) =>
                  other.id !== p.id &&
                  other.targets.some(
                    (a) =>
                      a.kind === "folder" &&
                      targetIdentity(kind,a.value) === targetIdentity(kind,v),
                  ),
              )
            )
              return c.say(tr("此目录已关联其他项目。"));
            if (
              c.save({
                ...p,
                targets: [
                  ...p.targets.filter((x) => x.id !== edit?.id),
                  {
                    id: edit?.id || crypto.randomUUID(),
                    kind,
                    name: name.trim(),
                    environment: environment.trim(),
                    value: v,
                  },
                ],
              })
            )
              set();
          }}
        >
          <label>
            {tr("对象类型")}
            <select
              value={kind}
              onChange={(e) => {
                type(e.target.value as Target["kind"]);
                write("");
              }}
            >
              {Object.entries(options)
                .filter(([key]) => !c.web || key !== "folder")
                .map(([key, v]) => (
                  <option key={key} value={key}>
                    {tr(v)}
                  </option>
                ))}
            </select>
          </label>
          <label>
            {tr("对象名称")}
            <input
              value={name}
              maxLength={90}
              required
              onChange={(e) => label(e.target.value)}
            />
          </label>
          <label>
            {tr("环境")}
            <input
              value={environment}
              required
              maxLength={60}
              onChange={(e) => env(e.target.value)}
            />
          </label>
          {kind === "folder" ? (
            <div>
              <button
                className={btn}
                type="button"
                onClick={async () => {
                  try {
                    const x = await c.port.pick?.();
                    if (x) write(x);
                  } catch (e) {
                    c.say(String(e));
                  }
                }}
              >
                {tr("选择工程目录")}
              </button>
              {c.port.root && (
                <button
                  type="button"
                  className={btn}
                  onClick={() => write(c.port.root!)}
                >
                  {tr("使用当前目录")}
                </button>
              )}
              <code>{value}</code>
            </div>
          ) : (
            <label>
              {tr(kind === "device" ? "设备标识" : "地址")}
              <input
                required
                maxLength={1024}
                value={value}
                onChange={(e) => write(e.target.value)}
              />
            </label>
          )}
          <button className={main}>
            {tr(edit ? "保存修改" : "添加测试对象")}
          </button>
          {edit && (
            <button type="button" className={btn} onClick={() => set()}>
              {tr("取消")}
            </button>
          )}
        </form>
      )}
    </section>
  );
}

export function Overview() {
  const c = useProjects(),
    p = c.current!;
  const [shared, read] = useState<(SharedRun & {created_by?:string})[]>([]);
  async function update(name: string, archived: boolean) {
    try {
      if (c.port.edit)
        await c.port.edit({
          id: p.id,
          workspace_id: p.workspace,
          name,
          status: archived ? "SUSPENDED" : "ACTIVE",
        });
      if (c.save({ ...p, name, archived }) && archived)
        c.activate("", { page: "spaces" });
    } catch (e) {
      c.say(String(e));
    }
  }
  return (<>
    <section className="px-card">
      <header><h2>{tr("基本信息")}</h2><Box size={16}/></header>
      <form key={p.id} onSubmit={e=>{
        e.preventDefault();if(c.save({...p,description:String(new FormData(e.currentTarget).get("description")||"")}))c.say(tr("已保存"));
      }}>
        <label>{tr("项目描述")}<textarea rows={3} name="description" defaultValue={p.description} readOnly={p.archived} maxLength={450}/></label>
        {!p.archived&&<button className={btn}>{tr("保存修改")}</button>}
      </form>
      <details><summary>{tr("项目编号")}</summary><code>{p.workspace} / {p.id}</code></details>
          <p>{tr("测试对象、笔记与运行索引保存在当前客户端。")}</p>
          {!c.port.localOnly && p.team && (
            <p>
              {tr("关联团队项目")} · {p.team.tenant} / {p.team.id}
            </p>
          )}
          <div className="px-actions">
            {c.port.manage && (
              <>
                <button
                  className={btn}
                  onClick={async () => {
                    const n = await askText(tr("项目名称"), tr("重命名项目"), {initial: p.name, limit: 128});
                    if (n && n.length <= 128) void update(n, !!p.archived);
                  }}
                >
                  {tr("重命名")}
                </button>
                <button
                  className={btn}
                  onClick={async () => {
                    if (
                      p.archived ||
                      await askConfirm(
                        tr(
                          "确认归档项目？历史证据保留，恢复后可继续创建测试。",
                        ),
                        tr("归档项目"), true,
                      )
                    )
                      void update(p.name, !p.archived);
                  }}
                >
                  <Archive size={14} />
                  {tr(p.archived ? "恢复项目" : "归档项目")}
                </button>
              </>
            )}
          </div>
          {c.port.pull && (
            <>
              <button
                className={btn}
                onClick={async () => {
                  try {
                    read(await c.port.pull!(p.id));
                    c.say(tr("团队摘要已刷新"));
                  } catch (e) {
                    c.say(String(e));
                  }
                }}
              >
                <RefreshCw size={14} />
                {tr("获取团队运行摘要")}
              </button>
              {!!shared.length && <small>{tr("客户端上报的摘要，仅供定位。请核对原始报告后再做发布决定。")}</small>}
              {shared.map((v) => (
                <p key={JSON.stringify([v.created_by,v.run_id])}>
                  {stamp(v.created_at)} · {short(v.task_id)} / {short(v.run_id)}{" "}
                  · {v.state} · {tr("受阻")} {v.blocked}/{v.steps}
                </p>
              ))}
            </>
          )}
        </section>
      <Targets />
    </>
  );
}
export function Scoped({id,children,category,query}:{id:string;children:ReactNode;category?:string;query?:string}){
  const c=useProjects(),current=c.projects.find(p=>p.id===id);
  const rows=c.rows.filter(r=>r.project===id);
  return <Context.Provider value={{...c,id,current,category,query,rows,runs:rows.filter(r=>r.run),tasks:c.tasks.filter(t=>t.project===id),issues:findings(rows,c.info.b)}}>{children}</Context.Provider>
}
export function Assets() {
  const c = useProjects(),
    p = c.current!;
  const goals = Array.from(new Set(c.rows.map((r) => r.goal).filter(Boolean)));
  const [notes,write]=useState(p.notes||"");
  const [preview,toggle]=useState(!!p.notes);
  return (
    <>
      <section className="px-card">
        {c.category==="goals"&&(!goals.length?<p>{tr("暂无关联需求")}</p>:goals.filter(g=>!c.query||g?.includes(c.query)).map((g) => (
          <details key={g}>
            <summary>{g}</summary>
            <TaskList rows={c.rows.filter((v) => v.goal === g)} />
          </details>
        )))}
        {c.category==="notes"&&<form
          onSubmit={(e) => {
            e.preventDefault();
            if (
              c.save({
                ...p,
                notes: String(new FormData(e.currentTarget).get("notes")),
              })
            )
              c.say(tr("已保存"));
          }}
        >
          <div className="pc-seg">
            <button type="button" aria-pressed={!preview} onClick={()=>toggle(false)}>{tr("编辑")}</button>
            <button type="button" aria-pressed={preview} onClick={()=>toggle(true)}>{tr("预览")}</button>
          </div>
          {preview&&<div className="lib-markdown">
            {notes.split("\n").map((line,i)=>/^#{1,3} /.test(line)?<h3 key={i}>{line.replace(/^#{1,3} /,"")}</h3>:
              <p key={i}>{line.replace(/^[-*] /,"• ")||" "}</p>)}
          </div>}
          <textarea hidden={preview} readOnly={p.archived}
            name="notes"
            rows={4}
            maxLength={4096}
            value={notes} onChange={e=>write(e.target.value)}
            placeholder={tr("记录项目约定与历史风险，请勿填写密钥。")}
          />
          {!p.archived && <button className={btn}>{tr("保存笔记")}</button>}
        </form>}
      </section>
    </>
  );
}
export function LinkRecord({type,record,related}:{type:string;record:string;related?:string[]}){
 const c=useProjects();
 if(!record||!c?.projects.length||c.id)return null;
 const id=c.ownerOf(type,record);
 if(id)return <small className="px-tag">{c.projects.find(p=>p.id===id)?.name||tr("项目不可用")}</small>
 return <select className="px-assign" aria-label={tr("关联项目")} value="" onChange={async e=>{
   const target=e.currentTarget.value;
   if(target && await askConfirm(tr("确定关联这条记录及其相关运行？"),tr("确认关联")))c.bind(type,record,target,related)
 }}><option value="">{tr("关联项目")}</option>{c.projects.filter(p=>!p.archived).map(p=><option key={p.id} value={p.id}>{p.name} · {short(p.id)}</option>)}</select>
}
export function ProjectSurface({ children }: { children: ReactNode }) {
  const c = useProjects(),
    page = c.port.page;
  if (!pages[page] && page !== "new") return <>{children}</>;
  if (c.id && !c.current)
    return (
      <section className="px-card">
        {tr("项目不可用")}{" "}
        <button className={btn} onClick={() => c.activate("")}>
          {tr("全部项目")}
        </button>
      </section>
    );
  if (page === "new")
    return c.current?.archived ? (
      <section className="px-card">
        {tr("已归档")}{" "}
        <button className={btn} onClick={() => c.go({ page: "spaces" })}>
          {tr("项目设置")}
        </button>
      </section>
    ) : (
      <div
        className="px-editor"
        key={c.id + "-" + (c.jump?.id || c.jump?.target?.id || "")}
      >
        {children}
      </div>
    );
  if(page==="home")return c.current?<ProjectHome key={c.id}/>:<>{children}</>;
  return <Portfolio key={c.id+":"+page} page={page}>{children}</Portfolio>
}

export function TeamBinding({
  scope,
  api,
  tenant,
  request,
}: {
  scope: string;
  api: string;
  tenant: string;
  request: (action: string, body?: object) => Promise<any>;
}) {
  const c = useProjects(),
    p = c.current;
  const [teams, load] = useState<Team[]>([]),
    [info, note] = useState(""),
    [picked, choose] = useState("");
  if (!p || p.archived) return null;
  const match =
    p.team?.api === api && p.team?.tenant === tenant ? p.team.id : "";
  const available = teams.find(
    (t) => t.id === match && t.status !== "SUSPENDED",
  );
  async function act(action: () => Promise<void>) {
    try {
      note("");
      await action();
    } catch (e) {
      note(String(e));
    }
  }
  const snapshots = c.runs
    .filter((r) => statusOf(r.run!) !== "running")
    .slice(0, 20);
  return (
    <div className="px-card" key={scope}>
      <strong>
        {tr("关联团队项目")} · {p.name}
      </strong>
      <div className="px-actions">
        <button
          className={btn}
          onClick={() =>
            act(async () => {
              load(await request("projects"));
              choose("");
            })
          }
        >
          {tr("获取团队项目")}
        </button>
        {teams.length > 0 && (
          <>
            <select
              value={picked}
              aria-label={tr("团队项目")}
              onChange={(e) => choose(e.target.value)}
            >
              <option value="">{tr("选择项目")}</option>
              {teams
                .filter((t) => t.status !== "SUSPENDED")
                .map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name} / {t.id}
                  </option>
                ))}
            </select>
            <button
              className={btn}
              disabled={!picked}
              onClick={async () => {
                if (await askConfirm(p.name + " → " + tenant + " / " + picked, tr("确认关联")))
                  c.save({ ...p, team: { api, tenant, id: picked } });
              }}
            >
              {tr("确认关联")}
            </button>
          </>
        )}
        {match && (
          <button
            className={btn}
            onClick={() => c.save({ ...p, team: undefined })}
          >
            {tr("解除关联")}
          </button>
        )}
      </div>
      {available && (
        <>
          <p>
            {p.name} → {available.name} / {match}
          </p>
          <button
            className={btn}
            disabled={!snapshots.length}
            onClick={() =>
              act(async () => {
                if (
                  !await askConfirm(
                    tr(
                      "仅分享项目、任务、版本、运行编号、计划指纹、时间和状态计数。团队可见，不含源码与报告正文。",
                    ) +
                      "\n" +
                      available.name +
                      " · " +
                      snapshots.length,
                    tr("确认分享"),
                  )
                )
                  return;
                for (const row of snapshots)
                  await request("share_run", summaryOf(row, match));
                note(tr("已共享运行摘要") + " · " + snapshots.length);
              })
            }
          >
            {tr("共享最近运行摘要")} · {snapshots.length}
          </button>
        </>
      )}
      {info && <p role="status">{info}</p>}
    </div>
  );
}
