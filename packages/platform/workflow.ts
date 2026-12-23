import {profiles,type LocalTools,type Pin,type Probe,type Profile} from "./professional";
import {validateInputs,type InputRef} from "./inputs";
import {metrics, type Metric} from "./extension-sdk";
import type { TourPort } from "./ui-tour";
export const nodeGroups = {
  execution: "测试执行",
  assertion: "验收与判定",
  output: "报告与输出",
} as const;
export const capabilities = {
  ui: {
    group: "execution", protected: false,
    title: "UI 自动巡检",
    switches: [
      {key: "mobile", label: "追加窄屏"},
      {key: "dark", label: "追加暗色"},
      {key: "sample", label: "离线故障样例"},
    ],
    driver: "Playwright",
    detail: "本机网页 · 加载、布局与控件发现",
    output: "截图、覆盖与未测项",
  },
  suite: {
    group: "execution", protected: false,
    title: "代码测试",
    driver: "Project suite",
    detail: "已打开项目 · 固定测试计划",
    output: "用例计数与本地报告",
  },
  performance: {
    group: "execution", protected: false,
    title: "性能测试",
    driver: "k6",
    detail: "团队空间 · 已批准的性能回归",
    output: "性能指标与验收结果",
  },
  verification: {
    group: "execution", protected: false,
    title: "联合验证",
    driver: "Chromium · HTTP · k6 · SQLite",
    detail: "同一服务的页面、接口、负载与数据一致性",
    output: "分项结论、数据变化与复测依据",
  },
  regression: {
    group: "execution", protected: false,
    title: "业务回归",
    driver: "Regression",
    detail: "团队空间 · 重放已批准的业务场景",
    output: "运行编号与判定",
  },
  metric: {
    group: "output", protected: false,
    title: "提取巡检指标", driver: "TestOS · metric.v1",
    detail: "从本轮 UI 证据提取一个数值，不作判定",
    output: "数值、来源与证据指纹",
  },
  assertion: {
    group: "assertion", protected: false,
    title: "UI 验收断言",
    minimum: {label:"问题数为零，至少验证交互次数", min:0, max:40},
    driver: "TestOS · UI evidence",
    detail: "读取一个巡检节点的本轮证据，检查问题数和交互覆盖。",
    output: "验收结论与原始证据索引",
  },
  report: {
    group: "output", protected: true,
    title: "汇总报告",
    driver: "TestOS",
    detail: "关联所有上游执行记录",
    output: "范围、状态与证据索引",
  },
} as const;
export type Kind = keyof typeof capabilities;
export function stepDriver(n:Step) {
  if(n.kind==="verification"&&n.ref.startsWith("text:"))return "Chromium · SQLite";
  return n.kind==="verification"&&n.ref.startsWith("form:")?"Chromium · API · SQLite":capabilities[n.kind].driver;
}
export type Step = {
  metric?:Metric;
  origin?:string;
  quick?:{profile?:Profile;segments?:number;users:number;seconds:number;p95:number;errors:number;contains:string};
  inputs?: InputRef[];
  id: string;
  kind: Kind;
  /** Display only. Never part of an executable plan. */
  alias?: string;
  x: number;
  y: number;
  after: string[];
  url: string;
  resources?: string;
  explore?: "state-v1";
  pages?: string[];
  actions?: string[];
  minimum?: number;
  mobile: boolean;
  dark: boolean;
  sample: boolean;
  ref: string;
};
type UiEvidence = {
  type: "ui.v1";
  registered: number;
  loaded: number;
  verified: number;
  failed: number;
  gaps: number;
  findings: number;
  expected: number;
  sample: boolean;
  images: { key: string; sha256: string }[];
};
export type Proof = {
  professional?: {kind:Pin["kind"];plan:string;measuredOnly:boolean;changed:boolean;gaps:number};
  // Only a stop before the first dispatch can set this flag.
  undispatched?: true;
  observedAt?: string;
  business?: "PASS"|"BLOCK";
  output?: UiEvidence;
  measurement?: {type:"metric.v1";field:Metric;value:number;source:string;sha256:string};
  verdict?: "PASS" | "FAIL" | "INCONCLUSIVE";
  state: "running" | "done" | "blocked" | "review" | "skipped";
  note: string;
  id?: string;
  hash?: string;
  detail?: string;
};
export type Asset = {
  id: string;
  kind: "performance" | "regression";
  name: string;
  detail: string;
};
export type CheckTarget={source:string;function:string;probes:number[];result?:"integer"};
export type CheckExample={input:number;expected:boolean|number;basis:string};
export type ProjectChecks={
  projectKey:string;
  inventory?:{fastapi:boolean;total:number;routes:{method:string;file:string;line:number;path:string|null}[];http:{file:string}[]};
  staticHints?:{checked:number;reused:number;issues:{file:string;line:number;kind:string}[]}|null;
  snapshot:string;
  saved?:{source:string;probes:number[];rule:{function:string;criterion:string;comparison:string;threshold:number}} | null;
  targets:CheckTarget[];
  logic?:{source:string;function:string;params:string[];language:string}[];
  rules:{source:string;line:number;text:string}[];
};
export type LocalCheck=
  | {method:"syntax"}
  | {method:"analysis"}
  | {method:"logic";target:NonNullable<ProjectChecks["logic"]>[number];requirement:string;raw:string}
  | {method:"saved";saved:NonNullable<ProjectChecks["saved"]>}
  | {method:"examples";target:CheckTarget;requirement:string;cases:CheckExample[]};
export type CasePreview={model:string;endpoint:string;payload:unknown;digest:string};
export type ScanWatch={signal:AbortSignal;progress:(stage:string,count:number,skipped:number)=>void};
export type ProjectRead = {
  checks?:ProjectChecks;
  prepare?:(check:LocalCheck)=>Promise<NonNullable<StudioHost["suite"]>>;
  suggest?:(target:CheckTarget, requirement:string,digest?:string)=>Promise<CasePreview|{cases:CheckExample[]}>;
  rescan?:(watch?:ScanWatch)=>Promise<ProjectRead>;
  document?:StudioHost["suite"];
  name:string; root:string; files:number; incomplete:boolean; limits:string[]; gaps:string[];
  summary:{checked:number;total:number;issues:{file:string;line:number|null;kind:string}[];
    missing:string[];tests:number;audit:string;runnable?:number;unmatchedNode?:number;frameworks?:string[]};
  suite?:StudioHost["suite"];
};
export type StudioHost = {
  initialGoal?:string;
  projectName?:string;
  projectRoot?:string;
  localTools?:LocalTools;
  measure?:(n:Step,approved?:string,root?:string)=>Promise<Probe>;
  reviewProject?:(current:boolean,path?:string,watch?:ScanWatch)=>Promise<ProjectRead|undefined>;
  teamTarget?:()=>void;
  scope: string;
  sessionActive?: () => boolean;
  port?: TourPort;
  paired?: boolean;
  intent: () => void;
  navigate: (page: string) => void;
  suite?: {
    method?:"syntax"|"saved"|"examples"|"document"|"analysis"|"logic";
    examples?:{samples:string;requirement:string};
    title: string;
    id: string;
    detail: string;
    run: () => Promise<Proof>;
  };
  assets?: Asset[];
  replay?: (
    asset: Asset,
    build: string,
    commit: string,
    requestId: string,
    started: (id: string) => void,
  ) => Promise<Proof>;
};
export function step(kind: Kind, i: number): Step {
  return {
    id: crypto.randomUUID(),
    kind,
    ...(kind==="metric"?{metric:"verified" as const}:{}),
    x: 30 + i * 246,
    y: 80,
    after: [],
    url: "",
    mobile: false,
    dark: false,
    sample: false,
    ref: "",
  };
}
export function chain(kinds: Kind[], previous: Step[] = []) {
  const used = new Set<string>();
  const nodes: Step[] = [];
  for (const kind of [...kinds, "report" as const]) {
    const prior = previous.find((s) => s.kind === kind && !used.has(s.id));
    const n = step(kind, nodes.length);
    if (prior) used.add(prior.id);
    nodes.push({
      ...(prior ?? n),
      x: n.x,
      y: n.y,
      after: nodes.length ? [nodes[nodes.length - 1].id] : [],
    });
  }
  return nodes;
}
export const positionLimit = 8000;
export function parseSteps(input: unknown): Step[] {
  if (!Array.isArray(input) || input.length < 1 || input.length > 24)
    throw Error("Invalid workflow size");
  const ids = new Set<string>();
  const known=new Map<string,string>();
  return input.map((n) => {
    if (
      !n ||
      typeof n.kind !== "string" ||
      !Object.hasOwn(capabilities, n.kind) ||
      typeof n.id !== "string" ||
      !/^[a-f0-9-]{36}$/.test(n.id) ||
      ids.has(n.id) ||
      !Array.isArray(n.after) ||
      n.after.length > 24 ||
      !n.after.every(
        (id: unknown) => typeof id === "string" && /^[a-f0-9-]{36}$/.test(id),
      ) ||
      new Set(n.after).size !== n.after.length ||
      ![n.x, n.y].every((v) => Number.isFinite(v) && Math.abs(v) <= positionLimit) ||
      typeof n.url !== "string" ||
      n.url.length > 1024 ||
      typeof n.ref !== "string" ||
      n.ref.length > 160 ||
      ![n.dark, n.mobile, n.sample].every((v) => typeof v === "boolean")
    )
      throw Error("Invalid node");
    ids.add(n.id);
    if (
      n.url &&
      !/^http:\/\/(localhost|127\.0\.0\.1)(:\d{1,5})?(\/[a-zA-Z0-9._\/-]*)?$/.test(
        n.url,
      )
    )
      throw Error("Only local HTTP paths without credentials or queries");
    const { id, kind, x, y, after, url, mobile, dark, sample, ref } = n;
    const resources = n.resources ?? "";
    if (
      typeof resources !== "string" ||
      resources.length > 8192 ||
      resourcePaths(resources).some(
        (p) =>
          !/^\/[a-zA-Z0-9._/-]+$/.test(p) ||
          p.includes("//") ||
          p.split("/").includes(".."),
      )
    )
      throw Error("Invalid local resource path");
    const extra: Partial<Step> = {};
    if (n.origin!==undefined){
      if(typeof n.origin!=="string"||!/^(?:testos|local)\.[a-z][a-z0-9-]{1,31}@\d{1,5}\.\d{1,5}\.\d{1,5}\/[a-z][a-z0-9-]{0,29}#[a-f0-9]{64}$/.test(n.origin))throw Error("Invalid origin");
      extra.origin=n.origin;
    }
    if(kind==="metric"){
      if(!metrics.includes(n.metric)||url||ref||sample||dark||mobile||resources||n.inputs?.length)throw Error("Invalid metric");
      extra.metric=n.metric;
    } else if(n.metric!==undefined) throw Error("Unexpected metric");
    if(kind==="verification" && (sample||dark||mobile||resources||n.pages?.length||n.actions?.length||
      (/^(form|text):/.test(ref) ? !!url || !/^(form|text):[a-f0-9]{64}$/.test(ref) :
       ref?!/^[a-f0-9]{64}$/.test(ref)||!/^http:\/\/127\.0\.0\.1:\d{4,5}$/.test(url):!!url)))
      throw Error("Invalid verification reference");
    if (n.quick!==undefined) {
      const q=n.quick;
      if(kind!=="performance"||ref||!q||typeof q.contains!=="string"||q.contains.length>60||
        ![q.users,q.seconds,q.p95,q.errors].every(Number.isSafeInteger))throw Error("Invalid measurement");
      extra.quick={users:q.users,seconds:q.seconds,p95:q.p95,errors:q.errors,contains:q.contains};
      if(q.profile!==undefined||q.segments!==undefined){
        if(typeof q.profile!=="string"||!Object.hasOwn(profiles,q.profile)||!Number.isSafeInteger(q.segments)||
           q.segments<1||q.segments>4||(q.profile!=="soak"&&q.segments!==1)||q.errors!==0)
          throw Error("Invalid profile");
        Object.assign(extra.quick,{profile:q.profile,segments:q.segments});
      }
    }
    if (kind === "assertion") {
      const min = n.minimum ?? 0;
      if (!Number.isInteger(min) || min < 0 || min > 40) throw Error("Invalid check count");
      extra.minimum = min;
    }
    if(n.explore!==undefined){
      if(kind!=="ui"||sample||n.explore!=="state-v1") throw Error("Invalid state map");
      extra.explore=n.explore;
    }
    if (kind === "ui") {
      const pages = n.pages ?? [], actions = n.actions ?? [];
      const large=n.explore && !mobile && !dark;
      if (!Array.isArray(pages) || pages.length > (large?127:n.explore?19:7) ||
          !Array.isArray(actions) || actions.length > (large?120:10))
        throw Error("Invalid inspection scope");
      const path = url ? new URL(url).pathname : "/";
      const paths = [path, ...pages, ...resourcePaths(resources)];
      if (new Set(paths).size !== paths.length || paths.some(p=>typeof p!=="string" || p.length>160 ||
          !/^\/(?:[a-zA-Z0-9_-][a-zA-Z0-9_.-]*(?:\/[a-zA-Z0-9_-][a-zA-Z0-9_.-]*)*\/?)?$/.test(p)))
        throw Error("Invalid page path");
      const selected = new Set<string>();
      const costs=new Map<string,{items:number;operations:number}>();
      let operations = 0;
      for (const value of actions) {
        if (typeof value !== "string" || value.length>640) throw Error("Invalid interaction");
        const t = JSON.parse(value);
        const key = (v:unknown)=>typeof v==="string" && /^[a-zA-Z0-9_-]{1,60}$/.test(v);
        if (!t || ![path,...pages].includes(t.path) || !key(t.test_id) ||
            selected.has(t.path+":"+t.test_id)) throw Error("Invalid interaction");
        if ("ordinal" in t) {
          const slot=t.path+"#"+t.ordinal;
          if(!Number.isInteger(t.ordinal)||t.ordinal<0||t.ordinal>=500||selected.has(slot))
            throw Error("Invalid control position");
          selected.add(slot);
        }
        if ("kind" in t) {
          if ("watch" in t){
            const w=t.watch;
            if(t.kind!=="button"||t.cents!=null||!w||Object.keys(w).some(k=>!["slot","digest","relation","value"].includes(k))||
               !Number.isInteger(w.slot)||w.slot<0||w.slot>=100||typeof w.digest!=="string"||!/^[a-f0-9]{64}$/.test(w.digest)||
               !["changed","increase","decrease","equals","delta"].includes(w.relation)||
               (["delta","equals"].includes(w.relation)?typeof w.value!=="string"||
                 !/^-?(0|[1-9][0-9]{0,8})(\.[0-9]{1,6})?$/.test(w.value)||w.relation==="delta"&&Number(w.value)===0:w.value!=null))
              throw Error("Invalid result observation");
          }
          if (Object.keys(t).some(k=>!["path","test_id","ordinal","digest","kind","repeat","expect","cents","watch"].includes(k)) ||
              !(["text","textarea","search","email","checkbox","select","button"].includes(t.kind) ||
                n.explore && ["tab","number","range","length"].includes(t.kind)) ||
              !("ordinal" in t) || t.test_id!==t.kind+"-"+t.ordinal ||
              typeof t.digest!=="string" || !/^[a-f0-9]{64}$/.test(t.digest) ||
              !Number.isInteger(t.repeat) || t.repeat<1 || t.repeat>5 ||
              (t.cents!=null && (!Number.isInteger(t.cents)||t.cents<1||t.cents>999999999)) ||
              (t.kind==="button" ? !["change","disabled"].includes(t.expect)
                : t.expect!=="restore" || t.repeat!==1 || t.cents!=null))
            throw Error("Invalid local action");
        } else if (Object.keys(t).some(k=>!["path","test_id","dialog_id","aria_digest","ordinal"].includes(k)) ||
            ("dialog_id" in t && !key(t.dialog_id)) ||
            (("aria_digest" in t || "ordinal" in t) &&
             (t.dialog_id || !Number.isInteger(t.ordinal) || t.ordinal<0 || t.ordinal>=500 ||
               typeof t.aria_digest!=="string" || !/^[a-f0-9]{64}$/.test(t.aria_digest))))
          throw Error("Invalid interaction");
        selected.add(t.path+":"+t.test_id);
        operations+=t.repeat??1;
        const cost=costs.get(t.path)??{items:0,operations:0};
        cost.items++;
        cost.operations+=t.repeat??1;
        costs.set(t.path,cost);
        if (cost.items>10||cost.operations>12||operations>(n.explore?120:12))
          throw Error("Interaction budget exceeded");
      }
      if (pages.length) extra.pages = pages;
      if (actions.length) extra.actions = actions;
    }
    const display = typeof n.alias === "string" && kind !== "report" && n.alias.trim()
      ? { alias: n.alias.trim().slice(0, 40) } : {};
    const result:Step={id,kind,x,y,after,url,mobile,dark,sample,ref,resources,...extra,...display};
    if(n.inputs!==undefined){
      result.inputs=n.inputs;
      validateInputs(result,known);
    }
    return result;
  });
}
export function resourcePaths(value = "") {
  return Array.from(new Set(value.split(/\s+/).filter(Boolean)));
}
export function order(input: Step[]): Step[] {
  const nodes = parseSteps(input),
    reports = nodes.filter((n) => n.kind === "report");
  if (reports.length !== 1 || nodes.length < 2)
    throw Error("需要测试节点和一个汇总节点");
  const done = new Set<string>(),
    path = new Set<string>(),
    sorted: Step[] = [];
  function visit(id: string) {
    if (path.has(id)) throw Error("存在循环依赖");
    if (done.has(id)) return;
    const n = nodes.find((s) => s.id === id);
    if (!n) throw Error("缺少上游节点");
    path.add(id);
    n.after.forEach(visit);
    path.delete(id);
    done.add(id);
    sorted.push(n);
  }
  visit(reports[0].id);
  if (done.size !== nodes.length) throw Error("请将所有测试节点连接到汇总报告");
  return sorted;
}
// Never promote a partial rerun to a complete workflow. Re-execute its prerequisites.
export function executionPlan(input: Step[], target?: string): Step[] {
  const all = order(input).map(({alias: _alias, ...step}) => step);
  for(const n of all)if((n.kind==="metric"||n.kind==="assertion") &&
    (n.after.length!==1 || !all.some(a=>a.id===n.after[0]&&a.kind==="ui")))
    throw Error("请连接一个 UI 巡检输出");
  if (!target) return all;
  const required = new Set([target]);
  if (!all.some(n => n.id === target && n.kind !== "report"))
    throw Error("Invalid debug target");
  for (const n of [...all].reverse())
    if (required.has(n.id)) n.after.forEach(id => required.add(id));
  return [...all.filter(n => required.has(n.id)), {...all[all.length-1], after:[target]}];
}
export type Version = { taskId?: string; goalRef?: string; suiteId?: string; name: string; date: string; nodes: Step[]; id: string };
export function readStore<T>(key: string): T[] {
  const val = JSON.parse(localStorage.getItem(key) ?? "[]");
  if (!Array.isArray(val)) throw Error("Invalid local storage");
  return val;
}
// Legacy preferences can only restrict execution. Resolving one grants no authority.
export function pendingMigration(scope: string, kind: Kind) {
  try { return localStorage.getItem(scope + ".disabled." + kind) === "1"; }
  catch { return true; }
}
export function clearLegacyStop(scope: string, kind: Kind) {
  localStorage.removeItem(scope + ".disabled." + kind);
}

export function planSummary(nodes: Step[]) {
  const positions = new Map(nodes.map((n, index) => [n.id, index]));
  return parseSteps(nodes).map(({id, x, y, alias, after, ...params}) => ({
    ...params, after: after.map(key => positions.get(key) ?? -1).sort((a,b)=>a-b),
  }));
}
export async function fingerprint(data: unknown) {
  const bytes = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(JSON.stringify(data)),
  );
  return Array.from(new Uint8Array(bytes), (n) =>
    n.toString(16).padStart(2, "0"),
  ).join("");
}

// Numeric observations have no business verdict. Only the original proof can supply them.
export function extractMetric(source:Proof|undefined,field:Metric):Proof {
  const v=source?.output;
  const unknown:Proof={state:"review",note:"INCONCLUSIVE"};
  if(!source?.id || source.state!=="done" || !source.hash || !/^[a-f0-9]{64}$/.test(source.hash) ||
    v?.type!=="ui.v1" || v.sample!==false || !metrics.includes(field) ||
    ![...metrics.map(k=>v[k]),v.expected].every(n=>Number.isSafeInteger(n)&&n>=0) ||
    v.registered<1 || v.verified<v.expected ||
    v.loaded!==v.registered || v.gaps || !Array.isArray(v.images) || v.images.length!==v.registered ||
    v.images.some(i=>!i?.key || !/^[a-f0-9]{64}$/.test(i.sha256)) ||
    new Set(v.images.map(i=>i.key)).size!==v.registered) return unknown;
  return {state:"done",note:field+" · "+v[field],id:source.id,hash:source.hash,
    measurement:{type:"metric.v1",field,value:v[field],source:source.id,sha256:source.hash}};
}

export function assessUI(source: Proof | undefined, minimum: number): Proof {
  const data = source?.output;
  const unknown: Proof = {state:"review", verdict:"INCONCLUSIVE", note:"INCONCLUSIVE"};
  if (!data || data.type !== "ui.v1" || !source?.id || !source.hash ||
      !/^[a-f0-9]{64}$/.test(source.hash) ||
      ![data.registered,data.loaded,data.verified,data.failed,data.gaps,data.findings,data.expected,minimum]
        .every(v=>Number.isSafeInteger(v) && v>=0)) return unknown;
  const evidence = {id:source.id, hash:source.hash,
    detail: "UI · "+data.loaded+"/"+data.registered+" · findings "+data.findings+
      " · verified "+data.verified+"/"+Math.max(minimum,data.expected)+" · gaps "+data.gaps};
  // A navigation error is a collection gap, not evidence of a UI acceptance failure.
  if (data.sample!==false || !Array.isArray(data.images) || !data.registered || data.loaded!==data.registered ||
      data.gaps || data.images.length!==data.registered ||
      new Set(data.images.map(i=>i?.key)).size!==data.registered ||
      data.images.some(i=>!i?.key || !/^[a-f0-9]{64}$/.test(i.sha256)))
    return {...unknown,...evidence};
  if (data.findings || data.failed)
    return {...evidence,state:"blocked",verdict:"FAIL",note:"FAIL"};
  if (source.state!=="done" || data.verified<data.expected) return {...unknown,...evidence};
  return data.verified < minimum
    ? {...evidence,state:"blocked",verdict:"FAIL",note:"FAIL"}
    : {...evidence,state:"done",verdict:"PASS",note:"PASS"};
}

// Discovery is valid only for this exact local target and reviewed scope.
export function discoveryScope(n:Step) {
  return JSON.stringify([n.id,n.url,n.sample,n.explore,n.pages??[],resourcePaths(n.resources)]);
}

// Impact is for the review screen only. No evidence is replayed from the previous run.
export function changedSteps(before:Step[], after:Step[], resetSuite=false, resetScenario=false) {
  const keys=(items:Step[])=>new Map<string,string|symbol>(items.map(n=>{
    try {
      const {x:_x,y:_y,alias:_alias,id,after,...config}=parseSteps([n])[0];
      return [id,JSON.stringify([config,[...after].sort()])] as const;
    } catch {
      // Unparseable drafts never match a previous execution.
      return [n.id,Symbol()] as const;
    }
  }));
  const left=keys(before),right=keys(after);
  const dirty=new Set(after.filter(n=>left.get(n.id)!==right.get(n.id) ||
    (resetSuite&&n.kind==="suite") ||
    (resetScenario&&!n.quick&&(n.kind==="regression"||n.kind==="performance"))).map(n=>n.id));
  for(let i=0;i<after.length;i++){
    const size=dirty.size;
    for(const n of after)if(n.after.some(id=>dirty.has(id)))dirty.add(n.id);
    if(size===dirty.size)break;
  }
  return dirty;
}
