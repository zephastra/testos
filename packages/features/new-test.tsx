"use client";
import { useContext, useState, useEffect, useRef } from "react";
import {
  Sparkles,
  ArrowRight,
  Boxes,
  ShieldCheck,
  Workflow,
  ScanLine,
  Activity,
  Code2,
  History,
  FileText,
  X,
  Settings2,
  Undo2,
  Play,
} from "lucide-react";
import { translate as tr, useLocale } from "@testos/i18n";
import {
  pendingMigration, clearLegacyStop, planSummary,
  assessUI,
  capabilities as catalog,
  chain,
  step,
  order,
  executionPlan,
  parseSteps,
  positionLimit,
  resourcePaths,
  readStore,
  fingerprint,
  type Kind,
  type Step,
  type Version,
  type StudioHost, type ProjectRead,
  type Proof,
} from "@testos/platform/workflow";
import {useProjects} from "./project-space";
import {activeRuns as jobs,snapshot,localURL,projectOf,type RecordLog} from "@testos/platform/projects";
import {ProjectMethods} from "./project-methods";
import { NodeInspector, ScenarioDetails } from "./node-inspector";
import { WorkflowCanvas, arrange } from "./workflow-canvas";
import {PlanContext, useAgentPage} from "./workspace-agent";
import { goalUrl } from "./site-intent";
import { UiStudio } from "./ui-studio";
import type { TourRow } from "@testos/platform/ui-tour";

const icons = {
  ui: ScanLine,
  suite: Code2,
  performance: Activity,
  regression: History,
  assertion: ShieldCheck,
  report: FileText,
};
const kinds = Object.keys(catalog) as Kind[];
const button = "button button-secondary";
const title = (k: Kind) => tr(catalog[k].title);
type Log = RecordLog;

const changed = "testos.workflow.changed";
const status = {
  running: "执行中",
  done: "已完成",
  blocked: "受阻",
  skipped: "未执行",
  review: "待复核",
};
export function NewTest(input: StudioHost) {
  const index=useProjects(), owner=index.current;
  const folders=owner?.targets.filter(t=>t.kind==="folder")||[];
  const sites=owner?.targets.filter(t=>t.kind==="web")||[];
  const host=owner&&!folders.some(t=>t.value===input.projectRoot)
    ? {...input,projectRoot:undefined,projectName:undefined,suite:undefined} : input;
  const [retest,retry]=useState<string>();
  const inProject=(row:{taskId?:string;id:string})=>projectOf(index.info.b,host.scope,row)===index.id;
  useLocale();
  const { scope, port, paired, assets } = host;
  const [goalRef, reference] = useState("");
  const [requiredSuite, pinSuite] = useState<string>();
  const [taskId, identify] = useState("");
  const [, refreshMigration] = useState(0);
  const [project,setProject]=useState<ProjectRead>();
  const [method,setMethod]=useState<StudioHost["suite"]>();
  const suite=project ? method : host.suite;
  const projectPath=project?.root || host.projectRoot;
  const projectTitle=project?.name || host.projectName;
  function chooseMethod(next:StudioHost["suite"]){
    setMethod(next);
    pinSuite(next?.id);
    setConfirm(false); inspect(false); update(undefined);
  }
  const [guided,guide]=useState(!!host.initialGoal);
  const [turns,remember]=useState<string[]>([]);
  const [manual,choose]=useState(false);
  const [observations,observe]=useState<string[]>([]);
  const [follow,followUp]=useState("");
  const [calls,count]=useState(0);
  const consumed=useRef<unknown>(null);
  const [inspecting,inspectingNow]=useState(false);
  async function inspectProject(current:boolean,rescan=false,path?:string){
    if(!host.reviewProject || working) return;
    busy(true); say("");
    try{
      const data=rescan&&project?.rescan ? await project.rescan() : await host.reviewProject(current,path);
      if(!data || !alive.current || (host.sessionActive && !host.sessionActive()))return;
      const linked=index.projects.find(p=>p.targets.some(t=>t.kind==="folder"&&t.value.toLowerCase()===data.root.toLowerCase()));
      if(linked&&owner&&linked.id!==owner.id)throw Error(tr("此目录已关联其他项目。")+" "+linked.name);
      setProject(data);
      chooseMethod(data.suite);
      setConfirm(false);inspect(false);
      observe(old=>[...old,"Review · "+data.summary.checked+" · "+data.summary.total+" · "+data.summary.audit]);
      update(undefined); notify({panel:"node"});
    }catch(e){say(String(e))}finally{busy(false)}
  }
  const [mode, show] = useState<"start" | "ui" | "graph">("start");
  const [nodes, set] = useState<Step[]>([]);
  const [past, history] = useState<Step[][]>([]);
  const [selected, select] = useState("");
  const [wire, link] = useState("");
  const [redo, future] = useState<Step[][]>([]);
  const [code, pair] = useState("");
  const [name, rename] = useState("");
  const [versions, library] = useState<Version[]>([]);
  const [logs, records] = useState<Log[]>([]);
  const [prompt, describe] = useState(host.initialGoal??"");
  const [target, setTarget] = useState(goalUrl(host.initialGoal??""));
  const [answer, respond] = useState("");
  const [draft, propose] = useState<{
    steps: Kind[];
    nodes?: { after: number[]; mobile?: boolean; dark?: boolean }[];
    reason: string;
    questions?: string[];
    gaps: string[];
  } | null>(null);
  const [message, say] = useState("");
  const [working, busy] = useState(false);
  const [build, setBuild] = useState(""),
    [commit, setCommit] = useState("");
  const [log, update] = useState<Log>();
  const [parent, resumedFrom] = useState<string>();
  const [activeJob, setActiveJob] = useState("");
  const preview = useRef<HTMLDivElement>(null);
  const editor = useRef<HTMLElement>(null);
  const planning = useContext(PlanContext);
  const [signal, notify] = useState<{panel:"ai"|"node"}>();
  const [debug, debugNode] = useState<string>();
  const [review, inspect] = useState(false);
  // UI consent is transient. Never persist credentials or use it in place of host authorization.
  const [consent, accept] = useState<string>();
  function binding() {
    return JSON.stringify([scope, snapshot(owner,nodes,projectPath), retest,taskId, goalRef, requiredSuite, debug, nodes, build, commit,
      nodes.some(n=>n.kind==="suite") ? suite?.id : null,
      nodes.map(n=>assets?.find(a=>a.kind===n.kind && a.id===n.ref)?.detail)]);
  }
  const confirm = consent !== undefined && consent === binding();
  function setConfirm(ok: boolean) { accept(ok ? binding() : undefined); }
  useEffect(()=>{ if (consent && !confirm) accept(undefined); },[consent,confirm]);
  const [receipt, setReceipt] = useState("");
  const panel = useRef<HTMLDetailsElement>(null);
  const [background, setBackground] = useState<TourRow>();
  const [detail, setDetail] = useState<TourRow | "">("");
  const receiptKey = scope + ".background"+(owner?"."+owner.id:"");
  useEffect(() => {
    setReceipt(localStorage.getItem(receiptKey) || "");
    setBackground(undefined);
    setDetail("");
  }, [receiptKey]);
  async function job(action: string, ticket?: string) {
    if (!port || (host.sessionActive && !host.sessionActive())) return;
    try {
      let steps = background?.steps;
      if (action === "job_submit") {
        if (project || !confirm || !review || debug || nodes.some(n=>n.pages?.length || n.actions?.length)) return;
        const list = check().filter((n) => n.kind !== "report");
        if (
          list.some(
            (n) =>
              (n.kind !== "ui" && !(n.kind === "suite" && suite && !paired)) ||
              n.sample,
          )
        )
          return;
        steps = list.map((n) => {
          const after = n.after.map((id) => list.findIndex((x) => x.id === id));
          return n.kind === "suite"
            ? { suite: suite!.id, after }
            : {
                url: n.url,
                dark: n.dark,
                mobile: n.mobile,
                assets: resourcePaths(n.resources),
                after,
              };
        });
      }
      if (
        action === "job_resume" && steps.some((s:TourRow)=>pendingMigration(scope,s.suite?"suite":"ui"))
      ) throw Error(tr("旧版已停用此节点，请先确认迁移"));
      if (
        action === "job_resume" &&
        (steps.some((s: TourRow) => s.suite && suite?.id !== s.suite) ||
          !window.confirm(
            tr("已确认本机目标与原环境一致，授权继续未执行的步骤和截图。") +
              "\n" +
              JSON.stringify(steps),
          ))
      )
        return;
      if (
        action === "job_abandon" &&
        !window.confirm(
          tr("仅在确认原进程已中断后操作。当前步骤将记为证据不全，不再重试。"),
        )
      )
        return;
      busy(true);
      setDetail("");
      const r = await port(
        {
          action,
          key: receipt.trim(),
          steps,
          ticket,
          revision: background?.revision,
          fingerprint: background?.fingerprint,
        },
        code.trim(),
      );
      if (host.sessionActive && !host.sessionActive()) return;
      if (action === "job_report") {
        setDetail(r);
        return;
      }
      setBackground(r);
      setReceipt(r.key);
      if (action === "job_submit" || action === "job_resume")
        requestAnimationFrame(() =>
          panel.current?.scrollIntoView({ block: "start" }),
        );
      if (action === "job_submit") {
        setConfirm(false);
        inspect(false);
      }
      localStorage.setItem(receiptKey, r.key);
      say("");
    } catch (e) {
      say(
        tr("后台操作失败，请检查凭证、执行器权限和共享目录后刷新。") +
          String(e),
      );
    } finally {
      busy(false);
    }
  }
  const alive = useRef(true);
  const versionsKey = scope + ".flows",
    logKey = scope + ".proofs";
  const active = nodes.find((n) => n.id === selected);
  const [recent, setRecent] = useState<Kind[]>([]);
  useEffect(()=>{
    try {setRecent(readStore<Kind>(scope+".recentNodes").filter(k=>kinds.includes(k)&&!catalog[k].protected).slice(0,3))}
    catch {setRecent([])}
  },[scope]);
  function noteUsed(kind: Kind) {
    const next = [kind,...recent.filter(k=>k!==kind)].slice(0,3);
    setRecent(next);
    try {localStorage.setItem(scope+".recentNodes",JSON.stringify(next))} catch { /* optional */ }
  }
  const selectedLabel=active ? "#"+(nodes.indexOf(active)+1)+" · "+title(active.kind) : "";
  const agentFocus=active ? [
    tr("当前节点")+" "+selectedLabel,
    active.kind==="ui" ? "target="+(active.sample?"sample":active.url?"set":"missing")+" · pages="+(active.pages?.length??0)+" · actions="+(active.actions?.length??0)+" · mobile="+active.mobile+" · dark="+active.dark
    : active.kind==="suite" ? "method="+(suite ? suite.method||"suite":"missing")+" · "+(project ? "tests="+project.summary.tests+" · syntax="+project.summary.checked+" · savedRule="+!!project.checks?.saved+" · targets="+(project.checks?.targets.length??0) : "scanned=false")
    : active.kind==="performance"||active.kind==="regression" ? "scenario="+(active.ref?"set":"missing")+" · build="+(build.trim()?"set":"missing")+" · sha="+(/^[a-f0-9]{40}$/i.test(commit)?"set":"missing")
    : active.kind==="assertion" ? "ui.v1 · findings=0 · verified >= "+(active.minimum??0)
    : tr("汇总报告"),blocker(active)?.code,problem(active)||tr("已配置")].join(" · ") : tr("工作流属性");
  useAgentPage(mode==="graph"?{
    id:"workflow",title:selectedLabel || tr("工作流"),
    workflow:{ready:!working && !activeJob && !review, node:active && active.kind!=="report" ? title(active.kind):undefined},
    facts:[agentFocus,...(log?.debug ? [tr("局部结果不能替代完整回归。")] : []), ...nodes.map((n,i)=>"#"+(i+1)+" · "+title(n.kind)+" · "+catalog[n.kind].driver+
      (n.kind==="ui"?" · "+[n.sample?"sample":n.url?"target set":"no target",n.dark?"dark":"",n.mobile?"mobile":""].filter(Boolean).join(" "):"")+
      " · "+tr("上游依赖")+" "+(n.after.map(id=>nodes.findIndex(a=>a.id===id)+1).join(",")||"—")+
      (n.kind==="assertion" ? " · findings=0 · verified >= "+(n.minimum??0) : "")+
      (problem(n)?" · "+problem(n):"")+(log?.items[n.id]?" · "+(log.items[n.id].verdict??log.items[n.id].state):""))],
    hint:tr("可解读依赖与缺项，也可起草变更。采用前不会修改画布。")
  }:guided&&mode==="start"?{
    id:"guided",title:tr("测试会话"),hint:tr("只共享步骤和结果摘要，不包含需求原文、路径或源码。"),
    facts:["Plan · "+(draft?.steps.join(" → ")||"NOT_RUN"),...observations.slice(-8)]
  }:null);
  const [originVersion, base] = useState<Version>();
  const lastVersion =
    originVersion ?? versions.find((v) => v.name === name.trim());
  function diff() {
    if (!lastVersion) return [];
    const summary = (n: Step) =>
      JSON.stringify([
        n.kind,
        n.url,
        n.resources,n.pages,n.actions,n.minimum,
        n.mobile,
        n.dark,
        n.sample,
        n.ref,
        n.after,
      ]);
    const prev = lastVersion.nodes;
    return [
      ...nodes.flatMap((n, i) => {
        const old = prev.find((p) => p.id === n.id);
        if (old && summary(old) === summary(n)) return [];
        return [
          (old ? "Δ " : "+ ") +
            (i + 1) +
            " · " +
            title(n.kind) +
            (old ? " · " + tr("检查参数或依赖变化") : ""),
        ];
      }),
      ...prev
        .filter((p) => !nodes.some((n) => n.id === p.id))
        .map((n) => "− " + title(n.kind)),
    ];
  }
  async function importFile(f?: File) {
    if (!f) return;
    try {
      if (f.size > 65536) throw Error("64 KB");
      const data = JSON.parse(await f.text());
      if (
        data.schema !== 1 ||
        typeof data.name !== "string" ||
        data.name.length > 80
      )
        throw Error("Invalid template");
      const safe = parseSteps(data.nodes).map((n) => ({
        ...n,
        url: "",
        resources: "", pages:undefined, actions:undefined,
        ref: "",
      }));
      order(safe);
      open(safe, data.name);
      say(tr("已导入结构，需重新设置目标和回归。"));
    } catch (e) {
      say(String(e));
    }
  }
  function exportFile() {
    try {
      order(nodes);
      const data = {
        schema: 1,
        name: name.slice(0, 80),
        nodes: parseSteps(nodes).map(({alias, ...n}) => ({
          ...n,
          url: "",
          resources: "", pages:undefined, actions:undefined,
          ref: "",
        })),
      };
      const a = document.createElement("a");
      a.href = URL.createObjectURL(
        new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }),
      );
      a.download = "testos-workflow.json";
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1500);
    } catch (e) {
      say(String(e));
    }
  }
  useEffect(() => {
    alive.current = true;
    const sync = () => {
      setActiveJob(jobs.get(scope)?.id ?? "");
      records(readStore<Log>(logKey).filter(inProject));
    };
    window.addEventListener(changed, sync);
    try {
      library(
        readStore<Version>(versionsKey).filter(inProject).map((v) => ({
          ...v,
          nodes: parseSteps(v.nodes),
        })),
      );
      sync();
    } catch {
      say(tr("无法读取本地工作流记录"));
    }
    return () => {
      alive.current = false;
      window.removeEventListener(changed, sync);
    };
  }, [scope,index.id]);
  function edit(next: Step[], remember = true) {
    if (working) return;
    if (remember) future([]);
    if (remember) history((p) => [...p.slice(-29), nodes]);
    set(next);
    update(undefined);
    inspect(false);
    setConfirm(false);
    link("");
    say("");
    propose(null);
  }
  function open(next: Step[], label = "", source?: Version) {
    offerScope(undefined);
    retry(undefined);
    resumedFrom(undefined);
    base(source);
    setProject(undefined);setMethod(undefined);
    pinSuite(source?.suiteId);
    reference(source?.goalRef || "");
    identify(source?.taskId || source?.id || crypto.randomUUID());
    notify({panel:"node"});
    future([]);
    setBuild("");
    setCommit("");
    edit(next, false);
    history([]);
    rename(label);
    select(next[0]?.id || "");
    show("graph");
  }
  const [runRequest,requestReview]=useState(false);
  useEffect(()=>{
    if(runRequest&&!working&&nodes.length&&mode==="graph"){
      requestReview(false);prepare()
    }
  },[runRequest,working,mode,nodes]);
  const opened=useRef(false);
  useEffect(()=>{
    if(opened.current)return;
    opened.current=true;
    const row=index.jump?.row,t=index.jump?.target;
    try{
      if(row&&row.project===index.id){
        if(index.jump?.tab==="preview") requestReview(true);
        if(row.version)open(parseSteps(row.version.nodes),row.name,row.version);
        else if(row.run?.plan&&!row.run.debug){
          const r=row.run;
          open(parseSteps(row.run.plan),row.name);
          identify(row.task);reference(r.goalRef||"");pinSuite(r.suiteId);if(index.jump?.tab!=="copy")retry(r.id);
          setBuild(r.build||"");setCommit(r.commit||"");
          say(tr("已载入原计划，请核对对象、版本和执行范围后重新授权。"));
        }
        if(index.jump?.tab==="copy"){
          identify(crypto.randomUUID());rename(row.name+" · "+tr("副本"));base(undefined)
        }
        const pinned=(row.run||row.version)?.owner?.targets.filter(t=>t.kind==="folder");
        if(pinned?.length===1&&folders.some(f=>f.id===pinned[0].id&&f.value===pinned[0].value)){
          void inspectProject(false,false,pinned[0].value);
        }
      }else if(t&&owner?.targets.some(a=>a.id===t.id)){
        if(t.kind==="web"&&localURL(t.value)){
          const steps=chain(["ui"]);steps[0].url=t.value;open(steps,t.name);
        }else if(t.kind==="folder"){
          open(chain(["suite"]),t.name);void inspectProject(false,false,t.value)
        }
      }
    }catch(e){say(String(e))}
  },[]);
  function startNode(kind: Kind) {
    noteUsed(kind);
    const next = chain([kind]);
    if (kind === "ui") next[0].url = target.trim() || goalUrl(prompt);
    open(next);
  }
  function change(id: string, p: Partial<Step>) {
    edit(nodes.map((n) => (n.id === id ? { ...n, ...p } : n)));
  }
  const [offer, offerScope] = useState<{id:string; url:string; pages:string[]; actions:string[]; resources:string[]}>();
  async function discoverResources(n: Step) {
    if (
      !port ||
      available("ui") ||
      n.sample ||
      !n.url ||
      !window.confirm(
        tr("仅访问本机入口，发现页面、资源和可验证控件。此时不点击控件。") +
          "\n" +
          n.url,
      )
    )
      return;
    busy(true);
    try {
      const input = { url: n.url, pixels: false };
      const preview = await port({ ...input, action: "preview" }, code.trim());
      if (!alive.current || (host.sessionActive && !host.sessionActive()))
        return;
      const result = await port(
        {
          ...input,
          action: "discover",
          ticket: preview.ticket,
          approved: preview.digest,
        },
        code.trim(),
      );
      if (!alive.current || (host.sessionActive && !host.sessionActive()))
        return;
      const collect = (key:string) => Array.from(new Set<string>(result.report.runs.flatMap((r: TourRow) =>
        r.nodes.flatMap((node: TourRow) => node.state?.[key] || []))));
      const resources = collect("suggested_assets"), pages = collect("suggested_pages"), actions = collect("candidates");
      offerScope({id:n.id,url:n.url,resources,pages,actions});
      say(resources.length || pages.length || actions.length ? "" : tr("没有发现可添加的路径，请核对页面是否已加载。"));
    } catch (e) {
      say(String(e));
    } finally {
      busy(false);
    }
  }
  function connect(id: string, wireSource = wire) {
    const wire = wireSource;
    if (wire && wire !== id) {
      const dest = nodes.find((n) => n.id === id)!;
      if (dest.kind==="assertion" && !dest.after.includes(wire) &&
          (dest.after.length || nodes.find(n=>n.id===wire)?.kind!=="ui")) {
        link("");
        say(tr("请连接一个 UI 巡检输出"));
        return;
      }
      const after = dest.after.includes(wire)
        ? dest.after.filter((a) => a !== wire)
        : [...dest.after, wire];
      const ancestors = (key: string, seen = new Set<string>()): boolean => {
        if (key === id) return true;
        if (seen.has(key)) return false;
        seen.add(key);
        return !!nodes
          .find((n) => n.id === key)
          ?.after.some((a) => ancestors(a, seen));
      };
      if (after.includes(wire) && ancestors(wire)) {
        say(tr("存在循环依赖"));
        link("");
        return;
      }
      change(id, { after });
    }
    select(id);
    link("");
  }
  function insert(v: Version) {
    try {
      const source = order(v.nodes);
      if (v.suiteId && source.some(n=>n.kind==="suite") && v.suiteId!==suite?.id)
        throw Error(tr("项目计划已变化，请重新审查项目。"));
      const ids = new Map(source.map((n) => [n.id, crypto.randomUUID()]));
      const clone = (n: Step) => ({
        ...n,
        id: ids.get(n.id)!,
        after: n.after.map((id) => ids.get(id)!),
      });
      const additions = source.filter((n) => n.kind !== "report").map(clone);
      if (nodes.length + additions.length > 24)
        throw Error(tr("节点数不能超过 24"));
      const outputs = clone(source.find((n) => n.kind === "report")!).after;
      const merged = [
        ...nodes.map((n) =>
          n.kind === "report" ? { ...n, after: [...n.after, ...outputs] } : n,
        ),
        ...additions,
      ];
      edit(arrange(merged));
      select(additions[0].id);
    } catch (e) {
      say(String(e));
    }
  }
  function add(k: Kind, point?: { x: number; y: number }, source=wire) {
    if (nodes.length >= 24 || catalog[k].protected) return;
    const end = nodes.find((n) => n.kind === "report")!;
    const n = step(k, 0);
    const y = Math.max(
      80,
      ...nodes.filter((a) => a.kind !== "report").map((a) => a.y + 156),
    );
    const position = point
      ? {
          x: Math.max(-positionLimit, Math.min(positionLimit, Math.round(point.x - 100))),
          y: Math.max(-positionLimit, Math.min(positionLimit, Math.round(point.y - 66))),
        }
      : { x: 30, y };
    while (
      nodes.some(
        (a) =>
          Math.abs(a.x - position.x) < 222 && Math.abs(a.y - position.y) < 146,
      )
    )
      position.y += 156;
    if (position.y > positionLimit) {
      position.x = 30;
      position.y = 0;
      while (
        nodes.some(
          (a) =>
            Math.abs(a.x - position.x) < 222 &&
            Math.abs(a.y - position.y) < 146,
        )
      )
        position.y += 156;
    }
    if (
      source &&
      nodes.some((node) => node.id === source && node.kind !== "report")
    )
      n.after = [source];
    if (k === "assertion" && source && nodes.find(a=>a.id===source)?.kind!=="ui") {
      link("");
      say(tr("请连接一个 UI 巡检输出"));
      return;
    }
    noteUsed(k);
    if (k === "assertion" && !source && active?.kind==="ui") n.after=[active.id];
    if (k==="assertion" && !point && nodes.length===2 && n.after.length===1 && end.after.includes(n.after[0])) {
      edit(arrange([nodes.find(a=>a.id===n.after[0])!,n,{...end,after:[n.id]}]));
      select(n.id);
      return;
    }
    edit([
      ...nodes.map((a) =>
        a === end ? { ...a, after: [...a.after, n.id] } : a,
      ),
      { ...n, ...position },
    ]);
    select(n.id);
  }
  function available(k: Kind) {
    if (pendingMigration(scope, k)) return tr("旧版已停用此节点，请先确认迁移");
    if (k === "suite" && requiredSuite && requiredSuite!==suite?.id)
      return tr("项目计划已变化，请重新审查项目。");
    if (k === "suite" && !suite) {
      if (!host.reviewProject) return tr("本地代码审查需使用桌面端。");
      if (!project) return tr(host.projectName?"请先审查当前项目":"请先选择项目目录");
      if (project.summary.tests) return tr("已有测试未能生成执行计划。请查看扫描详情。");
      if (project.checks?.saved) return tr("未发现测试文件。已找到独立规则，可核对并生成边界检查。");
      if (project.summary.checked || project.document) return tr("未发现测试文件。请选择下方可用的检查方式。");
      return tr("未找到支持的测试或可检查的源文件，请更换项目。");
    }
    if (k === "ui" && !port) return tr("UI 巡检需要操作员或管理员权限。");
    if (
      (k === "performance" || k === "regression") &&
      !assets?.some((a) => a.kind === k)
    )
      return tr("需要团队空间内已批准的回归");
    return "";
  }
  useEffect(() => {
    const request = planning?.request;
    if (!request || consumed.current===request) return;
    consumed.current=request;
    planning.consume();
    if (working || activeJob || review || inspecting) {
      say(tr("请先结束当前操作，返回测试方式后再起草。"));
      return;
    }
    if (request.action!=="draft" && request.action!=="model") {
      if (mode!=="graph") return;
      if (request.action==="preflight") prepare();
      else if (active && active.kind!=="report") prepare(active.id);
      return;
    }
    const value = guided && mode!=="graph" && prompt.trim() ? prompt+"\n"+request.goal : request.goal;
    if(mode!=="graph"){guide(true);show("start");}
    describe(value);
    setTarget(goalUrl(value)||(guided?target:""));
    respond("");
    propose(null);
    choose(request.action==="draft" && mode==="graph");
    if (request.action==="model") {
      propose(null);
      if (!port || (paired && !code.trim())) say(tr("请先配置执行器或填写配对码，再点击 AI 生成工作流。"));
      else void generate(value);
    }
    if (mode === "graph") notify({panel:"ai"});
    else requestAnimationFrame(() => document.querySelector(".test-start .wf-ai")?.scrollIntoView({block:"nearest"}));
  }, [planning?.request]);
  async function generate(goal=prompt) {
    if (!port) return;
    busy(true);
    say("");
    propose(null);
    try {
      if(calls>=6) throw Error(tr("已达到本次会话规划上限，请手动选择步骤。"));
      const input = {prompt:goal.trim(),guided:true};
      if(input.prompt.length>3000)throw Error(tr("请缩短需求至 3000 字以内"));
      const info = await port({ ...input, action: "flow_provider" }, code);
      if (
        !alive.current ||
        !window.confirm(
          tr("仅发送以下需求和本机能力摘要，最多调用模型 3 次。请移除敏感信息。") +
            "\n" +
            info.name+"\n\n"+input.prompt,
        )
      )
        return;
      count(c=>c+1);
      const r = await port(
        { ...input, action: "flow_plan", approved: info.digest },
        code,
      );
      if (
        !Array.isArray(r.steps) ||
        !r.steps.length ||
        r.steps.length > 8 ||
        r.steps.some((k: Kind) => !kinds.includes(k) || k === "report" || k==="assertion") ||
        !Array.isArray(r.gaps)
      )
        throw Error("Invalid draft");
      if(!alive.current) return;
      remember(old=>[...old,r.reason]);
      if(r.audit)observe(old=>[...old,"AI · "+r.rounds+" · "+r.tools.join(", ")+" · "+r.audit]);
      choose(false);
      propose({
        steps: r.steps,
        nodes: r.nodes,
        reason: r.reason,
        questions: r.questions,
        gaps:r.gaps,
      });
    } catch (e) {
      say(String(e)+" · "+tr("可继续手动选择步骤"));
      choose(true);
    } finally {
      busy(false);
    }
  }
  function save() {
    try {
      const v = {
        id: crypto.randomUUID(),
        owner:snapshot(owner,nodes,projectPath),
        taskId,
        goalRef: goalRef || undefined,
        suiteId: nodes.some(n=>n.kind==="suite") ? requiredSuite ?? suite?.id : undefined,
        name: name.trim() || tr("未命名工作流"),
        nodes: parseSteps(nodes),
        date: new Date().toISOString(),
      };
      const list = [v, ...readStore<Version>(versionsKey)];
      localStorage.setItem(versionsKey, JSON.stringify(list));
      library(list.filter(inProject));
      window.dispatchEvent(new Event(changed));
      base(v);
      rename(v.name);
      say(tr("版本已保存到本机"));
    } catch (e) {
      say(String(e));
    }
  }
  type Issue={id?:string;code:string;text:string;status:string;action:string;global?:boolean};
  function blocker(n:Step):Issue|undefined{
    const issue=(code:string,text:string,status:string,action:string,global=false):Issue=>
      ({id:n.id,code,text,status:tr(status),action:tr(action),global});
    if(pendingMigration(scope,n.kind))return issue("MIGRATION",available(n.kind),"等待迁移","查看迁移");
    if(n.kind==="report"&&!n.after.length)
      return issue("NO_OUTPUT",tr("请将所有测试节点连接到汇总报告"),"缺少输入","查看连接");
    if(n.kind==="assertion" && (n.after.length!==1||!nodes.some(a=>a.id===n.after[0] && a.kind==="ui")))
      return issue("NO_UI_SOURCE",tr("请连接一个 UI 巡检输出"),"缺少输入","查看连接");
    const gap=available(n.kind);
    if(n.kind==="suite" && gap){
      if(!host.reviewProject)return issue("DESKTOP_ONLY",gap,"需要桌面端","查看说明");
      if(requiredSuite && requiredSuite!==suite?.id)return issue("PLAN_CHANGED",gap,"计划已变更","重新审查");
      if(!project)return issue("NO_PROJECT",gap,host.projectName?"待审查":"未选项目",host.projectName?"审查当前项目":"选择项目");
      if(!project.summary.checked && !project.document)return issue("NO_SUPPORTED_FILES",gap,"缺少测试","更换项目");
      return issue("NO_EXECUTABLE_TESTS",gap,"缺少测试",project.checks?.saved?"核对独立规则":"选择检查方式");
    }
    if(gap) return n.kind==="ui"?issue("NO_ACCESS",gap,"缺少权限","查看说明"):
      issue("NO_ASSET",gap,"缺少场景","查看说明");
    if (n.kind==="ui") {
      if(!n.sample&&!n.url)return issue("NO_URL",tr("请填写本机网址"),"缺少网址","填写网址");
      if(n.url)try{parseSteps([n])}catch{return issue("INVALID_URL",tr("请核对本机网址和资源路径"),"地址无效","检查网址")}
      if(paired&&!code.trim())return issue("PAIR",tr("请核对本机地址和配对码"),"未配对","填写配对码",true);
    }
    if(n.kind==="regression"||n.kind==="performance"){
      if(!host.replay||!assets?.some(a=>a.kind===n.kind&&a.id===n.ref))
        return issue("SELECT_ASSET",tr("选择固定回归"),"未选场景","选择场景");
      if(!build.trim()||!/^[a-f0-9]{40}$/i.test(commit))
        return issue("BUILD",tr("请在工作流属性中填写构建版本和完整提交哈希"),"缺少版本","填写构建版本",true);
    }
  }
  function problem(n:Step){return blocker(n)?.text||""}
  function resolveIssue(issue:Issue){
    inspect(false);setConfirm(false);
    if(issue.global) {workflowSettings();return}
    select(issue.id||"");notify({panel:"node"});
    if(issue.code==="NO_PROJECT")void inspectProject(!!host.projectName);
    if(issue.code==="NO_SUPPORTED_FILES")void inspectProject(false);
  }
  function preflight(target?: string) {
    const issues:Issue[]=[];
    const invalid=(text:string)=>issues.push({code:"PLAN",text,status:tr("待修正"),action:tr("返回画布")});
    let plan: Step[] = [];
    try {
      plan = executionPlan(nodes, target);
      if (plan.some(n => n.sample) && plan.filter(n=>n.kind!=="assertion").length !== 2)
        invalid(tr("样例只能单独运行"));
    } catch (e) {
      invalid(tr(e instanceof Error ? e.message : String(e)));
    }
    for (const n of plan.length ? plan : nodes) {
      const item=blocker(n);
      if(item) {
        const index=nodes.findIndex(step=>step.id===n.id);
        const label=nodes[index]?.alias?.trim() || title(n.kind);
        issues.push({...item,text:String(index+1).padStart(2,"0")+" · "+label+" · "+item.text});
      }
    }
    return {plan, issues};
  }
  function check(target?:string) {
    const {plan,issues} = preflight(target);
    if (issues.length) throw Error(issues.map(i=>i.text).join(" · "));
    return plan;
  }
  useEffect(()=>{
    if (mode!=="graph" || signal?.panel!=="node") return;
    const frame=requestAnimationFrame(()=>{
      const el=editor.current;
      const field=el?.querySelector<HTMLElement>(".flow-inspector [data-missing=true]");
      field?.focus({preventScroll:true});
      field?.scrollIntoView({block:"nearest"});
    });
    return ()=>cancelAnimationFrame(frame);
  },[mode,signal]);
  function workflowSettings() {
    select(""); notify({panel:"node"});
  }
  const overview=mode==="graph" && !active ? preflight() : undefined;
  const audit = review ? preflight(debug) : undefined;
  function prepare(target?: string) {
    debugNode(target);
    say("");
    setConfirm(false);
    inspect(true);
    requestAnimationFrame(() => {
      preview.current?.focus({preventScroll:true});
      preview.current?.scrollIntoView({block:"nearest"});
    });
  }
  function undispatched(p?: Proof) {
    // Older logs leave these slots empty. Preserve submitted and uncertain attempts.
    return !p || (p.state === "skipped" && p.undispatched === true && !p.id && !p.hash);
  }
  function recover(r: Log) {
    try {
      const plan = order(r.plan!);
      const safe = new Set<string>();
      for (const n of plan) {
        if (
          n.kind !== "report" &&
          undispatched(r.items[n.id]) &&
          n.after.every((id) => safe.has(id))
        )
          safe.add(n.id);
      }
      if (!safe.size)
        throw Error(tr("没有可安全恢复的独立步骤，请先核查原始报告。"));
      const remaining = plan.filter((n) => safe.has(n.id));
      const end = step("report", remaining.length);
      end.after = remaining.map((n) => n.id);
      open([...remaining, end]);
      if (r.taskId) identify(r.taskId);
      reference(r.goalRef || "");
      pinSuite(r.suiteId);
      resumedFrom(r.id);
      say(tr("仅恢复未派发且不依赖旧结果的步骤。请重新确认范围。"));
    } catch (e) {
      say(String(e));
    }
  }
  async function run() {
    if (!confirm || !review || working || jobs.has(scope)) return;
    inspect(false);
    const job = { id: crypto.randomUUID(), stopped: false };
    jobs.set(scope, job);
    window.dispatchEvent(new Event(changed));
    const authorized = () =>
      !job.stopped && (!host.sessionActive || host.sessionActive());
    busy(true);
    say("");
    try {
      const sorted = check(debug);
      const ownership=snapshot(owner,sorted,projectPath);
      const digest = await fingerprint({
        schema: 1,
        ...(ownership?{owner:ownership}:{}),
        scope,
        debug,
        nodes: sorted,
        suite: sorted.some((n) => n.kind === "suite") ? suite?.id : null,
        assets: sorted.map(
          (n) =>
            assets?.find((a) => a.id === n.ref && a.kind === n.kind)?.detail,
        ),
        build,
        commit,
      });
      const record: Log = {
        id: job.id,
        owner:ownership,taskName:name.trim()||sorted.filter(n=>n.kind!=="report").map(n=>title(n.kind)).join(" → "),
        retestOf:retest,build,commit,
        taskId,
        goalRef: goalRef || undefined,
        suiteId: sorted.some(n=>n.kind==="suite") ? suite?.id : undefined,
        versionId: originVersion && (originVersion.goalRef || "")===goalRef &&
          (!nodes.some(n=>n.kind==="suite") || originVersion.suiteId===suite?.id) &&
          JSON.stringify(planSummary(originVersion.nodes))===JSON.stringify(planSummary(nodes))
          ? originVersion.id : undefined,
        summary: await fingerprint(planSummary(sorted)),
        plan: sorted,
        debug,
        parent,
        digest,
        time: new Date().toISOString(),
        items: {},
        labels: Object.fromEntries(sorted.map((n) => [n.id, n.kind])),
      };
      const put = (id: string, p: Proof) => {
        record.items = { ...record.items, [id]: {...p,observedAt:new Date().toISOString()} };
        if(Object.keys(record.items).length===sorted.length&&Object.values(record.items).every(i=>i.state!=="running"))record.finished=new Date().toISOString();
        const all = [
          record,
          ...readStore<Log>(logKey).filter((l) => l.id !== record.id),
        ];
        localStorage.setItem(logKey, JSON.stringify(all));
        window.dispatchEvent(new Event(changed));
        records(all.filter(inProject));
        update({ ...record });
      };
      for (const n of sorted) {
        if (!authorized()) break;
        if (n.kind!=="assertion" && n.after.some((id) => record.items[id]?.state !== "done")) {
          put(n.id, {
            state: n.kind === "report" ? "review" : "skipped",
            note: tr("上游未完成或需复核"),
          });
          continue;
        }
        put(n.id, { state: "running", note: catalog[n.kind].driver });
        let result: Proof;
        try {
          if (pendingMigration(scope, n.kind)) throw Error(tr("旧版已停用此节点，请先确认迁移"));
          if (n.kind==="assertion") {
            result = assessUI(record.items[n.after[0]],n.minimum??0);
            if(result.detail) result.detail = result.detail.replace("findings",tr("发现问题"))
              .replace("verified",tr("已验证控件")).replace("gaps",tr("采集缺口"));
          }
          else if (n.kind === "report")
            result = {
              state: "done",
              note: tr("仅汇总已执行范围，不代表发布批准"),
            };
          else if (n.kind === "ui") {
            const input = {
              url: n.url,
              assets: n.sample ? [] : resourcePaths(n.resources),
              pages:n.sample ? [] : n.pages ?? [],
              toggles:n.sample ? [] : n.actions?.map(v=>JSON.parse(v)) ?? [],
              sample: n.sample,
              mobile: n.mobile,
              dark: n.dark,
              pixels: true,
            };
            const preview = await port!(
              { ...input, action: "preview" },
              code.trim(),
            );
            if (!authorized()) break;
            put(n.id, {
              state: "running",
              note: tr("已提交"),
              id: preview.ticket,
            });
            const r = await port!(
              {
                ...input,
                action: "run",
                ticket: preview.ticket,
                approved: preview.digest,
              },
              code.trim(),
            );
            if (r.report.run_id!==preview.ticket || r.report.plan_hash!==preview.digest ||
                r.report.sample!==n.sample) throw Error("UI evidence mismatch");
            const c = r.report.coverage;
            const images = r.report.runs.flatMap((group:TourRow)=>group.nodes.filter((x:TourRow)=>x.sha256)
              .map((x:TourRow)=>({key:x.key,sha256:x.sha256})));
            result = {
              state:
                r.report.status === "OBSERVED" && !n.sample ? "done" : "review",
              note: r.report.status,
              id: r.report.run_id,
              hash: r.sha,
              output:{type:"ui.v1", registered:c.registered, loaded:c.loaded, verified:c.verified,
                failed:c.failed, gaps:r.report.gaps.length, findings:r.report.findings.length,
                sample:n.sample, images, expected:input.toggles.length*(n.dark?2:1)*(n.mobile?2:1)},
              detail:
                tr("已验证控件") +
                " " +
                c.verified +
                "/" +
                c.discovered +
                " · " +
                tr("采集缺口") +
                " " +
                r.report.gaps.length,
            };
          } else if (n.kind === "suite") result = await suite!.run();
          else
            result = await host.replay!(
              assets!.find((a) => a.id === n.ref && a.kind === n.kind)!,
              build,
              commit,
              crypto.randomUUID(),
              (id) => put(n.id, { state: "running", note: tr("已提交"), id }),
            );
        } catch (e) {
          result = {
            state: "blocked",
            note: tr("请核对原运行和执行环境"),
            id: record.items[n.id]?.id,
          };
          say(String(e));
        }
        put(n.id, result);
        if (guided) {
          // Project proof IDs are local file paths. Share only the plan hash with the assistant.
          const reference = n.kind === "suite" ? result.hash : result.id;
          observe(o=>[...o,title(n.kind)+" · "+tr(status[result.state])+" · "+result.note+" · "+(reference??"—")]);
        }
      }
      if (job.stopped) {
        for (const n of sorted) {
          const prior = record.items[n.id];
          if (!prior || prior.state === "running")
            put(n.id, {
              ...(prior ? { id: prior.id } : { undispatched: true }),
              state: "skipped",
              note: tr("已停止派发后续步骤，已提交的任务仍可能运行。"),
            });
        }
      }
    } catch (e) {
      say(String(e));
    } finally {
      jobs.delete(scope);
      window.dispatchEvent(new Event(changed));
      busy(false);
      setConfirm(false);
      inspect(false);
    }
  }
  const displaySettings = (n: Step) => {
    if(n.kind==="suite" && projectTitle){
      const root=projectPath||"";
      return projectTitle+"\n"+(root.length>25 ? root.slice(0,3)+"…"+root.slice(-19):root);
    }
    if(n.kind==="ui") return (n.sample ? tr("离线故障样例") : n.url)+"\n"+
      [tr("桌面端"),n.mobile && tr("窄屏"),n.dark && tr("暗色")].filter(Boolean).join(" · ");
    if(n.kind==="assertion") return tr("发现问题")+" = 0\n"+tr("已验证控件")+" ≥ "+(n.minimum??0);
    return settings(n);
  };
  const settings = (n: Step) =>
    n.kind==="assertion" ? tr("问题数为零，至少验证交互次数")+" ≥ "+(n.minimum??0)
    : n.kind === "ui"
      ? (n.sample ? tr("离线故障样例") : n.url || tr("请填写本机网址")) +
        " · " +
        (n.mobile ? "Desktop + Mobile" : "Desktop") +
        " · " +
        (n.dark ? "Light + Dark" : "Light") +
        (n.sample ? "" : " " + [...resourcePaths(n.resources),...(n.pages??[])].join(" "))
      : n.kind === "suite"
        ? suite?.title
        : assets?.find((a) => a.id === n.ref)?.name;
  const pairing = paired && port && (
    <label>
      {tr("本机配对码")}
      <input
        type="password"
        data-missing={!code.trim()}
        autoComplete="off"
        value={code}
        onChange={(e) => {
          update(undefined);
          pair(e.target.value);
          setConfirm(false);
        }}
      />
    </label>
  );
  const ai = (
    <div className={guided&&mode==="start"?"wf-ai mission":"wf-ai"}>
      {guided&&mode==="start"&&<p>{tr("先核对目标。可以请 AI 起草，或直接选择检查方式。选择前不会打开目录、访问网站或发送需求。")}</p>}
      <label>
        <Sparkles size={17} /> {tr("今天想测什么？")}
        <textarea
          rows={2}
          maxLength={3000}
          placeholder={tr("例如，先运行项目测试，再检查手机和桌面布局")}
          value={prompt}
          onChange={(e) => {
            describe(e.target.value);
            respond("");
            setTarget(goalUrl(e.target.value));
            propose(null);
          }}
        />
      </label>
      {paired && (
        <small>
          {tr("使用本机执行器配置的兼容模型。团队模型请使用浏览器业务计划。")}
        </small>
      )}
      <div className="wf-bar">
        {pairing}
        <button
          className={button}
          disabled={!prompt.trim()}
          onClick={() => choose(!manual)}
        >
          {tr("手动选择步骤")}
        </button>
        <button
          className="button button-primary"
          disabled={!port || !prompt.trim() || (!!paired && !code.trim())}
          onClick={()=>void generate()}
        >
          <Sparkles size={16} />
          {tr(guided&&mode==="start"?"请 AI 起草计划":"AI 生成工作流")}
        </button>
        {!guided&&<button className={button} onClick={host.intent}>
          {tr("浏览器业务计划")}
        </button>}
      </div>
      {guided&&mode==="start"&&<>
        <div className="wf-bar mission-tools">
          <button className={button} onClick={()=>startNode("ui")}>{tr("检查网站")}</button>
          <button className={button} onClick={()=>startNode("suite")}>{tr("代码审查")}</button>
        </div>
        {observations.length>0&&<div className="mission-results" role="status">{observations.slice(-5).map((s,i)=><p key={i}>{s}</p>)}</div>}
        {(turns.length>1||observations.length>5)&&<details><summary>{tr("会话记录")} · {turns.length+observations.length}</summary>
        {[...turns.slice(0,-1),...observations.slice(0,-5)].map((s,i)=><p key={i}>{s}</p>)}</details>}
        {!draft?.questions?.length&&<div className="wf-bar">
          <input aria-label={tr("继续补充")} placeholder={tr("继续补充")} value={follow} onChange={e=>followUp(e.target.value)} maxLength={Math.max(0,2999-prompt.length)}/>
          <button className={button} disabled={!follow.trim()} onClick={()=>{
            const next=prompt+"\n"+follow.trim();describe(next);followUp("");setTarget(goalUrl(next)||target);propose(null);respond("");
          }}>{tr("补充到需求")}</button>
        </div>}
      </>}
      {manual&&<div className="wf-box manual-steps">
        <p>{tr("按执行顺序添加步骤，缺少条件时可先保存草案。")}</p>
        <div className="wf-bar">
        {(["ui","suite","performance","regression"] as Kind[]).map(k=><button key={k} className={button}
          disabled={(draft?.steps.length??0)>=8}
          onClick={()=>propose({steps:[...(draft?.steps??[]),k],reason:tr("手动选择步骤"),gaps:[]})}>
          + {title(k)}</button>)}
          <button className={button} onClick={()=>propose(null)}>{tr("清空步骤")}</button>
        </div>
      </div>}
      {draft && (
        <div className="wf-box">
          <p>{draft.reason}</p>
          {!!draft.questions?.length && (
            <section>
              <strong>{tr("补充需求后重新规划")}</strong>
              <ol>
                {draft.questions.map((q, i) => (
                  <li key={i}>{q}</li>
                ))}
              </ol>
              <textarea
                aria-label={tr("补充需求")}
                value={answer}
                maxLength={Math.max(0, 2999 - prompt.length)}
                placeholder={tr(
                  "只填写脱敏的验收条件，不要输入账号、密钥或私有地址。",
                )}
                onChange={(e) => respond(e.target.value)}
              />
              <button
                className={button}
                disabled={!answer.trim()}
                onClick={() => {
                  const revised=prompt+"\n"+answer.trim();
                  describe(revised);
                  setTarget(goalUrl(revised)||target);
                  respond("");
                  propose(null);
                  say(tr("已补充到需求，请核对文字后再点击 AI 生成工作流。"));
                }}
              >
                {tr("补充到需求")}
              </button>
            </section>
          )}
          {draft.steps.includes("ui") && (
            <label>
              {tr("要检查哪个本机页面？地址仅填入草案，不发送给模型。")}
              <input
                type="url"
                placeholder="http://127.0.0.1:3000/"
                value={target}
                onChange={(e) => setTarget(e.target.value)}
              />
            </label>
          )}
          {draft.steps.includes("performance") && (
            <p>
              {tr(
                "要模拟多少人？允许的并发上限、时长、延迟和失败率目标是什么？请选择已审批且条件一致的回归。",
              )}
            </p>
          )}
          {draft.steps.includes("suite") && !suite && !host.reviewProject && (
            <button
              className={button}
              onClick={() => host.navigate("projects")}
            >
              {tr("打开项目")}
            </button>
          )}
          <p>{tr("未支持的目标需要另外验证。草案不包含执行授权。")}</p>
          {[...new Set([...draft.gaps,...draft.steps.map(available).filter(Boolean)])].map((g, i) => (
            <p key={i}>⚠ {g}</p>
          ))}
          {mode === "graph" && (
            <s>{nodes.map((n) => title(n.kind)).join(" → ")}</s>
          )}
          {draft.nodes ? (
            <ol>
              {draft.nodes.map((s, i) => (
                <li key={i}>
                  {title(draft.steps[i])} · {tr("上游依赖")}{" "}
                  {s.after.map((v) => v + 1).join(", ") || "—"}{" "}
                  {s.mobile && tr("追加窄屏")} {s.dark && tr("追加暗色")}
                </li>
              ))}
            </ol>
          ) : (
            <p>{[...draft.steps, "report" as const].map(title).join(" → ")}</p>
          )}
          <p>{tr("核对节点依赖、范围与授权。已有视口检查会保留。")}</p>
          <button
            className={button}
            onClick={() => {
              if(mode==="graph" && nodes.some(n=>n.kind==="assertion")){
                say(tr("当前工作流含验收断言，请另建草案，避免覆盖验收条件。"));
                return;
              }
              const next = chain(draft.steps, mode === "graph" ? nodes : []);
              if (target.trim() && mode !== "graph") {
                const first = next.find((n) => n.kind === "ui");
                if (first) {
                  if (
                    !/^http:\/\/127\.0\.0\.1(:\d{1,5})?(\/[a-zA-Z0-9._\/-]*)?$/.test(
                      target.trim(),
                    )
                  ) {
                    say(tr("请核对本机地址和配对码"));
                    return;
                  }
                  first.url = target.trim();
                  first.sample = false;
                  first.resources = "";
                  first.actions=undefined; first.pages=undefined;
                }
              }
              if (draft.nodes) {
                draft.nodes.forEach((s, i) => {
                  next[i].after = s.after.map((v) => next[v].id);
                  next[i].mobile ||= !!s.mobile;
                  next[i].dark ||= !!s.dark;
                });
                next[next.length - 1].after = next
                  .slice(0, -1)
                  .filter(
                    (n) =>
                      !next
                        .slice(0, -1)
                        .some((other) => other.after.includes(n.id)),
                  )
                  .map((n) => n.id);
                order(next);
              }
              if (mode === "graph") {
                edit(next);
                select(next[0].id); notify({panel:"node"});
              } else open(next);
            }}
          >
            {tr("采用草案")}
          </button>
        </div>
      )}
    </div>
  );
  const evidence = (r: Log) => {
    const entries = Object.values(r.items);
    const verdicts = entries.filter(p=>p.verdict);
    const complete = entries.filter(p=>p.state!=="running").length;
    const count = r.plan?.length ?? Object.keys(r.labels).length;
    const issue = entries.some(p=>p.state==="blocked" || p.state==="review" || p.state==="skipped");
    return (
    <div className="wf-box">
      <div className="flow-summary">
        <strong>{r.debug ? tr("局部结果不能替代完整回归。") : tr("工作流")}</strong>
        <span aria-live="polite">{complete}/{count} · {complete!==count ? tr("尚未完成") : issue ? tr("待复核") : tr("已完成")}</span>
        {verdicts.length>0 && <small className="flow-verdict">
          {tr("UI 验收断言")} · {verdicts.map((v,i)=><b key={i} data-result={v.verdict}>{v.verdict} </b>)}
        </small>}
        <progress aria-label={tr("执行进度")} value={complete} max={count||1}/>
        <small>{tr("未执行")} {Math.max(0,count-entries.length)+entries.filter(p=>p.state==="skipped").length} · {tr("证据不足")} {entries.filter(p=>p.verdict==="INCONCLUSIVE").length}</small>
        <small>{tr("待复核")} {entries.filter(p=>p.state==="review").length} · {tr("受阻")} {entries.filter(p=>p.state==="blocked").length}</small>
      </div>
      <details className="flow-trace">
        <summary>{tr("运行编号与计划指纹")} · {r.id.slice(0,8)}</summary>
        <code>{r.id} · SHA256 {r.digest}</code>
        {r.goalRef && <p>{tr("需求编号")} · {r.goalRef}</p>}
        {r.taskId && <p>{tr("测试任务")} · {r.taskId} · {r.versionId || tr("运行快照")}</p>}
        {r.summary && <small>{tr("步骤摘要")} · SHA256 {r.summary}</small>}
      </details>
      {Object.entries(r.items).map(([id, item]) => (
        <div className="wf-result" data-state={item.state} key={id}>
          <strong>
            {title(r.labels[id] as Kind)} · {tr(status[item.state])}
          </strong>{" "}
          {item.note}
          {item.detail && <div className="flow-result-detail">{item.detail}</div>}
          {item.output && <details><summary>UI · {tr("截图索引")} · {item.output.images.length}</summary>
            {item.output.images.map(im=><p key={im.key}><code>{im.key} · {im.sha256}</code></p>)}
          </details>}
          {item.id && (
            <div>
              <code>
                {item.id} {item.hash}
              </code>
            </div>
          )}
        </div>
      ))}
      <small>
        {tr(
          "本机索引仅供定位，结论以原始报告为准。离开后运行中状态需另行核对。",
        )}
      </small>
      <button className={button} onClick={() => {
        const row=index.rows.find(v=>v.id===r.id);
        if(row)index.open(row,"evidence");else host.navigate("reports")
      }}>
        {tr("测试报告")} <ArrowRight size={14} />
      </button>
    </div>
  ); };
  return (
    <section ref={editor} className="test-start wf" data-mode={mode}>
      <header>
        <div>
          <small>TESTOS / {mode === "graph" ? "WORKFLOW" : "START"}</small>
          <h1>{tr(guided&&mode==="start"?"测试会话":"新建测试")}</h1>
        </div>
        {mode !== "start" && (
          <button
            className={button}
            disabled={working||inspecting}
            onClick={() => {
              show(mode==="ui"?"graph":"start");
              say("");
              if(!guided && mode!=="ui"){propose(null);pair("");}
            }}
          >
            {tr(mode==="ui"?"返回工作流":"返回测试方式")}
          </button>
        )}
      </header>
      {mode==="start"&&<div className="px-context"><Boxes size={16}/>{owner?owner.name:tr("临时测试 · 可在项目页归档")}
        {!owner&&<button type="button" onClick={()=>index.activate("",{page:"spaces"})}>{tr("管理项目")} →</button>}</div>}
      {message && (
        <p role="status" className="notice">
          {message}
          {mode === "graph" && (
            <button aria-label={tr("关闭")} onClick={() => say("")}>
              <X size={14} />
            </button>
          )}
        </p>
      )}
      {mode === "ui" && port && active?.kind==="ui" && !pendingMigration(scope,"ui") ? (
        <UiStudio port={port} paired={paired} goal={guided?prompt:""} pairingCode={code}
          trackBusy={inspectingNow} initialUrl={active.url} initialViews={active}
          back={()=>show("graph")} teamTarget={host.teamTarget}
          onEvidence={s=>observe(o=>[...o,"UI · "+s])} />
      ) : (
        <fieldset disabled={working}>
          {port && !(guided&&mode==="start") && (
            <details
              ref={panel}
              className="wf-box flow-background"
              open={background ? true : undefined}
            >
              <summary>{tr("后台巡检与接管")}</summary>
              <p>
                {tr(
                  "可关闭界面。换机需配置同一受信共享目录，凭证仅交给获授权的操作人。",
                )}
              </p>
              {paired && (
                <small>TESTOS_FLOW_BACKGROUND=1 · TESTOS_FLOW_HOME</small>
              )}
              {paired && mode === "start" && pairing}
              <div className="wf-bar">
                <label>
                  {tr("任务凭证")}
                  <input
                    value={receipt}
                    autoComplete="off"
                    onChange={(e) => {
                      setReceipt(e.target.value);
                      setBackground(undefined);
                      setDetail("");
                    }}
                  />
                </label>
                <button
                  className={button}
                  disabled={!receipt.trim()}
                  onClick={() => job("job_status")}
                >
                  {tr("查询后台任务")}
                </button>
              </div>
              {background && (
                <>
                  <strong>
                    {background.status} · {background.results.length}/
                    {background.total}
                  </strong>
                  {background.steps.map((s: TourRow, i: number) => (
                    <p key={i}>
                      {i + 1} ·{" "}
                      {s.suite
                        ? title("suite") + " " + s.suite.slice(0, 10)
                        : [
                            s.url,
                            s.mobile ? "Desktop + Mobile" : "Desktop",
                            s.dark ? "Light + Dark" : "Light",
                          ].join(" · ")}{" "}
                      · {background.results[i]?.status || "—"}
                      {background.results[i]?.sha && (
                        <button
                          className={button}
                          onClick={() =>
                            job("job_report", background.results[i].ticket)
                          }
                        >
                          {tr("查看检查结果")}
                        </button>
                      )}
                    </p>
                  ))}
                  <small style={{ overflowWrap: "anywhere" }}>
                    {background.key.startsWith("local-")
                      ? tr("包含项目代码，仅可在原桌面项目中恢复。")
                      : background.location + "/reports"}
                  </small>
                  {["READY", "RUNNING"].includes(background.status) && (
                    <button className={button} onClick={() => job("job_pause")}>
                      {tr("暂停后续步骤")}
                    </button>
                  )}
                  {background.status === "PAUSING" && (
                    <button
                      className={button}
                      onClick={() => job("job_abandon")}
                    >
                      {tr("确认原进程已中断")}
                    </button>
                  )}
                  {background.status === "PAUSED" && (
                    <button
                      className={button}
                      onClick={() => job("job_resume")}
                    >
                      {tr("在本机接管并继续")}
                    </button>
                  )}
                  {detail && (
                    <section className="wf-box">
                      <strong>
                        {tr("检查发现与缺口")} · {detail.gate || detail.status}
                      </strong>
                      {detail.coverage && (
                        <p>
                          {tr("加载页面")} {detail.coverage.loaded}/
                          {detail.coverage.registered} · {tr("已验证控件")}{" "}
                          {detail.coverage.verified}/
                          {detail.coverage.discovered}
                        </p>
                      )}
                      {detail.coverage && !detail.coverage.operated && (
                        <p>
                          {tr("本次只检查页面和布局，没有点击控件或验证业务。")}
                        </p>
                      )}
                      {detail.gaps?.some(
                        (g: TourRow) => g.reason === "blocked_origin",
                      ) && (
                        <p role="alert">
                          {tr(
                            "浏览器拦截了范围外请求。请核对站点依赖与本机响应是否被改写，不能据此判定业务失败。",
                          )}
                        </p>
                      )}
                      {detail.cases?.map((c: TourRow, i: number) => (
                        <div
                          className="wf-result"
                          data-state={c.status}
                          key={i}
                        >
                          <strong>
                            {c.test} · {c.status}
                          </strong>
                          <span>
                            {c.runs
                              .map(
                                (r: TourRow) =>
                                  r.status +
                                  (r.tests == null ? "" : " (" + r.tests + ")"),
                              )
                              .join(" / ")}
                          </span>
                          {Array.from(
                            new Set<string>(
                              c.runs
                                .map((r: TourRow) => r.reason)
                                .filter(Boolean),
                            ),
                          ).map((reason) => (
                            <p key={reason}>{reason}</p>
                          ))}
                        </div>
                      ))}
                      <details>
                        <summary>{tr("查看检查明细")}</summary>
                        <pre
                          style={{
                            whiteSpace: "pre-wrap",
                            overflowWrap: "anywhere",
                          }}
                        >
                          {JSON.stringify(detail, null, 2)}
                        </pre>
                      </details>
                    </section>
                  )}
                </>
              )}
            </details>
          )}
          {mode === "start" ? (
            <>
              {ai}
              {!guided && <><div className="wf-bar">
                <h2>{tr("从模板开始")}</h2>
                <button
                  className={button}
                  onClick={() => host.navigate("drivers")}
                >
                  <Boxes size={16} />
                  {tr("驱动中心")}
                </button>
              </div>
              <div className="wf-grid">
                {kinds
                  .filter((k) => k !== "report" && k!=="assertion")
                  .map((k) => {
                    const Icon = icons[k];
                    return (
                      <button
                        key={k}
                        className="wf-tile"
                        onClick={() => {
                          say("");
                          propose(null);
                          startNode(k);
                        }}
                      >
                        <span>
                          <Icon size={22} />
                          {catalog[k].driver}
                        </span>
                        <strong>{title(k)}</strong>
                        <small>{available(k) || tr(catalog[k].detail)}</small>
                      </button>
                    );
                  })}
                <button
                  className="wf-tile wf-special"
                  onClick={() => startNode("ui")}
                >
                  <span>
                    <Workflow size={22} /> WORKFLOW
                  </span>
                  <strong>{tr("自定义工作流")}</strong>
                  <small>{tr("拖拽节点，连接依赖并设置参数")}</small>
                </button>
              </div>
              <div className="wf-bar">
                <h2>{tr("我的工作流")}</h2>
                <label>
                  {tr("导入模板")}{" "}
                  <input
                    type="file"
                    accept=".json"
                    onChange={(e) => void importFile(e.target.files?.[0])}
                  />
                </label>
                <small>{tr("仅保存在本机当前空间")}</small>
              </div>
              {!versions.length && (
                <p>{tr("保存工作流后，可在这里重新打开任一版本。")}</p>
              )}
              {versions.map((v) => (
                <button
                  className="wf-row"
                  key={v.id}
                  onClick={() => open(v.nodes, v.name, v)}
                >
                  <strong>{v.name}</strong> {v.goalRef && <small>{v.goalRef}</small>}{" "}
                  {v.nodes.map((n) => title(n.kind)).join(" → ")} ·{" "}
                  {new Date(v.date).toLocaleString()} · {v.id.slice(0, 8)}
                </button>
              ))}
              <h2>{tr("工作流运行记录")}</h2>
              {activeJob && (
                <p role="status">
                  {tr("后台执行中")} · {activeJob}
                </p>
              )}
              {logs.map((r) => (
                <details key={r.id}>
                  <summary>
                    {new Date(r.time).toLocaleString()} · {r.id.slice(0, 8)}
                  </summary>
                  {evidence(r)}
                  {r.parent && (
                    <p>
                      {tr("恢复来源")} · {r.parent}
                    </p>
                  )}
                  {r.plan &&
                    !activeJob &&
                    r.plan.some(n => n.kind !== "report" && !n.after.length && undispatched(r.items[n.id])) && (
                      <button className={button} onClick={() => recover(r)}>
                        {tr("恢复未执行步骤")}
                      </button>
                    )}
                </details>
              ))}
              </>}
            </>
          ) : (
            <>
              <div className="wf-bar wf-actions">
                <input
                  maxLength={80}
                  aria-label={tr("工作流名称")}
                  placeholder={tr("工作流名称")}
                  value={name}
                  onChange={(e) => rename(e.target.value)}
                />
                <button className={button} onClick={exportFile}>
                  {tr("导出模板")}
                </button>
                <button className={button} onClick={save}>
                  {tr("保存新版本")}
                </button>
                <button
                  className={button}
                  disabled={!past.length}
                  onClick={() => {
                    future([...redo, nodes]);
                    edit(past[past.length - 1], false);
                    history(past.slice(0, -1));
                  }}
                >
                  <Undo2 size={16} />
                  {tr("撤销")}
                </button>
                <button
                  className={button}
                  disabled={!redo.length}
                  onClick={() => {
                    history([...past, nodes]);
                    edit(redo[redo.length - 1], false);
                    future(redo.slice(0, -1));
                  }}
                >
                  {tr("重做")}
                </button>
                <button
                  className="button button-primary"
                  disabled={working}
                  onClick={() => prepare()}
                >
                  <Play size={16} />
                  {tr("预览并执行")}
                </button>
              </div>
              {lastVersion && (
                <details className="flow-version">
                  <summary>
                    {tr("对比版本")} {lastVersion.id.slice(0, 8)} ·{" "}
                    {diff().length}
                  </summary>
                  {diff().map((s, i) => (
                    <p key={i}>{s}</p>
                  ))}
                  <small>
                    {tr("仅对比节点、参数及依赖。坐标变动不计入差异。")}
                  </small>
                </details>
              )}
              <WorkflowCanvas
                nodes={nodes}
                active={active}
                problem={problem}
                nodeHint={n=>n.kind==="suite"?projectPath:undefined}
                nodeStatus={n=>blocker(n)?.status || (n.kind==="suite" && suite?.method ?
                  tr(({syntax:"仅语法",saved:"独立规则",examples:"补充样本",document:"文档示例"})[suite.method]):tr("已配置"))}
                recent={recent}
                wire={wire}
                working={working}
                select={select}
                link={link}
                connect={connect}
                add={add}
                edit={edit}
                settings={displaySettings}
                icon={(k) => {
                  const Icon = icons[k];
                  return <Icon size={16} />;
                }}
                signal={signal}
                total={log?.plan?.length ?? nodes.length}
                states={log?.items}
                status={(item) => item.verdict ?? tr(status[item.state])}
                ai={ai}
                results={log && evidence(log)}
                versions={versions}
                insert={insert}
                error={say}
                inspector={(close,showLog)=>active ?
                  <NodeInspector key={active.id} node={active} nodes={nodes} signal={signal}
                    icon={(()=>{const Icon=icons[active.kind];return <Icon size={19}/>})()}
                    proof={log?.items[active.id]} time={log?.time} partial={!!log?.debug}
                    issue={pendingMigration(scope,active.kind)||active.kind==="assertion"||active.kind==="suite" ? "" : problem(active)}
                    status={item=>item.verdict??tr(status[item.state])}
                    rename={alias=>change(active.id,{alias})}
                    close={close} settings={workflowSettings} ask={planning?.open} log={showLog}
                    disconnect={id=>change(active.id,{after:active.after.filter(x=>x!==id)})}
                    remove={()=>{
                      if (catalog[active.kind].protected) return;
                      edit(nodes.filter(n=>n!==active).map(n=>({...n,after:n.after.filter(id=>id!==active.id)})));
                      select("");
                    }}
                    debug={()=>prepare(active.id)}>
                        {pendingMigration(scope,active.kind) ? (
                          <section role="alert">
                            <p>{tr("旧版已停用此节点，请先确认迁移")}</p>
                            <button className={button} onClick={()=>{
                              if(!window.confirm(title(active.kind)+" · "+tr("清除此设备上该类型的旧停用标记？所有相关计划仍需单独确认执行。"))) return;
                              try {
                                clearLegacyStop(scope,active.kind);
                                refreshMigration(v=>v+1); inspect(false); setConfirm(false);
                              } catch(e){ say(String(e)); }
                            }}>{tr("确认迁移")}</button>
                          </section>
                        ) : active.kind==="suite" ? (
                          <div className="wf-project-review">
                            {folders.length>0&&<label>{tr("工程目录")}<select value={folders.find(t=>t.value===projectPath)?.id||""} onChange={e=>{
                              const t=folders.find(t=>t.id===e.target.value);if(t)void inspectProject(false,false,t.value)
                            }}><option value="">{tr("选择工程目录")}</option>
                              {folders.map(t=><option key={t.id} value={t.id}>{t.name} · {t.environment}</option>)}</select></label>}
                            {requiredSuite && requiredSuite!==suite?.id && <p role="alert">{tr("项目计划已变化，请重新审查项目。")}</p>}
                            {project?<ProjectMethods key={project.summary.audit} project={project} plan={suite} choose={chooseMethod}
                              busy={busy} refresh={()=>inspectProject(false,true)} replace={()=>inspectProject(false)} prepare={()=>prepare()}/>:
                              host.reviewProject ? <>
                                {host.projectName && <><strong>{host.projectName}</strong><code>{host.projectRoot}</code>
                                  <button className={button} onClick={()=>inspectProject(true)}>{tr("审查当前项目")} · {host.projectName}</button></>}
                                <button data-missing={!host.suite} className={button} onClick={()=>inspectProject(false)}>{tr("选择项目并审查")}</button>
                                <small>{tr("项目审查将读取所选目录、检查 Python 和 JSON 语法、识别测试缺口。不会自动运行项目代码。")}</small>
                              </>:<p>{tr("本地代码审查需使用桌面端。")}</p>}
                            {nodes.filter(n=>n.kind==="suite").length>1&&<small>{tr("本工作流的代码节点共用同一项目和检查方式。")}</small>}
                          </div>
                        ) : null}
                        {((paired && active.kind==="ui") || active.kind==="performance" || active.kind==="regression") &&
                          <button className="node-settings-link" onClick={workflowSettings}><Settings2 size={14}/>
                            {tr(active.kind==="ui"?"执行器配对":"构建版本")} · {tr("工作流属性")}
                          </button>}
                        {active.kind === "ui" && (
                          <>
                            {!!sites.length&&!active.sample&&<label>{tr("测试对象")}<select value={sites.find(t=>t.value===active.url)?.id||""} onChange={e=>{
                              const target=sites.find(t=>t.id===e.target.value);
                              if(target&&localURL(target.value))change(active.id,{url:target.value,actions:[],pages:[],resources:""});
                            }}><option value="">{tr("自定义地址")}</option>
                            {sites.map(t=><option disabled={!localURL(t.value)} value={t.id} key={t.id}>{t.name} · {t.environment}{localURL(t.value)?"":" · "+tr("仅限本机")}</option>)}</select></label>}
                            <label className="node-target">
                              {tr("入口网址")}
                              <input
                                required={!active.sample}
                                aria-invalid={!active.sample && !!active.url && problem(active)===tr("请核对本机网址和资源路径")}
                                type="url"
                                data-missing={!active.sample && (!active.url || problem(active)===tr("请核对本机网址和资源路径"))}
                                value={active.url}
                                disabled={active.sample}
                                placeholder="http://127.0.0.1:3001/"
                                onChange={(e) =>
                                  change(active.id, {
                                    url: e.target.value, pages:undefined, actions:undefined,
                                    resources: "",
                                  })
                                }
                              />
                            </label>
                            {!active.sample && port && (
                              <button
                                className={button}
                                disabled={
                                  !active.url ||
                                  !!available("ui") ||
                                  (!!paired && !code.trim())
                                }
                                onClick={() => discoverResources(active)}
                              >
                                {tr("发现页面与控件")}
                              </button>
                            )}
                            {!active.sample && <ScopePicker node={active}
                              offer={offer?.id===active.id && offer.url===active.url ? offer : undefined}
                              change={patch=>change(active.id,patch)} />}
                            <div className="node-switches">{catalog.ui.switches.map(
                              ({key:k,label}) => (
                                <label key={k}>
                                  <input
                                    type="checkbox"
                                    checked={active[k]}
                                    onChange={(e) =>
                                      change(active.id, {
                                        [k]: e.target.checked,
                                      })
                                    }
                                  />{" "}
                                  {tr(
                                    label,
                                  )}
                                </label>
                              ),
                            )}</div>
                            <small>
                              {tr(
                                "仅访问确认的页面和资源，只尝试勾选的交互。离线样例使用内置交互。",
                              )}
                            </small>
                            <button className={button} disabled={nodes.length>=24} onClick={()=>{add("assertion",undefined,active.id);}}>
                              <ShieldCheck size={15}/>{tr("添加验收断言")}
                            </button>
                            {!active.sample && (
                              <details className="node-advanced"><summary>{tr("资源路径")}</summary><label>
                                {tr("允许加载的本机资源路径（每行一个）")}
                                <textarea
                                  rows={3}
                                  value={active.resources || ""}
                                  placeholder={"/app.js\n/styles.css"}
                                  onChange={(e) =>
                                    change(active.id, {
                                      resources: e.target.value,
                                    })
                                  }
                                />
                              </label></details>
                            )}
                            {port && !available("ui") && !active.sample && (
                              <details>
                                <summary>{tr("详细巡检工具")}</summary>
                                <small>{tr("独立调试，不计入工作流验收。")}</small>
                                <button className={button} onClick={()=>{setConfirm(false);inspect(false);show("ui")}}>{tr("打开详细巡检")}</button>
                              </details>
                            )}
                          </>
                        )}
                        {active.kind==="assertion" && <>
                          <label>{tr(catalog.assertion.minimum.label)}
                            <input type="number" min={catalog.assertion.minimum.min} max={catalog.assertion.minimum.max} value={active.minimum??0}
                              onChange={e=>{const minimum=e.target.valueAsNumber;
                                if(Number.isInteger(minimum)&&minimum>=catalog.assertion.minimum.min&&minimum<=catalog.assertion.minimum.max) change(active.id,{minimum});
                              }}/>
                          </label>
                          <small>{problem(active)||tr("缺少证据不通过，局部结果不批准发布。")}</small>
                        </>}
                        {active.kind === "suite" && !project && (
                          <p>
                            <strong>{suite?.title}</strong>
                            {suite?.detail && (
                              <span className="wf-cases">{suite.detail}</span>
                            )}
                          </p>
                        )}
                        {(active.kind === "performance" ||
                          active.kind === "regression") && (
                          <>
                            <select
                              aria-label={tr("选择固定回归")} data-missing={!active.ref} value={active.ref}
                              onChange={(e) =>
                                change(active.id, { ref: e.target.value })
                              }
                            >
                              <option value="">{tr("选择固定回归")}</option>
                              {assets
                                ?.filter((a) => a.kind === active.kind)
                                .map((a) => (
                                  <option value={a.id} key={a.id}>
                                    {a.name}
                                  </option>
                                ))}
                            </select>
                            <ScenarioDetails asset={assets?.find(a=>a.id===active.ref && a.kind===active.kind)}/>
                          </>
                        )}
                        {active.kind==="report" && <p>{tr(catalog.report.detail)} · {tr(catalog.report.output)}</p>}
                  </NodeInspector> :
                  <>
                    <header className="node-header"><Settings2 size={19}/><div><strong>{tr("工作流属性")}</strong><small>{tr("适用于整个计划")}</small></div>
                      <button aria-label={tr("收起属性")} onClick={close}><X size={16}/></button>
                    </header>
                    <div className="node-scroll">
                      <label>{tr("工作流名称")}<input value={name} maxLength={80} onChange={e=>rename(e.target.value)}/></label>
                        <details>
                          <summary>{tr("任务目标")} · {goalRef || tr("需求编号")}</summary>
                          <label>{tr("需求编号")}
                            <input maxLength={64} placeholder="REQ-1024" value={goalRef}
                              onChange={e=>{
                                const value=e.target.value;
                                if (/^[A-Za-z0-9_.-]*$/.test(value)) {
                                  reference(value); update(undefined); setConfirm(false); inspect(false);
                                }
                              }}/>
                          </label>
                          <small>{tr("仅保存非敏感编号，不代表验收批准。")}</small>
                        </details>
                    {paired && nodes.some((n) => n.kind === "ui") && pairing}
                    {nodes.some(
                      (n) =>
                        n.kind === "performance" || n.kind === "regression",
                    ) && (
                      <div className="node-version">
                        <label>
                          {tr("构建版本")}
                          <input
                            value={build} data-missing={!build.trim()}
                            onChange={(e) => {
                              setBuild(e.target.value); update(undefined); setConfirm(false);
                              inspect(false);
                            }}
                          />
                        </label>
                        <label>
                          Commit SHA
                          <input
                            value={commit} data-missing={!/^[a-f0-9]{40}$/i.test(commit)}
                            onChange={(e) => {
                              setCommit(e.target.value); update(undefined); setConfirm(false);
                              inspect(false);
                            }}
                          />
                        </label>
                      </div>
                    )}

                      <h3>{tr("工作流预检")}</h3>
                      <small>{tr("已配置")} · {nodes.filter(n=>!problem(n)).length} / {nodes.length}</small>
                      {overview?.issues.map((issue,i)=><button key={i} className="node-issue"
                        onClick={()=>resolveIssue(issue)}>{issue.text} · {issue.action} →</button>)}
                    </div>
                    <footer className="node-footer"><small>{tr("步骤")} · {nodes.length}</small>
                      <button className="button button-secondary" onClick={()=>prepare()}><Play size={15}/>{tr("工作流预检")}</button>
                    </footer>
                  </>
                }
              />
              {review && audit && (
                <div
                  ref={preview}
                  onKeyDown={(e) => {
                    if (e.key === "Escape") {
                      inspect(false);
                      setConfirm(false);
                    }
                  }}
                  tabIndex={-1}
                  className="wf-box wf-review"
                >
                  <header>
                    <h3>{audit.issues.length?tr("暂时无法执行")+" · "+audit.issues.length+" "+tr("项需解决"):tr("确认执行范围")}{goalRef && " · "+goalRef}</h3>
                    <button
                      className={button}
                      aria-label={tr("关闭")}
                      onClick={() => {
                        inspect(false);
                        setConfirm(false);
                      }}
                    >
                      <X size={16} />
                    </button>
                  </header>
                  <div className="flow-audit" role="status" data-blocked={!!audit.issues.length}>
                    <strong>{debug ? tr("局部调试 · 重新执行所选节点及全部上游") : tr("工作流预检")}</strong>
                    {!audit.issues.length && <p>{tr("配置检查通过")+" · "+audit.plan.length+" "+tr("步骤")}</p>}
                    {debug && <small>{tr("局部结果不能替代完整回归。")}</small>}
                    {audit.issues.map((issue,i)=><button key={i} className="audit-action" data-code={issue.code}
                      onClick={()=>resolveIssue(issue)}>
                      <span><strong>{issue.status}</strong>{issue.text}</span><b>{issue.action} →</b>
                    </button>)}
                  </div>
                  {!audit.issues.length && <>
                  <small>{tr("所属项目")} · {owner?.name||tr("未归档")} {owner?.id.slice(0,8)}</small>
                  {snapshot(owner,audit.plan,projectPath)?.targets.map(t=><p key={t.id}>{t.name} · {t.environment} · {t.value}</p>)}
                  {audit.plan.map((n) => (
                    <p key={n.id}>
                      <strong>{title(n.kind)} · {catalog[n.kind].driver}</strong>
                      {settings(n) && <> · {settings(n)}</>}{" "}
                      {n.kind==="ui" && !n.sample && !!n.actions?.length &&
                        <small>{tr("入口交互")} · {n.actions.map(v=>{const t=JSON.parse(v);return t.test_id+(t.dialog_id?" → "+t.dialog_id:"")}).join(", ")}</small>}
                      {n.kind === "suite" ? (
                        <span className="wf-cases">{[projectPath,suite?.detail].filter(Boolean).join("\n")}</span>
                      ) : (
                        assets?.find((a) => a.id === n.ref)?.detail
                      )}
                    </p>
                  ))}
                  <label>
                    <input
                      type="checkbox"
                      checked={confirm}
                      onChange={(e) => setConfirm(e.target.checked)}
                    />
                    {suite?.method && suite.method!=="document" &&
                    audit.plan.some(n=>n.kind==="suite") && audit.plan.every(n=>n.kind==="suite"||n.kind==="report")
                      ? tr("已核对检查范围，允许只读分析并在本机保存结果。不会运行项目代码。")
                      : tr("已确认授权、代码执行、截图、负载与数据影响。可切换页面，请保持当前应用打开。")}
                  </label>
                  <button
                    className="button button-primary"
                    disabled={!confirm || !!activeJob}
                    onClick={run}
                  >
                    {tr("运行工作流")}
                  </button>
                  {!project && !debug && !nodes.some(n=>n.pages?.length || n.actions?.length) && port &&
                    nodes.every(
                      (n) =>
                        n.kind === "report" ||
                        (n.kind === "ui" && !n.sample) ||
                        (n.kind === "suite" && !!suite && !paired),
                    ) && (
                      <button
                        className={button}
                        disabled={!confirm || !!activeJob}
                        onClick={() => job("job_submit")}
                      >
                        {nodes.some((n) => n.kind === "suite")
                          ? tr("提交本机后台测试（仅当前项目）")
                          : tr("提交后台巡检（可关闭界面）")}
                      </button>
                    )}
                  </>}
                </div>
              )}
            </>
          )}
        </fieldset>
      )}
      {activeJob && (
        <button
          className={button}
          onClick={() => {
            const job = jobs.get(scope);
            if (job) job.stopped = true;
            say(tr("已停止派发后续步骤，已提交的任务仍可能运行。"));
          }}
        >
          {tr("停止后续步骤")}
        </button>
      )}
    </section>
  );
}

function ScopePicker({node,offer,change}:{
  node:Step; offer?:{pages:string[];actions:string[];resources:string[]};
  change:(patch:Partial<Step>)=>void;
}) {
  return <div className="flow-candidates">
    {(["pages","actions","resources"] as const).map(key=>{
      const current=key==="resources"?resourcePaths(node.resources):node[key]??[];
      const options=Array.from(new Set([...current,...(offer?.[key]??[])]));
      const max={pages:7,actions:10,resources:80}[key];
      if (!options.length) return null;
      return <details key={key} open={key!=="resources"}>
        <summary>{tr({pages:"同源页面",actions:"入口交互",resources:"页面资源"}[key])} · {current.length}/{options.length}</summary>
        {options.map(value=>{
          const checked=current.includes(value);
          const action=key==="actions"?JSON.parse(value):null;
          return <label key={value}>
            <input type="checkbox" checked={checked} disabled={!checked && current.length>=max}
              onChange={()=>{
                const next=checked?current.filter(v=>v!==value):[...current,value];
                change(key==="resources"?{resources:next.join("\n")}:{[key]:next});
              }}/>
            {action ? action.path+" · "+action.test_id+(action.dialog_id?" → "+action.dialog_id:"") : value}
          </label>;
        })}
      </details>;
    })}
  </div>;
}
