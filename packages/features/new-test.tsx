"use client";
import {TemplateLibrary,ExtensionMenu,useExtensions,recipeTitle,Recommendations} from "./extensions";
import {applyProposal,graphContext,localAttachment,proofSummary,nextCheck} from "@testos/platform/agent-plan";
import {compile} from "@testos/platform/extensions";
import {metrics,type Metric} from "@testos/platform/extension-sdk";
import {extractMetric} from "@testos/platform/workflow";
import { askConfirm } from "@testos/ui/decision";
import { useContext, useState, useEffect, useRef, useMemo } from "react";
import {
  Sparkles,
  ArrowLeft,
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
  assessUI, discoveryScope, changedSteps,
  capabilities as catalog, stepDriver,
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
import {ProofImages,useProjects} from "./project-space";
import {useTaskProject} from "./task-project";
import {activeRuns as jobs,snapshot,localURL,statusOf,type RecordLog,type Saved} from "@testos/platform/projects";
import {nodeEntryGap, ProjectMethods} from "./project-methods";
import { NodeInspector, ScenarioDetails } from "./node-inspector";
import {needsProbe,type Probe} from "@testos/platform/professional";
import {FormSequenceSettings} from "./form-sequence";
import {VerificationSettings,EvidenceReader} from "./verification-settings";
import {initialLoad,initialProfile,loadLabel,quickSummary,quickGap,QuickSettings} from "./quick-settings";
import {LooseEditor,newInput,type LooseInput} from "./loose-input";
import {disconnect,joinInput,reconcile,type Pin,type Positions} from "./graph-inputs";
import {InputPanel} from "./input-panel";
import {bindInput,detach,sources,editInputs,inputLabels,inputUsage,valueOfInput,type InputKind} from "@testos/platform/inputs";
import {EditorTabs,type DocumentProps} from "./editor-tabs";
import {readSamples,sampleKey} from "@testos/platform/sample-data";
import { WorkflowCanvas, arrange } from "./workflow-canvas";
import {PlanContext, useAgentPage, ModelPicker, modelMissing} from "./workspace-agent";
import { goalUrl } from "./site-intent";
import { UiStudio } from "./ui-studio";
import type { TourPort, TourRow } from "@testos/platform/ui-tour";
import {DiscoverySummary,DiscoverControls,InteractionDraft,localLabel,WatchEditor,discoveryPaths,FormChoices,type Inventory} from "./interaction-plan";
import { actionLabel, interaction, recoveryNote, gapText } from "./tour-flow";

const icons = {
  ui: ScanLine,
  suite: Code2,
  verification: Boxes,
  performance: Activity,
  regression: History,
  metric: Activity,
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
  const index=useProjects();
  return <EditorTabs key={JSON.stringify([input.scope,index.id])} Editor={WorkflowDocument} host={input}/>;
}
function WorkflowDocument({host:input,visible,initial,resume,guard,opened:otherDocuments,publish}:DocumentProps){
  const index=useProjects();
  const [nodes, set] = useState<Step[]>([]);
  const [taskId, identify] = useState("");
  const [project,setProject]=useState<ProjectRead>();
  const ownership=useTaskProject(taskId,nodes,project?.root||input.projectRoot,project?.name||input.projectName);
  const {owner,candidate}=ownership;
  const folders=owner?.targets.filter(t=>t.kind==="folder")||[];
  const sites=owner?.targets.filter(t=>t.kind==="web")||[];
  const host=owner&&!folders.some(t=>t.value===input.projectRoot)
    ? {...input,projectRoot:undefined,projectName:undefined,suite:undefined} : input;
  const [retest,retry]=useState<string>();
  useLocale();
  const { scope, port, paired, assets } = host;
  const localOnly = !!host.measure && !host.teamTarget && !paired;
  const [goalRef, reference] = useState("");
  const [requiredSuite, pinSuite] = useState<string>();

  const [, refreshMigration] = useState(0);

  const [method,setMethod]=useState<StudioHost["suite"]>();
  const suite=project ? method : host.suite;
  const projectPath=project?.root || host.projectRoot;
  const projectTitle=project?.name || host.projectName;
  function chooseMethod(next:StudioHost["suite"]){
    setMethod(next);
    pinSuite(next?.id);
    setConfirm(false); inspect(false); update(undefined);
  }
  const [guided,guide]=useState(initial&&!!host.initialGoal);
  const [turns,remember]=useState<string[]>([]);
  const [manual,choose]=useState(false);
  const [observations,observe]=useState<string[]>([]);
  const [follow,followUp]=useState("");
  const [modelId,pickModel]=useState("");
  const [folder,attachFolder]=useState("");
  const [documentNote,note]=useState("");
  const [pickedFragment,pickFragment]=useState<number>();
  const fragments=useMemo(()=>localAttachment(documentNote),[documentNote]);
  const fragment=pickedFragment===undefined?undefined:fragments[pickedFragment];
  const [rounds,setRounds]=useState(0);
  const [thread]=useState(()=>crypto.randomUUID());
  const [saved,markSaved]=useState("");
  const consumed=useRef<unknown>(null);
  const [inspecting,inspectingNow]=useState(false);
  const scanRef=useRef<AbortController|null>(null);
  const [scan,setScan]=useState<{stage:string;count:number;skipped:number;since:number}>();
  const [elapsed,tick]=useState(0);
  useEffect(()=>{
    if(!scan)return;
    const timer=setInterval(()=>tick(Math.floor((Date.now()-scan.since)/1000)),500);
    return ()=>clearInterval(timer);
  },[scan?.since]);
  useEffect(()=>()=>scanRef.current?.abort(),[scope,index.id]);
  function stopScan(){
    scanRef.current?.abort();scanRef.current=null;setScan(undefined);say(tr("已取消扫描，原计划未更改"));
  }
  async function inspectProject(current:boolean,rescan=false,path?:string){
    if(!host.reviewProject || working) return;
    scanRef.current?.abort();
    const control=new AbortController();scanRef.current=control;
    const since=Date.now();
    const progress=(stage:string,count:number,skipped:number)=>{
      if(!control.signal.aborted)setScan({stage,count,skipped,since});
    };
    tick(0);progress("select",0,0);say("");setConfirm(false);inspect(false);
    try{
      const watch={signal:control.signal,progress};
      const data=rescan&&project?.rescan ? await project.rescan(watch) : await host.reviewProject(current,path,watch);
      if(control.signal.aborted||!data || !alive.current || (host.sessionActive && !host.sessionActive()))return;
      setProject(data);requestInput(undefined);
      stageLoose(rows=>rows.map(d=>d.kind==="project"?{...d,value:data.checks?.projectKey||""}:d));
      // Scanning a directory is not approval to replace a version's fixed suite.
      setMethod(data.suite);
      propose(null);
      pinSuite(previous => (originVersion || retest || parent || path) ? previous ?? data.suite?.id : data.suite?.id);
      setConfirm(false);inspect(false);
      observe(old=>[...old,"Review · "+data.summary.checked+" · "+data.summary.total+" · "+data.summary.audit]);
      update(undefined); notify({panel:"node"});
    }catch(e){if(!control.signal.aborted)say(String(e))}finally{
      if(scanRef.current===control){scanRef.current=null;setScan(undefined)}
    }
  }
  const [mode, show] = useState<"start" | "ui" | "graph">("start");

  const [positions,placeInputs]=useState<Positions>({});
  type Frame={steps:Step[];inputs:LooseInput[];positions:Positions};
  const [past, history] = useState<Frame[]>([]);
  const [selected, select] = useState("");
  const [wire, link] = useState("");
  const [loose,stageLoose]=useState<LooseInput[]>([]);
  const [looseId,focusLoose]=useState("");
  const selectedInput=loose.find(d=>d.id===looseId);
  const currentSource=sources(nodes).find(s=>s.ref.id===looseId);
  function frame():Frame{return {steps:nodes,inputs:loose,positions}}
  function restoreFrame(f:Frame){placeInputs(f.positions);stageLoose(f.inputs);focusLoose("");requestInput(undefined);edit(f.steps,false)}
  function editDraft(next:LooseInput[]){
    edit(nodes);stageLoose(next);focusLoose("");
  }
  function composeInput(kind:InputKind,id?:string,at?:{x:number;y:number}){
    if(!id&&loose.length>=16){say(tr("请先绑定或删除已有输入草稿"));return}
    const d=id?loose.find(d=>d.id===id):newInput(kind,active);
    if(!d)return;
    if(!id){
      if(kind==="project"){
        const prior=loose.find(v=>v.kind==="project");
        if(prior){focusLoose(prior.id);notify({panel:"node"});return}
        d.value=project?.checks?.projectKey||"";
      }
      editDraft([...loose,d]);if(at)placeInputs(p=>({...p,[d.id]:at}));
    }
    focusLoose(d.id);inspect(false);setConfirm(false);say("");notify({panel:"node"});
  }
  function attachInput(from:string,to:string,old?:Pin,apply=false){
    if(working)return;
    const result=joinInput(nodes,loose,from,to,old,apply);
    edit(result.nodes,true,result.drafts);
    focusLoose(result.drafts.some(d=>d.id===from)?from:"");select(to);requestInput(undefined);notify({panel:"node"});
  }
  function cut(pin:Pin){
    if(working)return;
    const next=disconnect(nodes,loose,pin);
    edit(next.nodes,true,next.drafts);focusLoose("");requestInput(undefined);
  }
  function dropSource(id:string){
    const source=sources(nodes).find(s=>s.ref.id===id);
    edit(source?nodes.map(n=>source.uses.includes(n)?detach(n,source.ref.kind):n):nodes,true,loose,id);
    focusLoose("");requestInput(undefined);
  }
  function duplicate(id:string){
    const source=sources(nodes).find(s=>s.ref.id===id);
    const input=loose.find(d=>d.id===id)??(source&&reconcile([source.node],[],[]).find(d=>d.id===id));
    if(input){
      if(loose.length>=16)return;
      const copy={...input,id:crypto.randomUUID(),targets:[],version:1};
      editDraft([...loose,copy]);focusLoose(copy.id);notify({panel:"node"});return;
    }
    const row=nodes.find(n=>n.id===id);
    if(!row||catalog[row.kind].protected||nodes.length>=24)return;
    const copy={...row,id:crypto.randomUUID(),y:Math.min(positionLimit,Math.max(...nodes.map(n=>n.y))+236)};
    edit([...nodes.map(n=>n.kind==="report"?{...n,after:[...n.after,copy.id]}:n),copy]);
    select(copy.id);focusLoose("");
  }
  async function analysisPlan(){
    if(!project?.prepare||!project.checks||working)return;
    busy(true);
    try{
      const plan=await project.prepare({method:"analysis"});
      const draft=loose.find(d=>d.kind==="project");
      const target=nodes.find(n=>n.kind==="suite"&&draft?.targets?.includes(n.id))||nodes.find(n=>n.id===selected&&n.kind==="suite")||nodes.find(n=>n.kind==="suite");
      const code=target||step("suite",0);
      const prior=code.inputs?.find(r=>r.kind==="project");
      const ref={kind:"project" as const,code:project.checks.projectKey,id:prior?.id||draft?.id||crypto.randomUUID(),version:prior?prior.version+Number(prior.code!==project.checks.projectKey):1};
      const existing=nodes.map(n=>n===code||draft?.targets?.includes(n.id)||n.inputs?.some(r=>r.id===ref.id)?bindInput(n,ref,code):n);
      const next=target?existing:arrange([bindInput(code,ref,code),...existing.map(n=>n.kind==="report"?{...n,after:[...n.after,code.id]}:n)]);
      edit(parseSteps(next));chooseMethod(plan);

      focusLoose("");select(code.id);requestInput(undefined);notify({panel:"node"});
      say(tr("源码分析已加入工作流。预览后确认执行。"));
    }catch(e){say(String(e))}finally{busy(false)}
  }
  const [inputRequest,requestInput]=useState<{id:string;kind:InputKind}>();
  const [redo, future] = useState<Frame[]>([]);
  const [code, pair] = useState("");
  const [customName, rename] = useState("");
  const testKinds=[...new Set(nodes.filter(n=>!["report","assertion","metric"].includes(n.kind)).map(n=>n.kind))];
  const autoName=ownership.defaultTitle(testKinds.length ? [
    (testKinds.includes("suite") ? projectTitle : undefined) || candidate?.targets.find(t=>t.kind==="web"&&nodes.some(n=>n.url===t.value))?.name,
    testKinds.length===1?title(testKinds[0]):tr("综合测试")
  ].filter(Boolean).join(" · ") : "");
  const name=customName.trim()||autoName;
  const [editingName,editName]=useState(false);
  const nameProps={value:editingName?customName:name,onFocus:()=>{if(!customName)rename(autoName);editName(true)},onBlur:()=>{if(customName===autoName)rename("");editName(false)},onChange:(e:{target:{value:string}})=>rename(e.target.value)};
  // Reuse the same validated, scoped history that powers the project pages.
  const historyRows = index.rows.filter(row => row.scope === scope && (!index.id || row.project === index.id));
  const versions = historyRows.flatMap(row => row.version ? [row.version] : []);
  const logs = historyRows.flatMap(row => row.run ? [row.run] : []);
  // Saved versions retain their original project even in the all-projects view.
  const savedRows = index.rows.flatMap(row => {
    if (!row.version || row.scope !== scope) return [];
    const profile = index.projects.find(p => p.id === row.project);
    return profile?.archived ? [] : [{row, version: row.version, profile}];
  });
  const [prompt, describe] = useState(initial?host.initialGoal??"":"");
  const [target, setTarget] = useState(initial?goalUrl(host.initialGoal??""):"");
  const [answer, respond] = useState("");
  const [draft, propose] = useState<{
    baseline?:string;
    localLoad?:Step;
    steps: Kind[];
    nodes?: { after: number[]; mobile?: boolean; dark?: boolean }[];
    reason: string;
    questions?: string[];
    gaps: string[];
  } | null>(null);
  const [fallback,restoreProposal]=useState<{draft:NonNullable<typeof draft>;prompt:string;target:string}>();
  const [message, say] = useState("");
  const [working, busy] = useState(false);
  const [build, setBuild] = useState(""),
    [commit, setCommit] = useState("");
  const [log, update] = useState<Log>();
  const [lastComplete,trackComplete]=useState<Log>();
  const previousRun=lastComplete?.taskId===taskId?lastComplete:undefined;
  const impacted=useMemo(()=>previousRun?.plan && !log ? changedSteps(
    previousRun.plan,nodes,previousRun.suiteId!==suite?.id,
    previousRun.build!==build||previousRun.commit!==commit
  ):new Set<string>(),[previousRun,nodes,suite?.id,build,commit,log]);
  const [parent, resumedFrom] = useState<string>();
  const [activeJob, setActiveJob] = useState("");
  const readOnly=!!project && (suite?.method==="analysis"||suite?.method==="syntax")&&nodes.every(n=>n.kind==="suite"||n.kind==="report");
  const lock=readOnly?JSON.stringify([scope,"read",project?.root.toLowerCase()]):scope;
  const templateFile = useRef<HTMLInputElement>(null);
  const preview = useRef<HTMLDivElement>(null);
  const editor = useRef<HTMLElement>(null);
  const planning = useContext(PlanContext);
  const needsModel = !paired && modelMissing(planning?.models,modelId);
  const [signal, notify] = useState<{panel:"ai"|"node"|"log";evidence?:boolean}>();
  const [debug, debugNode] = useState<string>();
  const [review, inspect] = useState(false);
  // UI consent is transient. Never persist credentials or use it in place of host authorization.
  const [consent, accept] = useState<string>();
  const [probes,bindEngines]=useState<Record<string,Probe>>({});
  const [probeError,failProbe]=useState("");
  const [probeAttempt,tryProbe]=useState(0);
  const [browserProbe,recordBrowser]=useState("");
  const [probing,probeBrowser]=useState(false);
  const browserSeq=useRef(0);
  useEffect(()=>{browserSeq.current++;recordBrowser("");probeBrowser(false)},[code,scope]);
  async function checkBrowser(){
    if(!port||probing)return;
    const seq=++browserSeq.current;
    probeBrowser(true);recordBrowser("");
    try{
      const info=await port({action:"driver_check",engine:"playwright"},code.trim());
      if(seq===browserSeq.current)recordBrowser(info.ok===true?tr("自检通过")+" · Chromium "+info.version:tr("自检失败，请在驱动中心检查 Chromium 后重试"));
    }catch{if(seq===browserSeq.current)recordBrowser(tr("自检失败，请在驱动中心检查 Chromium 后重试"))}
    finally{if(seq===browserSeq.current)probeBrowser(false)}
  }
  const previewKey=review?JSON.stringify([taskId,debug,nodes,projectPath]):"";
  useEffect(()=>{
    bindEngines({});failProbe("");
    if(!previewKey||!host.measure||!audit||audit.issues.length)return;
    let live=true;
    for(const n of audit.plan.filter(needsProbe)){
      host.measure(n,undefined,projectPath).then(p=>{if(live)bindEngines(old=>({...old,[n.id]:p}))})
        .catch(e=>{if(live)failProbe(String(e))});
    }
    return ()=>{live=false};
  },[previewKey,probeAttempt]);
  function binding() {
    return JSON.stringify([scope, probes, snapshot(candidate,nodes,projectPath), name, retest,taskId, goalRef, requiredSuite, debug, nodes, build, commit,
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
  const lastReceipt=scope+".background-project";
  const lastProject=mode==="start"&&!index.id ? localStorage.getItem(lastReceipt) : undefined;
  const receiptOwner=mode==="graph" ? candidate?.id : index.id||index.projects.find(p=>p.id===lastProject&&!p.archived)?.id;
  const receiptKey=scope+".background"+(receiptOwner?"."+receiptOwner:"");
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
        if (project || !confirm || !review || debug || nodes.some(n=>n.kind==="metric"||n.inputs?.length || n.explore || n.pages?.length || n.actions?.length)) return;
        const list = check().filter((n) => n.kind !== "report");
        if (
          list.some(
            (n) =>
              (n.kind !== "ui" && !(n.kind === "suite" && suite && !paired)) ||
              n.sample,
          )
        )
          return;
        if (!originVersion || diff().length || originVersion.name!==name || (originVersion.goalRef||"")!==goalRef)
          storeVersion();
        else ownership.commit();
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
          !await askConfirm(
            tr("已确认本机目标与原环境一致，授权继续未执行的步骤和截图。") +
              "\n" +
              JSON.stringify(steps),
            tr("继续执行"),
          ))
      )
        return;
      if (
        action === "job_abandon" &&
        !await askConfirm(
          tr("仅在确认原进程已中断后操作。当前步骤将记为证据不全，不再重试。"),
          tr("放弃重试"), true,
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
      if(action==="job_submit"&&receiptOwner)localStorage.setItem(lastReceipt,receiptOwner);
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
  const draftPrefix="testos.editor.v1."+JSON.stringify([scope,index.id])+".";
  const [draftKey,setDraftKey]=useState("");
  useEffect(()=>{publish({name:mode==="graph"?name:"",busy:working||!!scan||inspecting,editing:mode!=="start",documentId:draftKey})},[mode,name,working,!!scan,inspecting,draftKey]);
  useEffect(()=>{if(!visible){setConfirm(false);inspect(false)}},[visible]);
  const [recoverable,setRecoverable]=useState<{id:string;name:string;time:number}[]>([]);
  useEffect(()=>{
    if(mode!=="start")return;
    const list=[];
    try{
      for(let i=0;i<sessionStorage.length;i++){
        const id=sessionStorage.key(i);
        if(!id?.startsWith(draftPrefix))continue;
        try{
          const value=JSON.parse(sessionStorage.getItem(id)!);
          if(typeof value.name==="string"&&typeof value.time==="number")list.push({id,name:value.name,time:value.time});
        }catch{/* isolate corrupt drafts */}
      }
    }catch{return}
    setRecoverable(list.sort((a,b)=>b.time-a.time));
  },[mode,draftPrefix]);
  useEffect(()=>{
    if(mode!=="graph"||!draftKey.startsWith(draftPrefix)||!taskId||!nodes.length)return;
    try{
      // Never save approvals, pairing codes, model messages or runtime handles.
      const normalized=parseSteps(nodes);
      const safeRows=(v:string)=>{try{return sampleKey(readSamples(v))}catch{return ""}};
      const safeLoose=loose.map(d=>({...d,description:/[@\\/:=]|secret|密码|密钥|token|bearer|password/i.test(d.description)?"":d.description,
        value:d.kind==="samples"?safeRows(d.value):/^[\w .\/-]*$/.test(d.value)||/^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?[\w./-]*$/.test(d.value)?d.value:""}));
      sessionStorage.setItem(draftKey,JSON.stringify({projectChoice:ownership.selection,name,customName,taskId,nodes:normalized,loose:safeLoose,positions,time:Date.now(),goalRef,requiredSuite:requiredSuite||suite?.id}));
    }catch{say(tr("草稿未保存，请核对参数或浏览器存储"))}
  },[mode,draftKey,draftPrefix,taskId,nodes,loose,positions,name,customName,goalRef,requiredSuite,suite?.id,ownership.selection]);
  const revision=JSON.stringify([name,nodes,goalRef,requiredSuite??suite?.id,loose,positions,ownership.selection.label,candidate?.id]);
  useEffect(()=>{
    guard({dirty:mode!=="start"&&revision!==saved, save:async()=>!!await save(),
      discard:()=>{if(draftKey)sessionStorage.removeItem(draftKey)}});
  });
  function restoreDraft(id:string){
    try{
      if(!id.startsWith(draftPrefix))return;
      const d=JSON.parse(sessionStorage.getItem(id)!);
      const restored=parseSteps(d.nodes);
      if(!Array.isArray(d.loose)||d.loose.length>112||!restored.some(n=>n.kind==="report")||
        typeof d.customName!=="string"||typeof d.taskId!=="string"||!/^[a-f0-9-]{36}$/.test(d.taskId)||
        d.loose.some((v:LooseInput)=>!v||!Object.hasOwn(inputLabels,v.kind)||typeof v.value!=="string"||
          (v.targets!==undefined&&(!Array.isArray(v.targets)||v.targets.length>24||v.targets.some(id=>!restored.some(n=>n.id===id))))||
          typeof v.description!=="string"||!/^[a-f0-9-]{36}$/.test(v.id)))throw Error("Invalid draft");
      open(restored,d.customName);ownership.restore(d.projectChoice);identify(d.taskId);setDraftKey(id);stageLoose(d.loose);
      if(d.positions)placeInputs(Object.fromEntries(Object.entries(d.positions as Positions).filter(([id,p])=>/^[a-f0-9-]{36}$/.test(id)&&p&&[p.x,p.y].every(v=>Number.isFinite(v)&&Math.abs(v)<=positionLimit)).map(([id,p])=>[id,{x:p.x,y:p.y}])));
      reference(typeof d.goalRef==="string"?d.goalRef:"");
      pinSuite(typeof d.requiredSuite==="string"?d.requiredSuite:undefined);
      say(tr("已恢复草稿，请重新核对范围并确认执行"));
    }catch(e){say(String(e))}
  }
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
    : active.kind==="suite" ? "method="+(suite ? suite.method||"suite":"missing")+" · "+(project ? "tests="+project.summary.tests+" · routes="+(project.checks?.inventory?.total??0)+" · httpFiles="+(project.checks?.inventory?.http.length??0)+" · syntax="+project.summary.checked+" · savedRule="+!!project.checks?.saved+" · targets="+(project.checks?.targets.length??0) : "scanned=false")
    : active.kind==="verification" ? "local-verification · project="+!!projectPath+" · plan="+!!active.ref
    : active.quick ? "k6 · "+(active.quick.profile||"quick")+" · target="+!!active.url+" · latencyObjective="+(active.quick.p95>0)
    : active.kind==="performance"||active.kind==="regression" ? "scenario="+(active.ref?"set":"missing")+" · build="+(build.trim()?"set":"missing")+" · sha="+(/^[a-f0-9]{40}$/i.test(commit)?"set":"missing")
    : active.kind==="assertion" ? "ui.v1 · findings=0 · verified >= "+(active.minimum??0)
    : tr("汇总报告"),blocker(active)?.code,problem(active)||tr("已配置")].join(" · ") : tr("工作流属性");
  const [offer, offerScope] = useState<Inventory>();
  const validOffer=active?.kind==="ui"&&offer?.scope===discoveryScope(active)?offer:undefined;
  const explore=active?.kind==="ui"&&port&&active.url&&!active.sample&&!problem(active)?"page":
    active?.kind==="suite"&&host.reviewProject?"project":undefined;
  useEffect(()=>{offerScope(undefined)},[code,scope]);
  const session={modelId,thread,goal:prompt,summary:draft?.reason,ready:!working&&!scan&&!inspecting&&!review&&!activeJob};
  useEffect(()=>{
    if(visible)planning?.bind?.(session);
  },[visible,thread,modelId,prompt,session.summary,session.ready]);
  useEffect(()=>()=>{if(visible)planning?.bind?.(undefined)},[visible]);
  useEffect(()=>{if(visible&&planning?.selection?.thread===thread)pickModel(planning.selection.id)},[visible,planning?.selection]);
  useAgentPage(mode==="graph"?{
    id:"session:"+thread,title:selectedLabel || tr("工作流"),
    workflow:{ready:session.ready,run:log?.id,retry:previousRun?.id,explore,nodeId:active?.id,missing:nodes.some(n=>problem(n)), node:active && active.kind!=="report" ? title(active.kind):undefined},
    facts:[agentFocus+(validOffer?" · candidates="+validOffer.actions.length+" disabled="+new Set(validOffer.disabled).size+" suggestedPages="+validOffer.pages.length:""),...(log?.debug ? [tr("局部结果不能替代完整回归。")] : []), ...nodes.map((n,i)=>"#"+(i+1)+" · "+title(n.kind)+" · "+stepDriver(n)+
      (n.kind==="ui"?" · "+[n.sample?"sample":n.url?"target set":"no target",n.dark?"dark":"",n.mobile?"mobile":""].filter(Boolean).join(" "):"")+
      " · "+tr("上游依赖")+" "+(n.after.map(id=>nodes.findIndex(a=>a.id===id)+1).join(",")||"—")+
      (n.kind==="assertion" ? " · findings=0 · verified >= "+(n.minimum??0) : "")+
      " · "+(impacted.has(n.id)?"NOT_RUN · "+tr("需重新验证"):proofSummary(log?.items[n.id]))+(problem(n)?" · "+problem(n):""))],
    hint:tr("可解读依赖与缺项，也可起草变更。采用前不会修改画布。")
  }:guided&&mode==="start"?{
    id:"session:"+thread,title:tr("测试会话"),hint:tr("只共享步骤和结果摘要，不包含需求原文、路径或源码。"),
    facts:["Plan · "+(draft?.steps.join(" → ")||"NOT_RUN"),...observations.slice(-8)]
  }:null,visible);
  const [originVersion, base] = useState<Version>();
  const lastVersion =
    originVersion ?? versions.find((v) => (v.taskId || v.id) === taskId);
  function diff() {
    if (!lastVersion) return [];
    const summary = (n: Step) =>
      JSON.stringify([
        n.kind,
        n.url,
        n.resources,n.pages,n.actions,n.explore,n.minimum,n.inputs,
        n.mobile,
        n.dark,
        n.quick,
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
  function templateStructure(plan:unknown){
    const safe=parseSteps(plan).map(({alias,inputs,quick,...n})=>({
      ...n,url:"",resources:"",pages:undefined,actions:undefined,ref:""
    }));
    order(safe);
    return safe;
  }
  function fromTemplate(plan:unknown,label:string){
    open(templateStructure(plan),label);
    say(tr("已导入结构，需重新设置目标和回归。"));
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
      fromTemplate(data.nodes,data.name);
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
        nodes: parseSteps(nodes).map(({alias, inputs, quick, ...n}) => ({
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
      setActiveJob(jobs.get(lock)?.id ?? "");
    };
    window.addEventListener(changed, sync);
    sync();
    return () => {
      alive.current = false;
      window.removeEventListener(changed, sync);
    };
  }, [lock,index.id]);
  function edit(next: Step[], remember = true, drafts=loose, removed?:string) {
    if (working) return;
    if(scanRef.current&&!next.some(n=>n.kind==="suite"||n.kind==="verification"||n.quick?.profile))stopScan();
    if(suite?.examples){
      const signatures=(list:Step[])=>JSON.stringify(list.filter(n=>n.kind==="suite").map(n=>[n.id,n.inputs?.filter(r=>r.kind==="samples"||r.kind==="requirement")]));
      if(signatures(nodes)!==signatures(next)){setMethod(undefined);pinSuite(undefined)}
    }
    if (remember) future([]);
    if (remember) history((p) => [...p.slice(-29), frame()]);
    if(remember)stageLoose(reconcile(nodes,next,drafts,removed));
    set(next);
    update(undefined);
    inspect(false);
    setConfirm(false);
    link("");
    say("");
    propose(null);
  }
  function restoreFolder(source?: Saved | RecordLog) {
    const pinned = source?.owner?.targets.filter(t => t.kind === "folder");
    if (pinned?.length === 1 && folders.some(f => f.id === pinned[0].id && f.value === pinned[0].value))
      void inspectProject(false, false, pinned[0].value);
  }
  function open(next: Step[], label = "", source?: Saved) {
    if(scanRef.current)stopScan();
    restoreProposal(undefined);
    setLibrary(false);
    focusLoose("");stageLoose([]);requestInput(undefined);placeInputs({});ownership.reset();
    offerScope(undefined);
    retry(undefined);trackComplete(undefined);
    resumedFrom(undefined);
    base(source);
    markSaved("");
    setProject(undefined);setMethod(undefined);
    pinSuite(source?.suiteId);
    reference(source?.goalRef || "");
    identify(source?.taskId || source?.id || crypto.randomUUID());
    setDraftKey(draftPrefix+crypto.randomUUID());
    notify({panel:"node"});
    future([]);
    setBuild("");
    setCommit("");
    edit(next, false);
    history([]);
    rename(label);editName(false);
    select(next[0]?.id || "");
    show("graph");
    restoreFolder(source);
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
    if(resume){opened.current=true;restoreDraft(resume);return}
    if(!initial)return;
    opened.current=true;
    const row=index.jump?.row,t=index.jump?.target;
    try{
      if(row&&row.project===index.id){
        if(index.jump?.tab==="preview") requestReview(true);
        if(row.version)open(parseSteps(row.version.nodes),row.name,row.version);
        else if(row.run?.plan&&!row.run.debug){
          const r=row.run;
          open(parseSteps(row.run.plan),row.name);
          identify(row.task);reference(r.goalRef||"");pinSuite(r.suiteId);
          if(index.jump?.tab!=="copy") {
            retry(r.id);
            if(r.finished)trackComplete(r);
          }
          setBuild(r.build||"");setCommit(r.commit||"");
          say(tr("已载入原计划，请核对对象、版本和执行范围后重新授权。"));
        }
        if(index.jump?.tab==="copy"){
          identify(crypto.randomUUID());rename(row.name+" · "+tr("副本"));base(undefined)
        }
        if(row.run?.plan && !row.run.debug) restoreFolder(row.run);
      }else if(t&&owner?.targets.some(a=>a.id===t.id)){
        if(t.kind==="web"&&localURL(t.value)){
          const steps=chain(["ui"]);steps[0].url=t.value;open(steps,t.name);
        }else if(t.kind==="folder"){
          open(chain(["suite"]),t.name);void inspectProject(false,false,t.value)
        }
      }
    }catch(e){say(String(e))}
  },[]);
  function acceptStart(next:Step[]){
    const dest=fragment && next.find(n=>fragment.kind==="samples"?n.kind==="suite":n.kind!=="report");
    if(fragment&&!dest){say(tr("测试数据需要代码测试步骤，请添加步骤或取消选择。"));return}
    open(next);
    if(fragment&&dest){
      const d=newInput(fragment.kind,dest);
      if(fragment.kind==="samples")d.value=fragment.value;
      else d.description=fragment.value;
      stageLoose([{...d,targets:[dest.id]}]);
      select(dest.id);focusLoose(d.id);notify({panel:"node"});
      pickFragment(undefined);
    }
    if(folder&&next.some(n=>n.kind==="suite"||n.kind==="verification"||n.quick?.profile))void inspectProject(false,false,folder);
  }
  function startNode(kind: Kind) {
    noteUsed(kind);
    const next = chain([kind]);
    if(kind==="performance"&&host.measure)next[0].quick={...initialProfile};
    if (kind === "ui") next[0].url = target.trim() || goalUrl(prompt);
    acceptStart(next);
  }
  function change(id: string, p: Partial<Step>) {
    edit(editInputs(nodes,id,p));
  }
  async function discoverResources(n: Step, labelHints:boolean) {
    if (
      !port ||
      available("ui") ||
      n.sample ||
      !n.url ||
      !await askConfirm(
        [tr("仅读取下列本机页面和资源，不点击控件或填写表单。"),
          ...(labelHints?[tr("同时在本机识别控件短标签")]:[]),
          n.url,...(n.pages??[]),...resourcePaths(n.resources)].join("\n"),
        tr("访问入口"),
      )
    )
      return;
    busy(true);offerScope(undefined);say("");
    try {
      const input = { url: n.url, explore:n.explore, pages:n.pages??[],assets:resourcePaths(n.resources),pixels: false,
        ...(labelHints?{labelHints:true}:{}) };
      const preview = await port({ ...input, action: "preview" }, code.trim());
      if(n.explore&&preview.plan?.explore!==n.explore)throw Error(tr("请更新本机执行器以使用状态地图"));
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
      const positions:Record<string,string>={};
      const fields:Inventory["fields"]={};
      const paths=discoveryPaths(result.report.runs[0],result.routes);
      const disabled:string[]=[], results:TourRow[]=[];
      for(const run of result.report.runs) for(const page of run.nodes){
        for(const ref of page.state.results??[]) results.push({...ref,path:result.routes[page.page]});
        for(const [ordinal,x,y,inactive] of page.state.positions??[]){
          const item=page.state.candidates.map((v:string)=>JSON.parse(v)).find((a:TourRow)=>a.ordinal===ordinal);
          if(item){
            const slot=item.path+":"+item.test_id;
            const field=page.state.fields?.find(([i]:number[])=>i===ordinal);
            if(field)fields[slot]={form:field[1],required:field[2]};
            positions[slot]=tr("页面坐标")+" "+x+", "+y+
              (inactive?" · "+tr("初始禁用，需前一步启用"):"");
            if(inactive)disabled.push(slot);
          }
        }
        for(const v of page.state.candidates??[]){
          const t=JSON.parse(v);
          if(page.state.items[t.ordinal]?.[3])disabled.push(t.path+":"+t.test_id);
        }
      }
      const labels=labelHints?result.labelHints??{}:{};
      const map=result.report.state_map?.counts;
      if(n.explore&&!map)throw Error(tr("请更新本机执行器以使用状态地图"));
      offerScope({map:map&&{...map,...result.report.coverage,gaps:result.report.gaps.length},scope:discoveryScope(n),id:n.id,url:n.url,ticket:preview.ticket,resources,pages,actions,positions,disabled,results,labels,fields,paths});
      say(result.report.runs.some((r:TourRow)=>r.nodes.some((p:TourRow)=>p.state.more_candidates))
        ? tr("页面交互已达展示上限，部分控件未列出。")
        : result.report.gaps?.length ? gapText(result.report.gaps[0]) :
        resources.length || pages.length || actions.length ? "" : tr("没有发现可添加的路径，请核对页面是否已加载。"));
    } catch (e) {
      say(String(e));
    } finally {
      busy(false);
    }
  }
  function connect(id: string, wireSource = wire, old?:Pin) {
    const graph=old?disconnect(nodes,loose,old).nodes:nodes;
    const wire = wireSource;
    if (wire && wire !== id) {
      const dest = graph.find((n) => n.id === id)!;
      if ((dest.kind==="assertion"||dest.kind==="metric") && !dest.after.includes(wire) &&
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
        return !!graph
          .find((n) => n.id === key)
          ?.after.some((a) => ancestors(a, seen));
      };
      if (after.includes(wire) && ancestors(wire)) {
        say(tr("存在循环依赖"));
        link("");
        return;
      }
      edit(graph.map(n=>n.id===id?{...n,after}:n));
    }
    select(id);
    link("");
  }
  function insert(v: Version, structureOnly=false) {
    try {
      const source = order(structureOnly ? templateStructure(v.nodes) : v.nodes);
      if (!structureOnly && v.suiteId && source.some(n=>n.kind==="suite") && v.suiteId!==suite?.id)
        throw Error(tr("项目计划已变化，请重新审查项目。"));
      const ids = new Map(source.map((n) => [n.id, crypto.randomUUID()]));
      const refs=new Map<string,string>();
      const clone = (n: Step) => ({
        ...n,
        inputs:n.inputs?.map(r=>{
          if(!refs.has(r.id))refs.set(r.id,crypto.randomUUID());
          return {...r,id:refs.get(r.id)!};
        }),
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
      focusLoose("");
      select(additions[0].id);
      notify({panel:"node"});
    } catch (e) {
      say(String(e));
    }
  }
  function add(k: Kind, point?: { x: number; y: number }, source=wire,inputId?:string) {
    focusLoose("");
    if (nodes.length >= 24 || catalog[k].protected) return;
    const end = nodes.find((n) => n.kind === "report")!;
    const n = step(k, 0);
    if(k==="performance"&&host.measure)n.quick={...initialProfile};
    if(nodes.length===1 && end && k!=="assertion"&&k!=="metric"&&!point&&!inputId){
      noteUsed(k);edit(arrange([n,{...end,after:[n.id]}]));select(n.id);notify({panel:"node"});return;
    }
    const y = Math.max(
      80,
      ...nodes.filter((a) => a.kind !== "report").map((a) => a.y + 236),
    );
    const position = point
      ? {
          x: Math.max(-positionLimit, Math.min(positionLimit, Math.round(point.x - 100))),
          y: Math.max(-positionLimit, Math.min(positionLimit, Math.round(point.y - 97))),
        }
      : { x: 30, y };
    while (
      nodes.some(
        (a) =>
          Math.abs(a.x - position.x) < 222 && Math.abs(a.y - position.y) < 218,
      )
    )
      position.y += 236;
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
        position.y += 236;
    }
    if (
      source &&
      nodes.some((node) => node.id === source && node.kind !== "report")
    )
      n.after = [source];
    if ((k === "assertion"||k==="metric") && source && nodes.find(a=>a.id===source)?.kind!=="ui") {
      link("");
      say(tr("请连接一个 UI 巡检输出"));
      return;
    }
    noteUsed(k);
    if ((k === "assertion"||k==="metric") && !source && active?.kind==="ui") n.after=[active.id];
    if ((k==="assertion"||k==="metric") && !point && nodes.length===2 && n.after.length===1 && end.after.includes(n.after[0])) {
      edit(arrange([nodes.find(a=>a.id===n.after[0])!,n,{...end,after:[n.id]}]));
      select(n.id);
      return;
    }
    const next=[
      ...nodes.map((a) =>
        a === end ? { ...a, after: [...a.after, n.id] } : a,
      ),
      { ...n, ...position },
    ];
    if(inputId){
      try{const added=joinInput(next,loose,inputId,n.id);edit(added.nodes,true,added.drafts);
        if(added.drafts.some(d=>d.id===inputId))focusLoose(inputId)
      }catch(e){say(tr((e as Error).message));return}
    }else edit(next);
    select(n.id);
  }
  function available(k: Kind) {
    if (pendingMigration(scope, k)) return tr("旧版已停用此节点，请先确认迁移");
    if(k==="verification"&&(!host.localTools||!host.measure))return tr("联合验证需使用桌面端");
    if (k === "suite" && requiredSuite && requiredSuite!==suite?.id)
      return tr("项目计划已变化，请重新审查项目。");
    if (k === "suite" && !suite) {
      if (!host.reviewProject) return tr("本地代码审查需使用桌面端。");
      if (!project) return tr(host.projectName?"请先审查当前项目":"请先选择项目目录");
      if (project.summary.unmatchedNode) return nodeEntryGap(project);
      if (project.summary.tests) return tr("已有测试未能生成执行计划。请查看扫描详情。");
      if (project.checks?.saved) return tr("未发现测试文件。已找到独立规则，可核对并生成边界检查。");
      if (project.summary.checked || project.document) return tr("项目已识别，请选择源码分析或其他可用检查。");
      return tr("未找到支持的测试或可检查的源文件，请更换项目。");
    }
    if (k === "ui" && !port) return tr("UI 巡检需要操作员或管理员权限。");
    if (
      (k === "performance" || k === "regression") &&
      !assets?.some((a) => a.kind === k)
    )
      return tr(localOnly ? "此场景在本地版不可用，请使用本机测量或项目测试。" : "请在团队空间选择已批准的回归场景。需求编号仅用于追溯。");
    return "";
  }
  useEffect(() => {
    const request = planning?.request;
    if (!visible || !request || consumed.current===request) return;
    consumed.current=request;
    planning.consume();
    if (working || activeJob || review || inspecting || scanRef.current) {
      say(tr("请先结束当前操作，返回测试方式后再起草。"));
      return;
    }
    if (request.action!=="draft" && request.action!=="model") {
      if (mode!=="graph") return;
      if(request.action==="explore"){
        if(!active||request.options?.thread!==thread||request.options.nodeId!==active.id||!explore)return;
        focusLoose("");notify({panel:"node"});
        if(explore==="page")void discoverResources(active,false);
        else void inspectProject(!!host.projectName,!!project);
      }
      else if(request.action==="retest"){
        if(!previousRun||request.options?.thread!==thread||request.options.run!==previousRun.id)return;
        retry(previousRun.id);prepare();
      }
      else if(request.action==="evidence"){
        if(!log || log.id!==request.options?.run)return;
        const step=nodes[(request.options?.step??0)-1];
        if(step && log.items[step.id]){
          select(step.id);focusLoose("");notify({panel:"node",evidence:true});
        }else notify({panel:"log"});
      }
      else if(request.action==="missing"){
        const first=preflight().issues[0];
        if(first)resolveIssue(first);else prepare();
      }
      else if (request.action==="preflight") prepare();
      else if (active && active.kind!=="report") prepare(active.id);
      return;
    }
    if(request.options?.entry==="blank"){open(chain([]));return}
    if(request.options?.entry==="templates"){setLibrary(true);requestAnimationFrame(()=>editor.current?.querySelector(".template-browser")?.scrollIntoView({block:"start"}));return}
    if(request.options?.entry==="workflows"){requestAnimationFrame(()=>editor.current?.querySelector(".my-flows")?.scrollIntoView());return}
    setLibrary(false);
    if(request.options?.profile!==undefined)pickModel(request.options.profile);
    if(request.options?.folder!==undefined)attachFolder(request.options.folder);
    if(request.options?.note!==undefined){note(request.options.note);pickFragment(undefined)}
    const value = guided && mode!=="graph" && prompt.trim() ? prompt+"\n"+request.goal : request.goal;
    if(mode!=="graph"){guide(true);show("start");}
    describe(value);
    setTarget(request.options?.url||goalUrl(value)||(guided?target:""));
    respond("");
    propose(null);
    choose(request.action==="draft" && mode==="graph");
    if (request.action==="model") {
      propose(null);
      if (!port || (paired && !code.trim())) say(tr("请先配置执行器或填写配对码，再点击 AI 生成工作流。"));
      else if(value===request.goal)void generate(value,request.options?.profile??modelId);
      else say(tr("已合并之前的需求，请核对后起草计划"));
    }
    if (mode === "graph") notify({panel:"ai"});
    else requestAnimationFrame(() => editor.current?.querySelector(".wf-ai")?.scrollIntoView({block:"nearest"}));
  }, [planning?.request,visible]);
  const [library,setLibrary]=useState(false);
  const registry=useExtensions();
  const applied=useRef<unknown>(null);
  useEffect(()=>{
    const choice=registry.pending;
    if(!visible||!choice||applied.current===choice)return;
    applied.current=choice;registry.consume();
    try{
      if(working||activeJob||review||inspecting||scanRef.current||mode==="ui")
        throw Error(tr("请先结束当前操作，返回测试方式后再起草。"));
      if(!registry.choices.some(c=>c.recipe.id===choice.recipe.id&&c.bundle.sha256===choice.bundle.sha256))
        throw Error(tr("原模板未启用，保留已编译步骤"));
      if(!host.measure&&choice.recipe.steps.some(s=>s.op==="get"))
        throw Error(tr("本机快速测量需使用桌面端"));
      const all=compile(choice,initialLoad);
      const additions=all.slice(0,-1);
      const drafts=choice.recipe.steps.flatMap((p,i)=>p.input?
        [{...newInput(p.input,additions[i]),targets:[additions[i].id]}]:[]);
      if(mode==="graph"){
        if(nodes.length+additions.length>24)throw Error(tr("节点数不能超过 24"));
        if(loose.length+drafts.length>16)throw Error(tr("请先绑定或删除已有输入草稿"));
        const next=nodes.map(n=>n.kind!=="report"?n:{...n,after:[...n.after,additions[additions.length-1].id]});
        edit(arrange([...next,...additions]),true,[...loose,...drafts]);
      }else{
        open(arrange(all),recipeTitle(choice));stageLoose(drafts);
      }
      select(additions[0].id);focusLoose(drafts[0]?.id||"");notify({panel:"node"});
    }catch(e){say((e as Error).message)}
  },[visible,registry.pending]);
  function suggestProject(){
    if(!project)return;
    const meta=project.checks?.inventory;
    const counts=[meta?.fastapi?"FastAPI":"",tr("扫描文件")+" "+project.files,tr("测试文件")+" "+project.summary.tests,tr("API 路由声明")+" "+(meta?.total??0),"HTTP "+(meta?.http.length??0)].filter(Boolean);
    const goal=counts.join(" · ")+"\n"+tr("根据项目摘要起草代码测试。没有现成测试时优先分析源码，列出仍需补充的业务依据。");
    describe(goal);respond("");propose(null);choose(false);notify({panel:"ai"});
  }
  async function generate(goal=prompt,profile=modelId) {
    if (!port) return;
    if(!paired && modelMissing(planning?.models,profile)) {
      say(tr("请先配置或选择可用模型。内容尚未发送。")); return;
    }
    busy(true);
    say("");
    propose(null);
    try {
      const sanitized=goal.trim().replace(/(?:https?:\/\/|(?:localhost|127\.0\.0\.1):\d+)[^\s，。！？、；「」“”<>"']+/gi,"[URL]");
      if(/(?:[a-z]:[\\/]|-----BEGIN |(?:password|passwd|api[_ -]?key|secret|token|密码|密钥)\s*[:=：]\s*\S+|bearer\s+\S+)/i.test(sanitized))throw Error(tr("请移除地址、账号、密钥等敏感信息"));
      const current=mode==="graph"?nodes:[];
      const graph=graphContext(current);
      const input = {prompt:sanitized,guided:true,...(graph?{graph}:{}),...(profile&&!paired?{profile}:{})};
      if(input.prompt.length>3000)throw Error(tr("请缩短需求至 3000 字以内"));
      const info = await port({ ...input, action: "flow_provider" }, code);
      if(!alive.current)return;
      if(!info.digest||!info.name)throw Error(tr("模型不可用"));
      const r = await port(
        { ...input, action: "flow_plan", approved: info.digest },
        code,
      );
      if (
        !Array.isArray(r.steps) ||
        !r.steps.length ||
        r.steps.length > 8 ||
        r.steps.some((k: Kind) => !kinds.includes(k) || k === "report" || k==="assertion" || k==="metric") ||
        typeof r.reason!=="string" || !Array.isArray(r.gaps) || r.gaps.some((v:unknown)=>typeof v!=="string") ||
        (r.questions!==undefined && (!Array.isArray(r.questions)||r.questions.length>3||r.questions.some((v:unknown)=>typeof v!=="string")))
      )
        throw Error("Invalid draft");
      if(!alive.current) return;
      const checked=applyProposal(current,{steps:r.steps,nodes:r.nodes});
      const normalized=graphContext(checked)!;
      setRounds(Number.isInteger(r.rounds)?r.rounds:0);
      remember(old=>[...old.slice(-9),[sanitized,r.reason,...(r.questions??[])].join("\n")]);
      if(r.audit)observe(old=>[...old,"AI · "+r.rounds+" · "+r.tools.join(", ")+" · "+r.audit]);
      choose(false);restoreProposal(undefined);
      propose({
        baseline:revision,
        steps: normalized.steps,
        nodes: normalized.nodes,
        reason: r.reason,
        questions: r.questions,
        gaps:r.gaps,
      });
    } catch (e) {
      say(tr(e instanceof Error?e.message:String(e))+" · "+tr("可继续手动选择步骤"));
      choose(true);
    } finally {
      busy(false);
    }
  }
  async function save() {
    if(ownership.error){workflowSettings();say(ownership.error);return}
    if(loose.some(d=>d.targets?.length)){focusLoose(loose.find(d=>d.targets?.length)!.id);notify({panel:"node"});say(tr("连线已保留，请补全并应用输入"));return}
    if(loose.length&&!await askConfirm(tr("未连接的输入仅保留在草稿中，继续保存已连接的计划？"), tr("保存新版本")))return;
    try {
      storeVersion();
      say(tr("版本已保存到本机"));
      return true;
    } catch (e) {
      say(String(e));
    }
  }
  function storeVersion() {
      const v = {
        id: crypto.randomUUID(),
        owner:snapshot(candidate,nodes,projectPath),
        taskId,
        goalRef: goalRef || undefined,
        suiteId: nodes.some(n=>n.kind==="suite") ? requiredSuite ?? suite?.id : undefined,
        name,
        nodes: parseSteps(nodes),
        date: new Date().toISOString(),
      };
      const list = [v, ...readStore<Version>(versionsKey)];
      ownership.commit();
      localStorage.setItem(versionsKey, JSON.stringify(list));
      window.dispatchEvent(new Event(changed));
      base(v);
      rename(v.name);
      markSaved(revision);
  }
  type Issue={id?:string;sourceId?:string;code:string;text:string;status:string;action:string;global?:boolean};
  function blocker(n:Step):Issue|undefined{
    const issue=(code:string,text:string,status:string,action:string,global=false):Issue=>
      ({id:n.id,code,text,status:tr(status),action:tr(action),global});
    if(pendingMigration(scope,n.kind))return issue("MIGRATION",available(n.kind),"等待迁移","查看迁移");
    if(n.kind==="report"&&!n.after.length)
      return issue("NO_OUTPUT",tr("请将所有测试节点连接到汇总报告"),"缺少输入","查看连接");
    if((n.kind==="assertion"||n.kind==="metric") && (n.after.length!==1||!nodes.some(a=>a.id===n.after[0] && a.kind==="ui")))
      return issue("NO_UI_SOURCE",tr("请连接一个 UI 巡检输出"),"缺少输入","查看连接");
    if(n.kind==="verification"){
      const gap=available(n.kind)||(!projectPath?tr("请选择本机工程目录"):!n.ref?tr("请完成联合验证配置并保存到节点"):"");
      return gap?issue("VERIFICATION",gap,"待配置","填写参数"):undefined;
    }
    if(n.quick){
      const gap=host.measure?quickGap(n):tr("本机快速测量需使用桌面端");
      return gap?issue("QUICK",gap,"待配置","填写参数"):undefined;
    }
    if(n.kind==="suite"){
      const source=n.inputs?.find(r=>r.kind==="project"), data=n.inputs?.find(r=>r.kind==="samples");
      const req=n.inputs?.find(r=>r.kind==="requirement")?.description;
      if(source&&(!project||source.code!==project.checks?.projectKey))return issue("SNAPSHOT",tr("请重新选择原工程，或在输入节点中更新工程快照。"),"快照不匹配","查看连接");
      if(data&&project&&!project.checks?.targets.length)return issue("DATA_TYPE",tr("未找到可补充整数边界样本的函数。"),"数据不适用","查看连接");
      if(project && (data&&(!suite?.examples||data.code!==suite.examples.samples)||suite?.examples&&req&&req!==suite.examples.requirement))
        return issue("SAMPLES",tr("请根据当前需求和测试数据重新核对并采用样本"),"待核对","选择检查方式");
    }
    const gap=available(n.kind);
    if(n.kind==="suite" && gap){
      if(!host.reviewProject)return issue("DESKTOP_ONLY",gap,"需要桌面端","查看说明");
      if(requiredSuite && requiredSuite!==suite?.id)return issue("PLAN_CHANGED",gap,"计划已变更","重新审查");
      if(!project)return issue("NO_PROJECT",gap,host.projectName?"待审查":"未选项目",host.projectName?"审查当前项目":"选择项目");
      if(project.summary.unmatchedNode)
        return issue("NO_EXECUTABLE_TESTS",gap,"未匹配入口","查看说明");
      if(!project.summary.tests&&project.summary.checked&&!project.checks?.saved)
        return issue("NO_EXECUTABLE_TESTS",tr("项目已识别，请选择源码分析或其他可用检查。"),"可分析","选择检查方式");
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
  function pendingInput(n:Step){return loose.find(d=>d.targets?.includes(n.id))}
  function problem(n:Step){return pendingInput(n)?tr("连线已保留，请补全并应用输入"):blocker(n)?.text||""}
  function configureInput(id:string,kind:InputKind){
    const draft=loose.find(d=>d.kind===kind&&d.targets?.includes(id));
    const ref=nodes.find(n=>n.id===id)?.inputs?.find(r=>r.kind===kind);
    focusLoose(draft?.id||ref?.id||"");select(id);
    requestInput(draft||ref?undefined:{id,kind});notify({panel:"node"});
  }
  function resolveIssue(issue:Issue){
    inspect(false);setConfirm(false);
    focusLoose("");requestInput(undefined);
    if(issue.global) {workflowSettings();return}
    if(issue.sourceId){focusLoose(issue.sourceId);notify({panel:"node"});return}
    if(issue.id&&(issue.code==="DATA_TYPE"||issue.code==="SNAPSHOT")){
      configureInput(issue.id,issue.code==="DATA_TYPE"?"samples":"project");return
    }
    select(issue.id||"");notify({panel:"node"});
    if(issue.code==="NO_PROJECT")void inspectProject(!!host.projectName);
    if(issue.code==="NO_SUPPORTED_FILES")void inspectProject(false);
  }
  function preflight(target?: string) {
    const issues:Issue[]=[];
    if(ownership.error)issues.push({code:"OWNER",text:ownership.error,status:tr("所属项目"),action:tr("选择项目"),global:true});
    for(const d of loose){
      if(!d.targets?.length)continue;
      const uses=nodes.filter(n=>d.targets?.includes(n.id)).map(n=>
        String(nodes.indexOf(n)+1).padStart(2,"0")+" · "+(n.alias||title(n.kind)));
      issues.push({sourceId:d.id,code:"INPUT",status:tr(inputLabels[d.kind]),action:tr("补全输入"),
        text:uses.join(", ")+" · "+tr("连线已保留，请补全并应用输入")});
    }
    const invalid=(text:string)=>issues.push({code:"PLAN",text,status:tr("待修正"),action:tr("返回画布")});
    let plan: Step[] = [];
    try {
      plan = executionPlan(nodes, target);
      if (plan.some(n => n.sample) && plan.filter(n=>n.kind!=="assertion"&&n.kind!=="metric").length !== 2)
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
      const field=el?.querySelector<HTMLElement>(".flow-inspector .input-editor[open] :is(input,textarea)[name=value], .flow-inspector .loose-form :is(textarea,input[name=value])")??el?.querySelector<HTMLElement>(".flow-inspector [data-missing=true]");
      field?.focus({preventScroll:true});
      field?.scrollIntoView({block:"nearest"});
    });
    return ()=>cancelAnimationFrame(frame);
  },[mode,signal]);
  function ownershipControl(){
    return <button type="button" className={button} onClick={workflowSettings}>
      {tr("所属项目")} · {ownership.label}
    </button>
  }
  function undoEdit(){
    if(!past.length||working)return;
    future([...redo,frame()]);restoreFrame(past[past.length-1]);history(past.slice(0,-1))
  }
  function redoEdit(){
    if(!redo.length||working)return;
    history([...past,frame()]);restoreFrame(redo[redo.length-1]);future(redo.slice(0,-1))
  }
  useEffect(()=>{
    if(!visible||mode!=="graph"||working)return;
    function shortcut(e:KeyboardEvent){
      if(editor.current?.closest("[hidden]")||e.defaultPrevented||!(e.ctrlKey||e.metaKey)||e.altKey||e.isComposing)return;
      if(e.target instanceof Element&&e.target.closest("input,textarea,select,[contenteditable]"))return;
      const key=e.key.toLowerCase();
      if(key!=="z"&&key!=="y")return;
      e.preventDefault();
      if(key==="y"||e.shiftKey)redoEdit();else undoEdit()
    }
    window.addEventListener("keydown",shortcut);
    return ()=>window.removeEventListener("keydown",shortcut)
  });
  function workflowSettings() {
    focusLoose(""); select(""); notify({panel:"node"});
  }
  const overview=mode==="graph" && !active ? preflight() : undefined;
  const audit = review ? preflight(debug) : undefined;
  function prepare(target?: string) {
    if(scanRef.current){say(tr("请等待扫描完成或取消扫描"));return}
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
      open([...remaining, end],r.taskName);
      identify(r.taskId||r.id);
      reference(r.goalRef || "");
      pinSuite(r.suiteId);
      resumedFrom(r.id);
      say(tr("仅恢复未派发且不依赖旧结果的步骤。请重新确认范围。"));
    } catch (e) {
      say(String(e));
    }
  }
  async function run() {
    if (!visible || !confirm || !review || working || scanRef.current || jobs.has(lock) || audit?.plan.some(n=>needsProbe(n)&&!probes[n.id])) return;
    inspect(false);
    const job = { id: crypto.randomUUID(), stopped: false, documentId:draftKey,taskId };
    jobs.set(lock, job);
    window.dispatchEvent(new Event(changed));
    const authorized = () =>
      !job.stopped && (!host.sessionActive || host.sessionActive());
    busy(true);
    say("");
    try {
      const sorted = check(debug);
      const projectSnapshot=snapshot(ownership.commit(),sorted,projectPath);
      const digest = await fingerprint({
        schema: 1,
        owner:projectSnapshot,
        scope,
        debug,
        nodes: sorted,
        ...(sorted.some(needsProbe)?{probes:Object.fromEntries(sorted.filter(needsProbe).map(n=>{
          const {digest,version}=probes[n.id];return [n.id,{digest,version}];
        }))}:{}),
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
        owner:projectSnapshot,taskName:name,
        retestOf:debug?undefined:retest,build,commit,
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
          ...readStore<Log>(logKey).filter((l) => l?.id !== record.id),
        ];
        localStorage.setItem(logKey, JSON.stringify(all));
        window.dispatchEvent(new Event(changed));
        update({ ...record });
        if(record.finished&&!record.debug) {
          trackComplete({...record});
          retry(undefined);
        }
      };
      for (const n of sorted) {
        if (!authorized()) break;
        if (n.kind!=="assertion" && n.kind!=="metric" && n.after.some((id) => record.items[id]?.state !== "done")) {
          put(n.id, {
            state: n.kind === "report" ? "review" : "skipped",
            note: tr("上游未完成或需复核"),
          });
          continue;
        }
        put(n.id, { state: "running", note: stepDriver(n) });
        let result: Proof;
        try {
          if (pendingMigration(scope, n.kind)) throw Error(tr("旧版已停用此节点，请先确认迁移"));
          if(n.kind==="metric"){
            result=extractMetric(record.items[n.after[0]],n.metric!);
          }else if (n.kind==="assertion") {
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
              explore:n.explore,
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
            if (n.explore&&preview.plan?.explore!==n.explore)throw Error(tr("请更新本机执行器以使用状态地图"));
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
            const map=r.report.state_map?.counts;
            if(n.explore&&!map)throw Error(tr("缺少状态地图证据"));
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
                (map?tr("状态地图")+" · "+tr("页面状态")+" "+map.states+" · "+tr("已执行交互")+" "+map.transitions+
                  " · "+tr("未验证控件")+" "+map.unverified+" · "+tr("范围外链接")+" "+map.outside+"\n":"")+
                tr("已验证控件") +
                " " +
                c.verified +
                "/" +
                c.discovered +
                " · " +
                tr("采集缺口") +
                " " +
                r.report.gaps.length + (input.toggles.length ? "\n"+r.report.runs.flatMap((g:TourRow)=>
                  g.nodes.flatMap((page:TourRow)=>[
                    ...(page.state.checks??[]).map((check:TourRow)=>{
                      const t=input.toggles.filter(a=>a.path===r.routes[page.page])[check.id];
                      return page.key+" · "+(t?actionLabel(t):"#"+check.id)+" · "+check.result+" · "+interaction(check);
                    }),
                    ...(typeof page.state.fresh_state==="boolean"?
                      [tr(page.state.fresh_state?"新会话与初始页面一致":"新会话未能核对初始状态")]:[]),
                  ])
                ).concat(r.report.gaps.map(gapText)).join("\n"):""),
            };
          } else if (n.kind === "suite") result = await suite!.run();
          else if(needsProbe(n)){
            const measured=await host.measure!(n,probes[n.id].digest,projectPath);
            if(!measured.proof)throw Error("Missing measurement");
            result=measured.proof;
          }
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
          observe(o=>[...o.slice(-19),title(n.kind)+" · "+tr(status[result.state])+" · "+proofSummary(result)]);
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
      jobs.delete(lock);
      window.dispatchEvent(new Event(changed));
      busy(false);
      setConfirm(false);
      inspect(false);
    }
  }
  const displaySettings = (n: Step) => {
    if(n.quick)return (n.url||tr("本机快速测量"))+"\n"+loadLabel(n.quick);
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
    n.kind==="metric"?"ui.v1 → "+n.metric+" · metric.v1":
    n.kind==="verification" ? (n.ref?(n.ref.startsWith("text:")?tr("AI 文本表单"):n.ref.startsWith("form:")?tr("连续表单验证"):n.url)+" · "+tr("计划已固定")+" "+n.ref.slice(0,10):tr("请完成联合验证配置并保存到节点")):
    n.quick ? quickSummary(n) :
    n.kind==="assertion" ? tr("问题数为零，至少验证交互次数")+" ≥ "+(n.minimum??0)
    : n.kind === "ui"
      ? (n.sample ? tr("离线故障样例") : n.url || tr("请填写本机网址")) +
        " · " +
        (n.mobile ? "Desktop + Mobile" : "Desktop") +
        " · " +
        (n.dark ? "Light + Dark" : "Light") +
        (n.explore?" · "+tr("状态地图")+" · "+tr("仅按登记路径探索"):"")+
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
  function supplement(value:string,send:boolean){
    if(send&&draft)restoreProposal({draft,prompt,target});
    const revised=prompt+"\n"+value.trim();
    describe(revised);respond("");followUp("");setTarget(goalUrl(revised)||target);propose(null);
    if(send)void generate(revised);
  }
  const ai = (
    <div className={guided&&mode==="start"?"wf-ai mission":"wf-ai"}>
      {guided&&mode==="start"&&<div className="intent-context">
        {folder&&<button type="button" onClick={()=>attachFolder("")} title={folder}>{folder} ×</button>}
        {target&&<button type="button" onClick={()=>setTarget("")}>{target} ×</button>}
        {documentNote&&<details><summary>{tr("本地参考资料")}</summary><pre>{documentNote}</pre></details>}
        <small>{tr("目录、网址附件和参考资料保留在本机。AI 起草会发送需求文字与能力摘要。")}</small>
      </div>}
      {guided&&mode==="start"&&documentNote&&<section className="plan-observation">
        <strong>{tr("本地提取")} · {fragments.length}</strong>
        <small>{tr(fragments.length?"选择公开内容作为待核对的输入。采用后将保存到本地草稿，不发送给模型。":"未识别可用的需求句或 input,expected 样本，可查看原文。")}</small>
        <div>{fragments.map((v,i)=><label key={i}>
          <input type="checkbox" checked={i===pickedFragment} onChange={()=>pickFragment(i===pickedFragment?undefined:i)}/>
          {v.kind==="samples"?tr("测试数据")+" · "+v.count+" · "+v.value:v.value}
        </label>)}</div>
      </section>}
      {mode==="graph"&&<small>{tr("调整时只附上步骤类型、依赖和视口，不发送节点内容或地址。")}</small>}
      <label>
        <Sparkles size={17} /> {tr("今天想测什么？")}
        <textarea
          rows={2}
          maxLength={3000}
          placeholder={tr("例如，先运行项目测试，再检查手机和桌面布局")}
          value={prompt} disabled={working}
          onChange={(e) => {
            describe(e.target.value);
            respond("");
            setTarget(goalUrl(e.target.value)||(target===goalUrl(prompt)?"":target));
            propose(null);restoreProposal(undefined);
          }}
        />
      </label>
      {paired && (
        <small>
          {tr(localOnly?"使用本机配置的模型。":"使用本机执行器配置的兼容模型。团队模型请使用浏览器业务计划。")}
        </small>
      )}
      {needsModel&&<div role="status" className="wf-model-needed">
        <Sparkles size={17}/><span>{tr("AI 起草需要可用模型。也可以手动添加步骤，继续本地测试。")}</span>
      </div>}
      <div className="wf-bar">
        {pairing}
        <button
          className={button}
          disabled={working}
          onClick={() => choose(!manual)}
        >
          {tr("手动选择步骤")}
        </button>
        {needsModel && planning?.settings ?
          <button type="button" className="button button-primary" disabled={working} onClick={planning.settings}>{tr("配置模型")}</button> :
        <button
          className="button button-primary"
          disabled={working || !port || !prompt.trim() || (!!paired && !code.trim())}
          onClick={()=>void generate()}
        >
          <Sparkles size={16} />
          {tr(working?"处理中":guided&&mode==="start"?"请 AI 起草计划":"AI 生成工作流")}
        </button>}
        {(!needsModel||!!planning?.models?.items.length)&&<ModelPicker id={modelId} onChange={pickModel} disabled={working}/>}
        {rounds>0&&<small>{tr("上次规划调用")} · {rounds}</small>}
        {!guided&&<button className={button} onClick={host.intent}>
          {tr("浏览器业务计划")}
        </button>}
      </div>
      {guided&&mode==="start"&&<>
        {!draft&&<div className="wf-bar mission-tools">
          <button className={button} disabled={working} onClick={()=>startNode("ui")}>{tr("检查网站")}</button>
          <button className={button} disabled={working} onClick={()=>startNode("suite")}>{tr("代码审查")}</button>
        </div>}
        {observations.length>0&&<div className="mission-results" role="status">{observations.slice(-5).map((s,i)=><p key={i}>{s}</p>)}</div>}
        {(turns.length>1||observations.length>5)&&<details><summary>{tr("会话记录")} · {turns.length+observations.length}</summary>
        {[...turns.slice(0,-1),...observations.slice(0,-5)].map((s,i)=><p key={i}>{s}</p>)}</details>}
        {!draft?.questions?.length&&<div className="wf-bar mission-follow">
          <input aria-label={tr("继续补充")} placeholder={tr("继续补充")} value={follow} onChange={e=>followUp(e.target.value)} maxLength={Math.max(0,2999-prompt.length)}/>
          <button className={button} disabled={working||!follow.trim()} onClick={()=>supplement(follow,false)}>{tr("补充到需求")}</button>
          {draft&&port&&<button className={button} disabled={working||!follow.trim()} onClick={()=>supplement(follow,true)}>{tr("补充并重新起草")}</button>}
        </div>}
      </>}
      {!working&&!draft&&fallback&&<button className={button} onClick={()=>{
        propose(fallback.draft);describe(fallback.prompt);setTarget(fallback.target);restoreProposal(undefined);choose(false);say("");
      }}>{tr("恢复上次草案")}</button>}
      {manual&&<div className="wf-box manual-steps">
        <p>{tr("按执行顺序添加步骤，缺少条件时可先保存草案。")}</p>
        <div className="wf-bar">
        {(["ui","suite","performance","regression"] as Kind[]).map(k=><button key={k} className={button}
          disabled={(draft?.steps.length??0)>=8}
          onClick={()=>{
            try{
              const base=draft?.steps??(mode==="graph"?graphContext(nodes)?.steps:undefined)??[];
              if(base.length>=8)throw Error("AI 最多调整 8 个测试步骤，请手动编辑");
              const properties=draft?.nodes;
              propose({steps:[...base,k],reason:tr("手动选择步骤"),gaps:draft?.gaps??[],
                ...(properties?{nodes:[...properties,{after:[base.length-1]}]}:{}),
                ...(draft?.localLoad&&k!=="performance"?{localLoad:draft.localLoad}:{})});
            }catch(e){say(tr((e as Error).message))}
          }}>
          + {title(k)}</button>)}
          <button className={button} onClick={()=>propose(null)}>{tr("清空步骤")}</button>
        </div>
      </div>}
      {draft && (
        <div className="wf-box proposal-preview">
          <div className="proposal-heading"><strong>{tr("计划草案")} · {draft.steps.length}</strong><small>{tr("尚未执行")}</small></div>
          <p>{draft.reason}</p>
          <Recommendations steps={draft.steps} properties={draft.nodes} quick={!!host.measure}/>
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
              <div className="wf-bar">
                <button className={button} disabled={working||!answer.trim()} onClick={()=>supplement(answer,false)}>{tr("补充到需求")}</button>
                {port&&<button className="button button-primary" disabled={working||!answer.trim()} onClick={()=>supplement(answer,true)}>{tr("补充并重新起草")}</button>}
              </div>
            </section>
          )}
          {draft.steps.includes("regression")&&<p>{tr("选择已批准场景并核对构建版本")} · {assets?.filter(a=>a.kind==="regression").length??0}</p>}
          {draft.steps.includes("ui")&&port&&<section className="plan-observation">
            <strong>Playwright · Chromium</strong>
            <small role="status">{browserProbe||tr("仅启动本地空白页验证浏览器，不访问测试目标。")}</small>
            <button type="button" className={button} disabled={working||probing||!!paired&&!code.trim()} onClick={()=>void checkBrowser()}>{tr(probing?"处理中":"启动浏览器自检")}</button>
          </section>}
          {draft.steps.includes("ui") && (mode!=="graph"||!nodes.some(n=>n.kind==="ui")) && (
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
          {draft.steps.includes("suite") && mode==="start" && host.reviewProject && <div className="wf-bar">
            <small>{tr(folder?"采用后扫描已选目录，核对测试入口与可用检查。":"可先选择工程目录，采用后再扫描。")}</small>
            {planning?.pick&&<button className={button} onClick={async()=>{
              try{const path=await planning.pick?.();if(path)attachFolder(path)}catch(e){say(String(e))}
            }}>{tr(folder?"更换项目":"选择目录")}</button>}
          </div>}
          {draft.steps.includes("performance")&&host.measure&&<section className="plan-observation">
            <strong>k6 · {tr("本机快速测量")}</strong>
            <small>{tr("在节点中核对地址、响应关键字、并发、时长、P95 和失败率。预检将验证引擎。")}</small>
            {mode==="start"&&draft.steps.filter(k=>k==="performance").length===1&&
              <button className={button} type="button" onClick={()=>{
                propose({...draft,localLoad:draft.localLoad?undefined:{...step("performance",0),url:!draft.steps.includes("ui")&&localURL(target.trim())?target.trim().replace("://localhost","://127.0.0.1"):"",quick:{...initialProfile}}});
              }}>{tr(draft.localLoad?"清除本机参数":"填写本机参数")}</button>}
          </section>}
          {draft.localLoad&&<div className="plan-load">
            <QuickSettings node={draft.localLoad} patch={patch=>propose({...draft,localLoad:{...draft.localLoad!,...patch}})}/>
            <small role="status">{quickGap(draft.localLoad)||quickSummary(draft.localLoad)}</small>
          </div>}
          {draft.steps.includes("performance") && (host.measure?<p>{tr(localOnly?"请在性能节点配置本机测量":"请在性能节点选择本机测量或团队已批准的场景")}</p>:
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

          {[...new Set([...draft.gaps,...draft.steps.map(k=>(k==="performance"&&host.measure)||(k==="suite"&&folder&&mode==="start")?"":available(k)).filter(Boolean)])].map((g, i) => (
            <p key={i}>⚠ {g}</p>
          ))}
          {mode === "graph" && (
            <small>{tr("原有步骤")} · {nodes.filter(n=>n.kind!=="report").map(n => title(n.kind)).join(" · ")}</small>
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
          {draft.steps.filter(k=>k==="ui").length>1&&<p role="alert">{tr("草案包含多个网页节点。若仅检查不同视口，请合并为一个节点。")}</p>}
          {draft.steps.every(k=>k==="ui")&&draft.steps.length>1&&draft.nodes?.every(n=>!n.after.length)&&nodes.filter(n=>n.kind==="ui").length<=1&&
            <button className={button} onClick={()=>propose({...draft,steps:["ui"],nodes:[{after:[],mobile:draft.nodes?.some(v=>v.mobile),dark:draft.nodes?.some(v=>v.dark)}]})}>{tr("合并为同一页面的视口检查")}</button>}
          <small>{tr("核对节点依赖、范围与授权。已有视口检查会保留。")}</small>
          <button
            className="button button-primary"
            onClick={() => {
              if(draft.baseline!==undefined&&draft.baseline!==revision){say(tr("工作流已变化，请重新起草"));return}
              let next:Step[];
              try{next=applyProposal(mode==="graph"?nodes:[],draft)}
              catch(e){say(tr((e as Error).message));return}
              for(const n of next)if(host.measure&&n.kind==="performance"&&!n.ref&&!n.quick&&!nodes.some(v=>v.id===n.id))n.quick={...initialProfile};
              if(draft.localLoad&&mode==="start"){
                const load=next.find(n=>n.kind==="performance");
                const missing=quickGap(draft.localLoad);
                if(missing||!load){say(missing||tr("请核对并发、时长和验收范围"));return}
                load.quick=draft.localLoad.quick;load.url=draft.localLoad.url;
              }
              if (target.trim() && (mode !== "graph"||!nodes.some(n=>n.kind==="ui"))) {
                const first = next.find((n) => n.kind === "ui");
                if (first) {
                  if (
                    !/^http:\/\/127\.0\.0\.1(:\d{1,5})?(\/[a-zA-Z0-9._\/-]*)?$/.test(
                      target.trim().replace("://localhost","://127.0.0.1"),
                    )
                  ) {
                    say(tr("请核对本机地址和配对码"));
                    return;
                  }
                  if(first.inputs?.some(r=>r.kind==="target"||r.kind==="dataset")){
                    say(tr("已绑定输入，请先解除引用再替换目标。"));return;
                  }
                  first.url = target.trim().replace("://localhost","://127.0.0.1");
                  first.sample = false;
                  first.resources = "";
                  first.actions=undefined; first.pages=undefined;
                }
              }
              if (mode === "graph") {
                const same=JSON.stringify(graphContext(nodes))===JSON.stringify(graphContext(next));
                if(same){propose(null);say(tr("步骤和参数未变化，已保留当前执行记录。"))}
                else edit(next.length===nodes.length?next:arrange(next));
                focusLoose("");select(next[0].id); notify({panel:"node"});
              } else acceptStart(next);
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
    const issue = statusOf(r) !== "done";
    return (
    <div className="wf-box">
      <div className="flow-summary">
        <strong>{r.debug ? tr("局部结果不能替代完整回归。") : tr("工作流")}</strong>
        <span aria-live="polite">{complete}/{count} · {complete!==count ? tr("尚未完成") : issue ? tr("待复核") : tr("已完成")}</span>
        {verdicts.length>0 && <small className="flow-verdict">
          {tr(r.plan?.some(needsProbe)?"指标与断言":"UI 验收断言")} · {verdicts.map((v,i)=><b key={i} data-result={v.verdict}>{v.verdict} </b>)}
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
          {r.labels[id]!=="report"&&nextCheck(item)&&<div className="wf-guidance">
            <small>{tr(nextCheck(item))}</small>
            {log?.id===r.id&&!working&&nodes.some(n=>n.id===id)&&<button className={button}
              type="button" onClick={()=>{select(id);focusLoose("");notify({panel:"node",evidence:true});}}>
              {tr("查看节点证据")}
            </button>}
          </div>}
          {item.detail && <div className="flow-result-detail">{item.detail}</div>}
          {host.localTools&&item.professional&&<EvidenceReader key={JSON.stringify([r.id,projectPath,item.hash])}
            root={projectPath||""} item={item} tools={host.localTools}/>}
          {item.output && <details><summary>UI · {tr("截图索引")} · {item.output.images.length}</summary>
            {item.id&&<ProofImages ticket={item.id} images={item.output.images}/>}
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
      {previousRun?.id===r.id&&!working&&<button className={button} onClick={()=>{retry(r.id);prepare()}}>
        {tr("预览完整复测")}
      </button>}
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
            aria-label={tr(mode==="ui"?"返回工作流":"返回测试方式")}
            onClick={() => {
              if(scanRef.current)stopScan();
              show(mode==="ui"?"graph":"start");
              say("");
              if(!guided && mode!=="ui"){propose(null);pair("");}
            }}
          >
            <ArrowLeft size={16} className="back-icon"/>
            <span className="back-label">{tr(mode==="ui"?"返回工作流":"返回测试方式")}</span>
          </button>
        )}
      </header>
      {scan && <div role="status" className="scan-progress">
        <div><strong>{tr(({files:"扫描项目文件",static:"检查 Python 代码风险",dependencies:"分析依赖与历史记录",plan:"整理测试计划",syntax:"检查源文件语法",select:"选择项目目录"} as Record<string,string>)[scan.stage]||"整理测试计划")}</strong>
        <small>{tr("扫描文件")} {scan.count} · {tr("跳过")} {scan.skipped} · {elapsed}s</small>
        <progress aria-label={tr("扫描项目文件")}/></div>
        <button className={button} onClick={stopScan}>{tr("取消扫描")}</button></div>}
      {mode==="start"&&!!recoverable.length&&<details className="wf-resume">
        <summary>{tr("会话草稿")} · {recoverable.length}</summary>
        {recoverable.filter(d=>!otherDocuments.includes(d.id)).map(d=><div key={d.id}><button onClick={()=>restoreDraft(d.id)}>{d.name} · {new Date(d.time).toLocaleString()} ↗</button>
        <button onClick={()=>{sessionStorage.removeItem(d.id);setRecoverable(prev=>prev.filter(v=>v.id!==d.id))}}>{tr("删除草稿")}</button></div>)}</details>}
      {mode==="start"&&<div className="px-context"><Boxes size={16}/>{index.current?.name||tr("全部项目")}
        {!index.current&&<button type="button" onClick={()=>index.activate("",{page:"spaces"})}>{tr("管理项目")} →</button>}</div>}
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
              {lastProject && receiptOwner && <small>{tr("所属项目")} · {index.projects.find(p=>p.id===receiptOwner)?.name}</small>}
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
              {library&&<TemplateLibrary close={()=>setLibrary(false)} personal={savedRows.map(({row,version:v})=>({
                id:v.id,name:row.name||v.name,time:new Date(v.date).toLocaleString(),
                route:v.nodes.map(n=>title(n.kind)).join(" → "),
                use:()=>{try{fromTemplate(v.nodes,v.name+" · "+tr("副本"))}catch(e){say(String(e))}}
              }))}/>}
              {!library&&ai}
              <ExtensionMenu/>
              {!guided&&!library && <><div className="wf-bar">
                <h2>{tr("测试类型")}</h2>
                <button className={button} onClick={()=>setLibrary(true)}>{tr("模板库")}</button>
                <button className={button} onClick={()=>open(chain([]))}>＋ {tr("空白工作流")}</button>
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
                  .filter((k) => k !== "report" && k!=="assertion" && k!=="metric" && (!localOnly || k!=="regression"))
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
                        <small>{k==="performance"&&host.measure?tr(localOnly?"本机负载与稳定性观测":"本机负载与稳定性观测 · 团队性能回归"):available(k) || tr(catalog[k].detail)}</small>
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
                <h2 className="my-flows">{tr("我的工作流")}</h2>
                <input ref={templateFile} type="file" hidden style={{display:"none"}} accept=".json"
                  onChange={e => {
                    const file = e.currentTarget.files?.[0];
                    e.currentTarget.value = "";
                    void importFile(file);
                  }}/>
                <button type="button" className={button} onClick={() => templateFile.current?.click()}>
                  <FileText size={14}/> {tr("导入模板")}
                </button>
                <button className={button} onClick={() => index.go({page:"ai"})}>
                  {tr("查看全部任务")} <ArrowRight size={14}/>
                </button>
              </div>
              {!savedRows.length && (
                <p>{tr("保存工作流后，可在这里重新打开任一版本。")}</p>
              )}
              {savedRows.map(({row,version:v,profile}) => (
                <button
                  className="wf-row wf-saved"
                  key={v.id}
                  onClick={() => row.project === index.id ? open(v.nodes, v.name, v) : index.open(row, "new")}
                >
                  <Workflow size={18}/>
                  <span>
                    <strong>{row.name || v.name}</strong>
                    <small>{[!index.id && profile && profile.name+" · "+profile.id.slice(0,8),
                      v.goalRef, v.nodes.map(n => title(n.kind)).join(" → ")].filter(Boolean).join("  /  ")}</small>
                  </span>
                  <small>{new Date(v.date).toLocaleString(document.documentElement.lang || "zh-CN",
                    {dateStyle:"short",timeStyle:"short",hour12:false})} · {v.id.slice(0,8)}</small>
                  <ArrowRight size={15}/>
                </button>
              ))}
              {index.info.broken > 0 && <p role="status" className="notice notice-warning">
                {tr("部分本地记录无法读取，已保留原数据。")}
              </p>}
              <div className="wf-bar">
                <h2>{tr("工作流运行记录")}</h2>
                <button className={button} onClick={() => index.go({page:"evidence"})}>
                  {tr("查看全部报告")} <ArrowRight size={14}/>
                </button>
              </div>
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
                <button type="button" className="wf-project-badge" onClick={workflowSettings}
                  title={tr("所属项目")+" · "+ownership.label} aria-label={tr("所属项目")+" · "+ownership.label}>
                  {ownership.badge}
                </button>
                <input
                  maxLength={80}
                  aria-label={tr("工作流名称")}
                  placeholder={tr("工作流名称")}
                  {...nameProps}
                />
                <button className={button} onClick={exportFile}>
                  {tr("导出模板")}
                </button>
                <button className={button} disabled={!!scan} onClick={save}>
                  {tr("保存新版本")}
                </button>
                <button
                  className={button}
                  disabled={!past.length}
                  onClick={undoEdit}
                >
                  <Undo2 size={16} />
                  {tr("撤销")}
                </button>
                <button
                  className={button}
                  disabled={!redo.length}
                  onClick={redoEdit}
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
                sourceId={looseId} projectName={project?.name} projectHash={project?.checks?.projectKey}
                loose={loose} compose={composeInput} attachInput={(from,to,old)=>{try{attachInput(from,to,old)}catch(e){say(tr(e instanceof Error?e.message:String(e)))}}}
                cut={cut} positions={positions} duplicate={duplicate} measure={!!host.measure}
                removeNode={id=>{
                  if(!nodes.some(n=>n.id===id))dropSource(id);
                  else if(!nodes.some(n=>n.id===id&&catalog[n.kind].protected)){
                    edit(nodes.filter(n=>n.id!==id).map(n=>({...n,after:n.after.filter(v=>v!==id)})));select("");
                  }
                }}
                moveNodes={(list,points)=>{edit(list);placeInputs(points)}}
                nodes={nodes}
                active={active}
                openInput={configureInput}
                problem={problem}
                nodeHint={n=>n.kind==="suite"||n.kind==="verification"?projectPath:undefined}
                nodeStatus={n=>n.kind==="suite"&&scan?tr("扫描中"):pendingInput(n)?tr("待应用输入"):blocker(n)?.status || (impacted.has(n.id)?tr("需重新验证"):undefined) || (n.kind==="suite" && suite?.method ?
                  tr(({analysis:"源码分析",logic:"函数逻辑检查",syntax:"仅语法",saved:"独立规则",examples:"补充样本",document:"文档示例"})[suite.method]):tr("已配置"))}
                localOnly={localOnly} recent={localOnly?recent.filter(k=>k!=="regression"):recent}
                wire={wire}
                working={working}
                select={id=>{focusLoose("");select(id)}}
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
                templates={close=><TemplateLibrary append close={close} personal={versions.map(v=>({
                  id:v.id,name:v.name,time:new Date(v.date).toLocaleString(),
                  route:v.nodes.map(n=>title(n.kind)).join(" → "),
                  use:()=>{close();insert(v,true)},
                  configured:()=>{close();insert(v)}
                }))}/>}
                viewEvidence={id=>{focusLoose("");select(id);notify({panel:"node",evidence:true})}}
                error={say}
                inspector={(close,showLog)=>selectedInput?<LooseEditor key={selectedInput.id} item={selectedInput} nodes={nodes} target={selected}
                  unsupported={!!project&&!project.checks?.targets.length}
                  projectPanel={host.reviewProject?<div className="project-path">
                    {project&&<><strong>{project.name}</strong><code>{project.root}</code><small>{project.checks?.inventory?.fastapi?"FastAPI · ":""}{tr("API 路由声明")} · {project.checks?.inventory?.total??0}</small></>}
                    <button type="button" disabled={!!scan} onClick={()=>inspectProject(false)}>{tr(project?"更换项目":"选择项目并审查")}</button>
                    {ownershipControl()}
                    {project?.summary.checked?<button type="button" onClick={analysisPlan}>{tr("生成源码分析工作流")}</button>:null}
                    {project&&<button type="button" onClick={suggestProject}>{tr("用项目摘要起草计划")}</button>}
                  </div>:<p>{tr("本地代码审查需使用桌面端。")}</p>}
                  update={d=>{stageLoose(prev=>prev.map(i=>i.id===d.id?d:i));setConfirm(false);inspect(false)}}
                  connect={id=>attachInput(selectedInput.id,id,undefined,true)} close={()=>focusLoose("")}
                  remove={()=>editDraft(loose.filter(i=>i.id!==selectedInput.id))}/>:currentSource?
                  <><header className="node-header"><strong>{tr(inputLabels[currentSource.ref.kind])}</strong><button aria-label={tr("关闭")} onClick={()=>focusLoose("")}><X size={16}/></button></header>
                    <div className="node-scroll">
                    <InputPanel key={currentSource.ref.id} fixed={currentSource.ref.kind} project={project?.checks?.projectKey} selectProject={()=>inspectProject(false)} node={currentSource.node} nodes={nodes} edit={edit} goal={goalRef}/>
                    {currentSource.uses.map(v=><button key={v.id} className={button} onClick={()=>{focusLoose("");select(v.id);requestInput(undefined)}}>{title(v.kind)} · {nodes.indexOf(v)+1} ↗</button>)}
                    </div><footer className="node-footer"><button className="node-delete" onClick={()=>dropSource(currentSource.ref.id)}>{tr("删除节点")}</button><button className={button} onClick={()=>focusLoose("")}>{tr("返回")}</button></footer></>:active ?
                  <NodeInspector configureInput={kind=>configureInput(active.id,kind)} key={active.id} node={active} nodes={nodes} signal={signal}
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
                        <InputPanel project={project?.checks?.projectKey} selectProject={()=>inspectProject(false)} key={active.kind==="suite"?project?.summary.audit:active.id} node={active} nodes={nodes} goal={goalRef} request={inputRequest} edit={edit}/>
                        {pendingMigration(scope,active.kind) ? (
                          <section role="alert">
                            <p>{tr("旧版已停用此节点，请先确认迁移")}</p>
                            <button className={button} onClick={async ()=>{
                              if(!await askConfirm(title(active.kind)+" · "+tr("清除此设备上该类型的旧停用标记？所有相关计划仍需单独确认执行。"), tr("确认迁移"))) return;
                              try {
                                clearLegacyStop(scope,active.kind);
                                refreshMigration(v=>v+1); inspect(false); setConfirm(false);
                              } catch(e){ say(String(e)); }
                            }}>{tr("确认迁移")}</button>
                          </section>
                        ) : active.kind==="verification" ? host.localTools?
                          <VerificationSettings key={JSON.stringify([active.id,projectPath,active.ref])}
                            node={active} tools={host.localTools} root={projectPath||""}
                            select={()=>inspectProject(false)} patch={value=>change(active.id,value)}/>:
                          <div className="wf-local"><FormSequenceSettings key={active.id+active.ref} node={active}
                            patch={value=>change(active.id,value)}/></div> : active.kind==="suite" ? (
                          <div className="wf-project-review"><fieldset disabled={!!scan} className="scan-field">
                            {folders.length>0&&<label>{tr("工程目录")}<select value={folders.find(t=>t.value===projectPath)?.id||""} onChange={e=>{
                              const t=folders.find(t=>t.id===e.target.value);if(t)void inspectProject(false,false,t.value)
                            }}><option value="">{tr("选择工程目录")}</option>
                              {folders.map(t=><option key={t.id} value={t.id}>{t.name} · {t.environment}</option>)}</select></label>}
                            {requiredSuite && requiredSuite!==suite?.id && <div className="node-issue" role="alert">
                              {tr("项目计划已变化，请重新审查项目。")}
                              <p>{tr("原计划")} · {requiredSuite.slice(0,10)}{suite && " → "+suite.id.slice(0,10)}</p>
                              {project && tr("请在下方重新选择测试方式，核对后再授权。")}
                            </div>}
                            {ownershipControl()}
                            {project?<ProjectMethods key={JSON.stringify([project.summary.audit,active.id,active.inputs])} suggestPlan={suggestProject} inputs={active.inputs} createPlan={analysisPlan} extract={()=>{if(project.checks)edit(nodes.map(n=>n===active?bindInput(n,{id:crypto.randomUUID(),kind:"project",code:project.checks!.projectKey,version:1},n):n))}} project={project} plan={requiredSuite && requiredSuite!==suite?.id ? undefined : suite} choose={chooseMethod}
                              busy={busy} refresh={()=>inspectProject(false,true)} replace={()=>inspectProject(false)} prepare={()=>prepare()}/>:
                              host.reviewProject ? <>
                                {host.projectName && <><strong>{host.projectName}</strong><code>{host.projectRoot}</code>
                                  <button className={button} onClick={()=>inspectProject(true)}>{tr("审查当前项目")} · {host.projectName}</button></>}
                                <button data-missing={!host.suite} className={button} onClick={()=>inspectProject(false)}>{tr("选择项目并审查")}</button>
                                <small>{tr("项目审查将读取所选目录、检查 Python 和 JSON 语法、识别测试缺口。不会自动运行项目代码。")}</small>
                              </>:<p>{tr("本地代码审查需使用桌面端。")}</p>}
                            {nodes.filter(n=>n.kind==="suite").length>1&&<small>{tr("本工作流的代码节点共用同一项目和检查方式。")}</small>}
                          </fieldset></div>
                        ) : null}
                        {active.kind==="performance"&&(host.measure||active.quick)&&<>
                          {!localOnly && <label>{tr("测试模式")}<select value={active.quick?"quick":"team"}
                          onChange={e=>change(active.id,{quick:e.target.value==="quick"?{...initialProfile}:undefined,url:"",ref:"",inputs:active.inputs?.filter(r=>r.kind!=="target")})}>
                          <option value="quick">{tr("本机快速测量")}</option><option value="team">{tr("团队性能回归")}</option></select></label>}
                          {localOnly&&!active.quick&&<button className={button} onClick={()=>change(active.id,{quick:{...initialProfile},url:"",ref:"",inputs:active.inputs?.filter(r=>r.kind!=="target")})}>{tr("本机快速测量")}</button>}
                          {active.quick&&<QuickSettings node={active} patch={patch=>change(active.id,patch)}/>}
                          {active.quick?.profile&&host.reviewProject&&<details className="wf-local">
                            <summary>{tr("关联本地工程（可选）")}</summary>
                            <small>{projectPath||tr("若要交给 Agent 复核，请在测试前选择 Git 工程根目录。")}</small>
                            <button type="button" className={button} onClick={()=>inspectProject(false)}>{tr("选择工程目录")}</button>
                          </details>}</>}
                        {((paired && active.kind==="ui") || (active.kind==="performance"&&!active.quick) || active.kind==="regression") &&
                          <button className="node-settings-link" onClick={workflowSettings}><Settings2 size={14}/>
                            {tr(active.kind==="ui"?"执行器配对":"构建版本")} · {tr("工作流属性")}
                          </button>}
                        {active.kind === "ui" && (
                          <>
                            {active.inputs?.some(r=>r.kind==="target")?
                              <button type="button" className={button} onClick={()=>requestInput({id:active.id,kind:"target"})}>{tr("编辑共享目标")}</button>:<>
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
                            </>}
                            {!active.sample&&<div className="wf-map-mode">
                              <label><input type="checkbox" checked={!!active.explore}
                                disabled={!!active.actions?.length||(active.pages?.length??0)>7}
                                onChange={e=>change(active.id,{explore:e.target.checked?"state-v1":undefined})}/>
                                {tr("状态地图")}</label>
                              <small>{tr(active.explore?
                                "最多 128 页。检查数字、文本边界、标签切换与滑块拖动。只读探索，交互需确认。":
                                "大范围探索与可逆交互。切换模式前请移除已选交互并保留最多 8 页。")}</small>
                            </div>}
                            {!active.sample && port && (
                              <DiscoverControls key={JSON.stringify([active.id,active.url,offer?.ticket])}
                                disabled={!active.url||!!available("ui")||!!paired&&!code.trim()}
                                discover={labels=>discoverResources(active,labels)}/>
                            )}
                            {offer?.id===active.id&&!validOffer&&!active.sample&&<small role="status">{tr("范围已改变，请重新发现页面与控件。")}</small>}
                            {!active.sample && <ScopePicker node={active} port={port} code={code}
                              offer={validOffer}
                              change={patch=>change(active.id,patch)} />}
                            <div className="node-switches">{catalog.ui.switches.map(
                              ({key:k,label}) => (
                                <label key={k}>
                                  <input
                                    type="checkbox"
                                    checked={active[k]}
                                    disabled={!!active.explore&&(k==="sample"||
                                      (active.pages?.length??0)>19||(active.actions?.length??0)>10)}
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
                        {active.origin&&<small className="ext-ref">{tr("来源模板")} · {active.origin.split("#")[0]}</small>}
                        {active.kind==="metric"&&<label>{tr("提取巡检指标")}
                          <select value={active.metric} onChange={e=>change(active.id,{metric:e.target.value as Metric})}>
                            {metrics.map(m=><option key={m} value={m}>{m}</option>)}
                          </select>
                          <small>{tr("从本轮 UI 证据提取一个数值，不作判定")}</small>
                        </label>}
                        {active.kind==="assertion" && <>
                          {active.inputs?.some(r=>r.kind==="criterion")?
                            <button type="button" className={button} onClick={()=>requestInput({id:active.id,kind:"criterion"})}>{tr("编辑验收依据")}</button>:
                          <label>{tr(catalog.assertion.minimum.label)}
                            <input type="number" min={catalog.assertion.minimum.min} max={catalog.assertion.minimum.max} value={active.minimum??0}
                              onChange={e=>{const minimum=e.target.valueAsNumber;
                                if(Number.isInteger(minimum)&&minimum>=catalog.assertion.minimum.min&&minimum<=catalog.assertion.minimum.max) change(active.id,{minimum});
                              }}/>
                          </label>}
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
                        {!active.quick && (active.kind === "performance" ||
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
                      {ownership.fields(()=>{inspect(false);setConfirm(false)})}
                      <label>{tr("工作流名称")}<input maxLength={80} {...nameProps}/></label>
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
                        (n.kind === "performance" && !n.quick) || n.kind === "regression",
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
                  {!!retest&&!debug&&<p className="wf-retest">
                    {tr("复测来源")} · {retest.slice(0,8)} · {tr("本次将重新执行全部步骤，不复用历史结果。")}
                    {impacted.size>0&&<small>{tr("受影响步骤")} · {nodes.filter(n=>impacted.has(n.id)).map(n=>n.alias||title(n.kind)).join(" → ")}</small>}
                  </p>}
                  {!audit.issues.length && audit.plan.some(n=>needsProbe(n)&&!probes[n.id]) && <p role="status">{probeError||tr("正在核对本机范围…")}
                    {probeError&&<button type="button" className={button} onClick={()=>{setConfirm(false);tryProbe(i=>i+1)}}>{tr("重新检查")}</button>}</p>}
                  {!audit.issues.length && !audit.plan.some(n=>needsProbe(n)&&!probes[n.id]) && <>
                  <strong>{name}</strong>
                  <button type="button" className="wf-review-owner" onClick={()=>{inspect(false);setConfirm(false);workflowSettings()}}>
                    <Boxes size={15}/>{tr(ownership.create?"确认后创建项目":"所属项目")} · {candidate?.name} <Settings2 size={14}/>
                  </button>
                  {loose.length>0&&<p>{tr("未连接的输入不参与执行")} · {loose.length}</p>}
                  {snapshot(candidate,audit.plan,projectPath)?.targets.map(t=><p key={t.id}>{t.name} · {t.environment} · {t.value}</p>)}
                  {audit.plan.map((n) => (
                    <div className="wf-reviewed-node" key={n.id}>
                      <strong>{title(n.kind)} · {stepDriver(n)}</strong>
                      {settings(n) && <> · {settings(n)}</>}
                      {needsProbe(n)&&<small>{probes[n.id]?.version} · {probes[n.id]?.digest.slice(0,12)}</small>}{" "}
                      {probes[n.id]?.review&&<span className="wf-local-scope">{probes[n.id].review}</span>}
                      {n.inputs?.map(r=><small key={r.id} className="in-review">{tr(inputLabels[r.kind])} · v{r.version} · {tr(inputUsage[r.kind])} · {valueOfInput(n,r)}</small>)}
                      {n.kind==="ui" && !n.sample && !!n.actions?.length &&
                        <span className="wf-approved-actions">
                          {n.actions.map(v=><small key={v}>{actionLabel(JSON.parse(v))}</small>)}
                          {n.actions.some(v=>JSON.parse(v).kind) && <small>{tr(recoveryNote)}</small>}
                        </span>}
                      {n.kind === "suite" ? (
                        <span className="wf-cases">{[projectPath,suite?.detail].filter(Boolean).join("\n")}</span>
                      ) : (
                        assets?.find((a) => a.id === n.ref)?.detail
                      )}
                      {probes[n.id]?.scope&&<details className="wf-local"><summary>{tr("完整计划")}</summary>
                        <pre>{probes[n.id].scope}</pre></details>}
                    </div>
                  ))}
                  <label>
                    <input
                      type="checkbox"
                      checked={confirm}
                      onChange={(e) => setConfirm(e.target.checked)}
                    />
                    {audit.plan.some(n=>n.kind==="verification"&&n.ref.startsWith("text:"))
                      ?tr("我已审核全部节点及样本，允许按列出的范围调用模型、运行可信适配器并写入受管副本。")
                      :audit.plan.some(n=>n.kind==="verification"&&n.ref.startsWith("form:"))
                      ?tr("我已审核全部节点，允许本机运行可信适配器并在受管副本执行所列写入，包括计划中明确列出的删除。")
                      :suite?.method && suite.method!=="document" &&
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
                  {!project && !debug && !nodes.some(n=>n.inputs?.length || n.explore || n.pages?.length || n.actions?.length) && port &&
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
      {activeJob && jobs.get(lock)?.documentId===draftKey && (
        <button
          className={button}
          onClick={() => {
            const job = jobs.get(lock);
            if (!job || job.id!==activeJob)return;
            job.stopped = true;
            say(tr("已停止派发后续步骤，已提交的任务仍可能运行。"));
          }}
        >
          {tr("停止后续步骤")}
        </button>
      )}
    </section>
  );
}

function ScopePicker({node,offer,change,port,code}:{
  node:Step; offer?:Inventory; port?:TourPort|null;code:string;
  change:(patch:Partial<Step>)=>void;
}) {
  const large=!!node.explore&&!node.dark&&!node.mobile;
  const pageCap=large?127:node.explore?19:7;
  const actionCap=large?120:10;
  const budget=node.explore?120:12;
  const additions=offer?.pages.filter(p=>!node.pages?.includes(p)).slice(0,pageCap-(node.pages?.length??0))??[];
  const actions=node.actions??[];
  const selected:TourRow[]=actions.map(v=>JSON.parse(v));
  const used=selected.reduce((n,t)=>n+(t.repeat??1),0);
  function update(index:number,patch:TourRow){
    change({actions:actions.map((v,i)=>i===index?JSON.stringify({...selected[i],...patch}):v)});
  }
  function move(index:number,direction:number){
    const next=actions.slice();
    const target=index+direction;
    [next[target],next[index]]=[next[index],next[target]];
    change({actions:next});
  }
  return <div className="flow-candidates">
    {node.explore&&<small>{tr("范围上限")} · {pageCap+1} {tr("页")} · {actionCap} {tr("交互")} · {tr("每页最多 10 项交互")}</small>}
    {offer&&<DiscoverySummary offer={offer} limit={actionCap}
      pages={[node.url&&localURL(node.url)?new URL(node.url).pathname:"/",...node.pages??[]]}
      adopt={actions.length?undefined:values=>{
      change({actions:values})
    }}/> }
    {node.explore&&!!additions.length&&<button type="button" className="button button-secondary"
      onClick={()=>change({pages:[...node.pages??[],...additions]})}>
      {tr("加入候选页面并重新核对")} · {additions.length}</button>}
    {!!offer?.paths.length&&<details className="wf-route-list" open={!node.explore}>
      <summary>{tr("页面路径")} · {offer.paths.length}</summary>
      <small>{tr("各页独立打开。加入路径后，需再次确认发现范围。")}</small>
      {offer.paths.map(({steps,loaded},i)=>{
        const next=Array.from(new Set([...(node.pages??[]),...steps.slice(1)]));
        const ready=next.length===(node.pages??[]).length;
        return <div key={i}>
          <span>{steps.join(" → ")}</span>
          {loaded&&ready?<small>{tr("已加载")}</small>:ready?<small>{tr("待发现")}</small>:
            <button className="button button-secondary" type="button" disabled={next.length>pageCap}
              onClick={()=>change({pages:next})}>{tr(next.length>pageCap?"超出页面上限":"加入路径")}</button>}
        </div>;
      })}
    </details>}
    {(["resources","pages","actions"] as const).map(key=>{
      const current=key==="resources"?resourcePaths(node.resources):node[key]??[];
      const options=Array.from(new Set([...current,...(offer?.[key]??[]).filter(v=>{
        if(key!=="actions") return true;
        const a=JSON.parse(v);
        return (a.path===(node.url&&localURL(node.url)?new URL(node.url).pathname:"/")||node.pages?.includes(a.path)) &&
          !selected.some(t=>t.path===a.path&&(t.test_id===a.test_id||a.ordinal!=null&&a.ordinal===t.ordinal));
      })]));
      const max={pages:pageCap,actions:actionCap,resources:80}[key];
      if (!options.length) return null;
      const fields=key==="actions"?options.filter(value=>{
        const a=JSON.parse(value);
        return !current.includes(value) && a.kind && !["button","tab","range"].includes(a.kind) && !offer?.disabled.includes(a.path+":"+a.test_id);
      }):[];
      return <details key={key} open={key!=="resources"}>
        <summary>{tr({pages:"同源页面",actions:"页面交互",resources:"页面资源"}[key])} · {current.length}/{options.length}</summary>
        {key==="resources" && <small>{tr("勾选所需脚本和样式，再次发现控件。")}</small>}
        {key==="actions" && <>
          <small>{tr("按页面分别执行，同页按选择顺序操作。编号按页面控件顺序排列。")} {used}/{budget}</small>
          {!actions.length && offer && port && <InteractionDraft
            key={JSON.stringify([offer.ticket,options,node.pages,node.resources])}
            offer={offer} items={options} port={port} code={code} apply={next=>change({actions:next})}/>}
          {selected.some(a=>a.kind) && <small>{tr(recoveryNote)}</small>}
          {offer&&<FormChoices items={fields} offer={offer} remaining={Math.min(12-used,10-actions.length)}
            add={list=>change({actions:[...actions,...list]})}/>}
          {!node.explore&&fields.length>0 && !fields.some(v=>{const a=JSON.parse(v);return offer?.fields[a.path+":"+a.test_id]}) && fields.length+used<=12 && current.length+fields.length<=10 &&
            <button type="button" className="button button-secondary"
              onClick={()=>change({actions:[...actions,...fields]})}>
              {tr("选中可试填的表单控件")} · {fields.length}
            </button>}
        </>}
        {options.map(value=>{
          const index=current.indexOf(value);
          const checked=index>=0;
          const action=key==="actions"?JSON.parse(value):null;
          const pageActions=action?selected.filter(a=>a.path===action.path):[];
          const pageUsed=pageActions.reduce((sum,a)=>sum+(a.repeat??1),0);
          const locked=key==="pages"&&selected.some(t=>t.path===value);
          const slot=action?action.path+":"+action.test_id:value;
          return <div key={slot} className="wf-scope-choice" data-active={checked&&!!action}>
            <label>
              <input type="checkbox" checked={checked}
                disabled={locked||(!checked&&(current.length>=max||!!action&&(used>=budget||pageActions.length>=10||pageUsed>=12)))}
                onChange={()=>{
                  const next=checked?current.filter(v=>v!==value):[...current,value];
                  change(key==="resources"?{resources:next.join("\n")}:{[key]:next});
                }}/>
              {action ? [localLabel(offer,action),actionLabel(action)].filter(Boolean).join(" · ") : value}
            </label>
            {locked && <small>{tr("先取消该页的交互，再移除页面。")}</small>}
            {action && offer?.positions[slot] && <small>{offer.positions[slot]}</small>}
            {action && offer?.fields[slot] && <small>{tr("表单")} {offer.fields[slot].form+1} · {tr(offer.fields[slot].required?"必填":"选填")}</small>}
            {checked && action?.digest && offer?.actions.some(v=>{
              const a=JSON.parse(v);
              return a.path===action.path && a.ordinal===action.ordinal && a.digest!==action.digest;
            }) && <small role="alert">{tr("请重新发现并确认变化的控件。")}</small>}
            {checked && action && <>
              {action.kind==="button" && <div className="wf-click-options">
                <label>{tr("点击次数")}
                  <select value={action.repeat} onChange={e=>update(index,{repeat:Number(e.target.value)})}>
                    {[1,2,3,4,5].map(n=><option key={n} disabled={used-action.repeat+n>budget||pageUsed-action.repeat+n>12}>{n}</option>)}
                  </select>
                </label>
                <label>{tr("预期状态")}
                  <select value={action.expect} onChange={e=>update(index,{expect:e.target.value})}>
                    <option value="change">{tr("页面变化")}</option>
                    <option value="disabled">{tr("最终禁用")}</option>
                  </select>
                </label>
                <WatchEditor action={action} key={JSON.stringify([offer?.ticket,action.watch])}
                  targets={offer?.results.filter(t=>t.path===action.path)??[]}
                  update={patch=>update(index,patch)}/>
              </div>}
              {actions.length>1 && <div className="wf-action-order">
                <button type="button" disabled={index===0} onClick={()=>move(index,-1)}>↑ {tr("上移")}</button>
                <button type="button" disabled={index===actions.length-1} onClick={()=>move(index,1)}>↓ {tr("下移")}</button>
              </div>}
            </>}
          </div>;
        })}
      </details>;
    })}
  </div>;
}
