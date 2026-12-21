import {
  capabilities,
  readStore,
  parseSteps,
  extractMetric,
  type Version,
  type Proof,
  type Step,
} from "./workflow";

export type Target = {
  id: string;
  kind: "web" | "api" | "folder" | "device";
  name: string;
  value: string;
  environment: string;
};
export type Profile = {
  id: string;
  name: string;
  workspace: string;
  archived?: boolean;
  targets: Target[];
  team?: { api: string; tenant: string; id: string };
  notes?: string;
  description?: string;
};
export type Ownership = {
  id: string;
  name: string;
  workspace: string;
  targets: Target[];
};
export type Stamp = {
  owner?: Ownership;
  taskName?: string;
  commit?: string;
  build?: string;
  retestOf?: string;
  finished?: string;
};
export type RecordLog = Stamp & {
  id: string;
  debug?: string;
  plan?: Step[];
  parent?: string;
  time: string;
  digest: string;
  items: Record<string, Proof>;
  goalRef?: string;
  suiteId?: string;
  taskId?: string;
  versionId?: string;
  summary?: string;
  labels: Record<string, string>;
};
export type Saved = Version & Stamp;
export type Trace = {
  id: string;
  project: string;
  task: string;
  name: string;
  time: string;
  scope: string;
  run?: RecordLog;
  version?: Saved;
  goal?: string;
};
export type ProjectBook = {
  version: 1;
  projects: Profile[];
  assigned: Record<string, string>;
  priority?:Record<string,string>;
  tasks?:Record<string,{title?:string;favorite?:boolean;archived?:boolean}>;
  reviewed: Record<string, { run: string; note: string; date: string }>;
};
export const eventName = "testos.workflow.changed";
export const blank = (): ProjectBook => ({
  version: 1,
  projects: [],
  assigned: {},
  reviewed: {},
});
export function book(key: string): ProjectBook {
  const raw = localStorage.getItem(key);
  if (!raw) return blank();
  const b = JSON.parse(raw);
  if (
    b?.version !== 1 ||
    !Array.isArray(b.projects) ||
    !b.assigned ||
    !b.reviewed
  )
    throw Error("Invalid project index");
  return b;
}
export function patch(key: string, fn: (b: ProjectBook) => void) {
  const b = book(key);
  fn(b);
  localStorage.setItem(key, JSON.stringify(b));
  window.dispatchEvent(new Event(eventName));
}
export const ref = (scope: string, row: { taskId?: string; id: string }) =>
  JSON.stringify([scope, row.taskId || row.id]);
export function projectOf(
  b: ProjectBook,
  scope: string,
  row: { taskId?: string; id: string; owner?: Ownership },
) {
  return row.owner?.id || b.assigned[ref(scope, row)] || "";
}
function checkRecord(r: RecordLog | Saved, store: string) {
  const saved = "nodes" in r;
  const time = saved ? r.date : r.time;
  if (saved !== (store === "flows") || typeof time !== "string" || !Number.isFinite(Date.parse(time)))
    throw Error("Invalid record date or type");
  if (r.owner !== undefined && (!r.owner?.id || !Array.isArray(r.owner.targets) ||
      r.owner.targets.some(t => typeof t?.value !== "string" || typeof t.name !== "string")))
    throw Error("Invalid project snapshot");
  if (saved) {
    if (typeof r.name !== "string") throw Error("Invalid version name");
    return;
  }
  if (!r.items || !r.labels || typeof r.items !== "object" || typeof r.labels !== "object" ||
      Array.isArray(r.items) || Array.isArray(r.labels) ||
      Object.values(r.labels).some(kind => typeof kind !== "string" || !Object.hasOwn(capabilities, kind)))
    throw Error("Invalid run index");
  for (const [node, item] of Object.entries(r.items)) {
    if (!Object.hasOwn(r.labels, node) || !item ||
        !["running","done","blocked","review","skipped"].includes(item.state) ||
        [item.note,item.id,item.detail,item.hash].some(value=>value != null && typeof value !== "string"))
      throw Error("Invalid step");
    if (item.measurement !== undefined) {
      const n=r.plan?.find(v=>v.id===node);
      if (n?.kind!=="metric" || !n.metric || n.after.length!==1 ||
          r.labels[n.after[0]]!=="ui" || item.state!=="done" || item.verdict || item.business)
        throw Error("Invalid observation source");
      const expected=extractMetric(r.items[n.after[0]],n.metric);
      if (!expected.measurement || JSON.stringify(item.measurement)!==JSON.stringify(expected.measurement)
          || item.hash!==expected.hash || item.id!==expected.id)
        throw Error("Invalid observation");
    }
    const output = item.output;
    if (output != null && (output.type !== "ui.v1" || !Array.isArray(output.images) ||
        output.images.some(image=>typeof image?.key !== "string" || typeof image.sha256 !== "string")))
      throw Error("Invalid screenshot index");
  }
}
export function collect(scope: string, b: ProjectBook) {
  const scopes = new Set([scope]);
  if (scope.startsWith("desktop:"))
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (k?.startsWith("desktop:") && /\.(flows|proofs)$/.test(k))
        scopes.add(k.replace(/\.(flows|proofs)$/, ""));
    }
  const rows: Trace[] = [];
  let broken = 0;
  for (const s of scopes)
    for (const store of ["flows", "proofs"]) {
      try {
        for (const r of readStore<RecordLog | Saved>(s + "." + store)) {
          try {
            if (!r?.id || typeof r.id !== "string") throw Error();
            checkRecord(r, store);
            const common = {
              scope: s,
              project: projectOf(b, s, r),
              id: r.id,
              task: r.taskId || r.id,
              goal: r.goalRef,
            };
            if ("nodes" in r) {
              rows.push({
                ...common,
                version: { ...r, nodes: parseSteps(r.nodes) },
                time: r.date,
                name: r.name,
              });
            } else {
              if (r.plan !== undefined) {
                // Keep a readable failure even when the old graph cannot be replayed.
                try { r.plan = parseSteps(r.plan); }
                catch { broken++; delete r.plan; }
              }
              rows.push({
                ...common,
                run: r,
                time: r.time,
                name: r.taskName || "",
              });
            }
          } catch {
            broken++;
          }
        }
      } catch {
        broken++;
      }
    }
  rows.sort((a, b) => b.time.localeCompare(a.time));
  return { rows: resolveHistory(rows), broken };
}
function failed(item:Proof){
  return item.state==="blocked" || item.verdict==="FAIL" || item.business==="BLOCK" || (item.state==="review" && item.note==="BLOCK");
}
export function statusOf(r: RecordLog) {
  const items = Object.values(r.items);
  if (items.some((i) => i.state === "running")) return "running";
  if (items.some(failed))
    return "blocked";
  if (
    items.length !== Object.keys(r.labels).length ||
    Object.keys(r.labels).some(id => !Object.hasOwn(r.items, id)) ||
    !items.length ||
    items.some((i) => i.state !== "done" || i.verdict === "INCONCLUSIVE")
  )
    return "review";
  return "done";
}
export type Finding = {
  id: string;
  node: string;
  events: Trace[];
  verified?: Trace;
  note?: string;
};
export function findings(rows: Trace[], b: ProjectBook) {
  const result = new Map<string, Finding>();
  // Same task and node only. Never infer resolution from a later green run.
  for (const row of rows) {
    const r = row.run;
    if (!r) continue;
    for (const [node, item] of Object.entries(r.items)) {
      if (!failed(item)) continue;
      const id = JSON.stringify([row.project, row.task, node]);
      const f = result.get(id) || { id, node, events: [] as Trace[] };
      f.events.push(row);
      result.set(id, f);
    }
  }
  for (const f of result.values()) {
    const last = f.events[0],
      review = b.reviewed[f.id];
    if (!review) continue;
    f.verified = rows.find(
      (v) => v.id === review.run && canVerify(last, v, f.node),
    );
    f.note = review.note;
  }
  return [...result.values()];
}
export function canVerify(last: Trace, v: Trace, node: string) {
  const r = v.run;
  const proof = r?.items[node];
  return !!(
    r &&
    !r.debug &&
    r.retestOf === last.id &&
    sameTask(last, v) &&
    v.time > last.time &&
    r.labels[node] === last.run?.labels[node] &&
    r.summary && r.summary===last.run?.summary &&
    r.suiteId===last.run?.suiteId &&
    JSON.stringify(r.owner?.targets)===JSON.stringify(last.run?.owner?.targets) &&
    proof?.state === "done" &&
    proof.id &&
    proof.hash &&
    (proof.verdict === "PASS" || proof.business==="PASS") &&
    r.goalRef === last.goal &&
    statusOf(r) === "done"
  );
}
export function targetValue(kind: Target["kind"], raw: string) {
  const value = raw.trim();
  if (!value || value.length > 1024 || /[\r\n]/.test(value)) return "";
  if (kind === "folder" || kind === "device") return value;
  try {
    const url = new URL(value);
    if (
      !["http:", "https:"].includes(url.protocol) ||
      url.search ||
      url.hash ||
      url.username ||
      url.password
    )
      return "";
    return url.href;
  } catch {
    return "";
  }
}
export const localURL = (v: string) =>
  /^http:\/\/(localhost|127\.0\.0\.1)(:\d{1,5})?(\/[a-zA-Z0-9._\/-]*)?$/.test(
    v,
  );
// Only exact, public target identities are eligible for project suggestions.
export function targetIdentity(kind: Target["kind"], raw: string) {
  const value = targetValue(kind, raw);
  if (!value) return "";
  const key = kind === "folder" && /^(?:[a-z]:[\\/]|\\\\)/i.test(value)
    ? value.replaceAll("/", "\\").replace(/\\+$/, "").toLowerCase() : value;
  return JSON.stringify([kind, key]);
}
export function matchingProjects(projects: Profile[], targets: Pick<Target,"kind"|"value">[]) {
  const keys = new Set(targets.map(t=>targetIdentity(t.kind,t.value)).filter(Boolean));
  return projects.filter(p=>!p.archived && p.targets.some(t=>keys.has(targetIdentity(t.kind,t.value))));
}
export function uniqueTitle(base: string, names: string[]) {
  const used = new Set(names.map(n=>n.trim().toLowerCase()));
  const stem = base.trim().slice(0,80);
  let title = stem;
  for (let i=2; used.has(title.toLowerCase()); i++) {
    const suffix = " ("+i+")";
    title = stem.slice(0,80-suffix.length)+suffix;
  }
  return title;
}

// An existing owner is authoritative. Old unowned rows can follow exactly
// one verified task identity in the same storage scope, never a similar name.
export function resolveHistory(rows:Trace[]) {
  const owners = new Map<string, Set<string>>();
  const key = (r:Trace)=>JSON.stringify([r.scope,r.task]);
  for (const r of rows) {
    if (!r.project) continue;
    const k=key(r);
    if (!owners.has(k)) owners.set(k,new Set());
    owners.get(k)!.add(r.project);
  }
  return rows.map(r=>{
    const ids=owners.get(key(r));
    return !r.project && ids?.size===1 ? {...r,project:Array.from(ids)[0]} : r;
  });
}
export function snapshot(
  p: Profile | undefined,
  steps: Step[],
  folder?: string,
): Ownership | undefined {
  if (!p) return;
  const targets = p.targets.filter((t) =>
    steps.some(
      (n) =>
        ((n.kind === "ui" || n.kind === "verification" || !!n.quick) &&
          !n.sample &&
          t.kind === "web" &&
          targetIdentity(t.kind,n.url) === targetIdentity(t.kind,t.value) && !!targetValue(t.kind,n.url)) ||
        ((n.kind === "suite" || n.kind === "verification" || !!n.quick) && t.kind === "folder" && !!folder && targetIdentity(t.kind,folder) === targetIdentity(t.kind,t.value)),
    ),
  );
  return { id: p.id, name: p.name, workspace: p.workspace, targets };
}
export type SharedRun = {
  project_id: string;
  task_id: string;
  run_id: string;
  version_id?: string;
  digest: string;
  state: string;
  created_at: string;
  blocked: number;
  steps: number;
};
export function summaryOf(row: Trace, project_id: string): SharedRun {
  const r = row.run!;
  return {
    project_id,
    task_id: row.task,
    run_id: r.id,
    version_id: r.versionId,
    digest: r.digest,
    state: statusOf(r),
    created_at: r.time,
    blocked: Object.values(r.items).filter(failed).length,
    steps: Object.keys(r.labels).length,
  };
}

// Display-only projections. Never submit these as workflows or approvals.
export type SourceRecord = {
 id:string; name:string; time:string; end?:string; environment?:string; open:()=>void;
 status:string; result?:string; validity?:string; decision?:string; reason?:string;
 source:"desktop"|"run"|"ai"; related?:string[]; counts?:Record<string,number>;
};
export const activeRuns = new Map<string,{id:string;stopped:boolean;documentId?:string;taskId?:string}>();
export const liveJob=(id:string)=>Array.from(activeRuns.values()).find(j=>j.id===id);
export function directRows(rows:Trace[], external:SourceRecord[]){
 const references=new Set(rows.flatMap(row=>Object.values(row.run?.items||{}).map(i=>i.id).filter(Boolean)));
 return external.filter(e=>e.source==="ai"||!e.id||!references.has(e.id));
}
export function inspectResults(trace: Trace){
 const r=trace.run!;
 let pass=0,fail=0,unknown=0;
 for(const [key,label] of Object.entries(r.labels)){
  if(label==="report")continue;
  const item=r.items[key];
  if(item&&failed(item))fail++;
  else if(item?.state==="done"&&item.verdict!=="INCONCLUSIVE"&&(item.verdict==="PASS"||item.business==="PASS"))pass++;
  else unknown++;
 }
 return {pass,fail,unknown,total:pass+fail+unknown}
}
export const sameTask=(a:Trace,b:Trace)=>a.scope===b.scope&&a.task===b.task&&a.project===b.project;
export function compareRuns(left:Trace,right:Trace){
 const a=left.run,b=right.run;
 return !!(a&&b&&sameTask(left,right)&&!a.debug&&!b.debug&&a.summary&&a.summary===b.summary&&
 a.suiteId===b.suiteId&&left.goal===right.goal&&JSON.stringify(a.owner?.targets)===JSON.stringify(b.owner?.targets));
}

// History is read from the original scoped index, never from a second ledger.
export function extensionUsage(rows:Trace[],project:string) {
  const grouped=new Map<string,{origin:string;items:Trace[]}>();
  if(!project)return [];
  for(const row of rows){
    if(row.project!==project||!row.run?.plan||row.run.debug)continue;
    for(const origin of new Set(row.run.plan.map(n=>n.origin))){
      if(!origin)continue;
      const groupId=JSON.stringify([row.scope,row.task,origin]);
      const group=grouped.get(groupId)??{origin,items:[] as Trace[]};
      group.items.push(row);grouped.set(groupId,group);
    }
  }
  return [...grouped].map(([id,{origin,items}])=>{
    items.sort((a,b)=>b.time.localeCompare(a.time));
    const recent=items[0];
    const comparable=items.slice(1).find(other=>compareRuns(other,recent));
    const blocked=items.filter(r=>r.run!.plan!.some(n=>n.origin===origin &&
      r.run!.items[n.id] && failed(r.run!.items[n.id])));
    const deltas:string[]=[];
    if(comparable){
      for(const [i,n] of recent.run!.plan!.entries()){
        if(n.origin!==origin||n.kind!=="metric")continue;
        const a=comparable.run!.plan?.[i];
        if(a?.origin!==origin||a.metric!==n.metric)continue;
        const left=comparable.run!.items[a.id]?.measurement;
        const right=recent.run!.items[n.id]?.measurement;
        if(left&&right&&left.field===right.field)deltas.push(left.field+" "+left.value+" → "+right.value);
      }
    }
    return {id,origin,recent,comparable,blocked,deltas,count:items.length};
  });
}
