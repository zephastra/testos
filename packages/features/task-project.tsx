import {useRef, useState} from "react";
import {Boxes} from "lucide-react";
import {translate as tr} from "@testos/i18n";
import {book, matchingProjects, targetIdentity, targetValue, uniqueTitle, type Profile, type Target} from "@testos/platform/projects";
import type {Step} from "@testos/platform/workflow";
import {useProjects} from "./project-space";

const fresh = () => ({id:crypto.randomUUID(), choice:"", label:"", created:Date.now()});
type Selection = ReturnType<typeof fresh>;
function stamp(time:number) {
  const dt=new Date(time);
  const [month,day,hour,minute]=[dt.getMonth()+1,dt.getDate(),dt.getHours(),dt.getMinutes()].map(x=>String(x).padStart(2,"0"));
  return month+"-"+day+" "+hour+":"+minute;
}

export function useTaskProject(taskId:string, steps:Step[], root?:string, folderName?:string) {
  const index=useProjects();
  const [selection,set]=useState<Selection>(fresh);
  const [editing,edit]=useState(false);
  const ids=useRef(new Map<string,string>());
  const targets:Target[]=[];
  function add(kind:Target["kind"],raw:string,name:string) {
    const value=targetValue(kind,raw);
    if(!value || targets.some(t=>t.kind===kind && t.value===value))return;
    const key=targetIdentity(kind,value);
    if(!ids.current.has(key))ids.current.set(key,crypto.randomUUID());
    targets.push({id:ids.current.get(key)!,kind,name,value,environment:"local"});
  }
  if(root && steps.some(n=>n.kind==="suite"||n.kind==="verification"||!!n.quick?.profile))add("folder",root,folderName||tr("工程目录"));
  for(const step of steps) {
    if(step.sample || !(step.kind==="ui"||step.kind==="verification"||step.quick)) continue;
    const url=targetValue("web",step.url);
    if(url)add("web",url,new URL(url).host);
  }
  const previous=index.info.rows.filter(r=>r.scope===index.port.scope && r.task===taskId);
  const owners=new Set(previous.map(r=>r.project));
  const fixed=previous[0]?.project;
  const active=index.projects.filter(p=>!p.archived);
  const matches=matchingProjects(active,targets);
  const explicit=fixed||index.id||selection.choice;
  const inferred=matches.length===1?matches[0]:index.web&&active.length===1?active[0]:undefined;
  const owner=explicit ? active.find(p=>p.id===explicit) : inferred;
  const proposed=selection.label.trim() || uniqueTitle(targets[0]?.name || tr("项目")+" "+stamp(selection.created),index.projects.map(p=>p.name));
  const create=!index.web && !owner && (explicit==="+" || (!explicit&&!matches.length));
  const candidate:Profile|undefined=create?{id:selection.id,name:proposed,workspace:"local",targets}:owner;
  const folders=targets.filter(t=>t.kind==="folder");
  const conflicts=matchingProjects(active,folders);
  const error=index.info.invalid||owners.size>1||previous.length&&!fixed||fixed&&index.id&&fixed!==index.id
    ? tr("请先核对历史记录的项目归属")
    : !candidate ? tr("请选择所属项目")
    : conflicts.length&&!conflicts.some(p=>p.id===candidate.id) ? tr("此目录已关联其他项目。")
    : "";
  const locked=!!index.id||!!previous.length;
  const defaultTitle=(stem:string)=>{
    const previousName=previous.find(r=>r.name)?.name;
    if(previousName)return previousName;
    const used=index.rows.filter(r=>r.project===candidate?.id&&r.task!==taskId).map(r=>r.name);
    return uniqueTitle(stem||tr("新建测试")+" "+stamp(selection.created),used);
  };
  function reset(){
    edit(false);
    set(fresh());
    ids.current.clear();
  }
  function restore(saved?:Partial<Selection>) {
    const next=fresh();
    if(typeof saved?.choice==="string")next.choice=saved.choice;
    if(typeof saved?.label==="string")next.label=saved.label.slice(0,80);
    if(typeof saved?.created==="number"&&Number.isFinite(saved.created))next.created=saved.created;
    set(next);
  }
  function commit() {
    if(!candidate||error)throw Error(error||tr("请选择所属项目"));
    const latest=book(index.key);
    if(create){
      if(latest.projects.some(p=>p.id===candidate.id) ||
        (!explicit && matchingProjects(latest.projects,targets).length))
        throw Error(tr("项目已变化，请重新核对"));
      if(!index.save(candidate))throw Error(tr("无法保存项目索引，请检查存储空间。"));
      set(old=>({...old,choice:candidate.id}));
    }else if(!index.web) {
      const stored=latest.projects.find(p=>p.id===candidate.id);
      if(!stored||stored.archived||JSON.stringify(stored)!==JSON.stringify(candidate))
        throw Error(tr("项目已变化，请重新核对"));
    }
    return candidate;
  }
  function fields(onChange:()=>void){
    return <div className="wf-project-fields">
      <label>{tr("所属项目")}
        <select disabled={locked} value={candidate ? create?"+":candidate.id : ""} onChange={e=>{
          set({...selection,choice:e.target.value});onChange();
        }}>
          {!candidate&&<option value="" disabled>{tr("请选择所属项目")}</option>}
          {active.map(p=><option value={p.id} key={p.id}>{p.name} · {p.id.slice(0,8)}</option>)}
          {!index.web&&<option value="+">＋ {tr("新建项目")}</option>}
        </select>
      </label>
      {create&&<label>{tr("项目名称")}
        <input value={editing?selection.label:proposed} maxLength={80}
          onFocus={()=>{set({...selection,label:proposed});edit(true)}}
          onBlur={()=>edit(false)}
          onChange={e=>{set({...selection,label:e.target.value});onChange()}}/>
        <small>{tr("首次保存或确认执行时创建项目")}</small>
      </label>}
      {error&&<small role="alert">{error}</small>}
      {index.web&&!active.length&&<button type="button" className="button button-secondary" onClick={()=>index.go({page:"spaces"})}>{tr("管理项目")}</button>}
    </div>;
  }
  const label=candidate?(create?"＋ ":"")+candidate.name:tr("请选择所属项目");
  const badge=<><Boxes size={14}/><span>{label}</span></>;
  return {owner,candidate,create,selection,error,locked,defaultTitle,reset,restore,commit,fields,label,badge};
}
