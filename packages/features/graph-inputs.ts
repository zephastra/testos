import { accepts, bindInput, detach, sources, type InputKind } from "@testos/platform/inputs";
import { parseSteps, type Step } from "@testos/platform/workflow";
import {applyInput, type LooseInput} from "./loose-input";

export type Pin = {source:string; target:string; kind?:InputKind};
export type Positions = Record<string,{x:number;y:number}>;

export function reconcile(before:Step[],after:Step[],drafts:LooseInput[],removed?:string){
  const keep = new Set(sources(after).map(s=>s.ref.id));
  const free = drafts.filter(d=>d.id!==removed&&!keep.has(d.id)).map(d=>({
    ...d, targets:d.targets?.filter(id=>after.some(n=>n.id===id&&accepts(n,d.kind)&&!n.inputs?.some(r=>r.kind===d.kind)))
  }));
  for(const {ref:r,node:n} of sources(before)){
    if(keep.has(r.id)||removed===r.id||free.some(d=>d.id===r.id))continue;
    const value=r.kind==="target"?n.url:r.kind==="dataset"?n.pages?.join(" "):r.kind==="criterion"?String(n.minimum??0):r.code;
    free.push({id:r.id,kind:r.kind,value:value||"",description:r.description||"",version:r.version,targets:[]});
  }
  return free;
}

// A draft connection is editable even while the value is incomplete.
// Only validated references are compiled to a Step. Never persist a grant.
export function joinInput(nodes:Step[],drafts:LooseInput[],source:string,to:string,old?:Pin,apply=false){
  const loose=drafts.find(d=>d.id===source), bound=sources(nodes).find(s=>s.ref.id===source);
  const kind=loose?.kind??bound?.ref.kind;
  const dest=nodes.find(n=>n.id===to);
  if(!kind||!dest||!accepts(dest,kind))throw Error("输入类型不匹配");
  const next=nodes.map(n=>old?.target===n.id&&old.kind?detach(n,old.kind):n);
  const other=drafts.map(d=>({...d,targets:d.targets?.filter(t=>!(old?.source===d.id&&old.target===t))}));
  if(next.find(n=>n.id===to)?.inputs?.some(r=>r.kind===kind)||other.some(d=>d.id!==source&&d.kind===kind&&d.targets?.includes(to)))throw Error("此端口已连接，请先断开原连线");
  if(bound)return {nodes:parseSteps(next.map(n=>n.id===to?bindInput(n,bound.ref,bound.node):n)),drafts:other};
  if(!loose)throw Error("输入引用无效");
  const targets=[...new Set([...(other.find(d=>d.id===source)?.targets||[]),to])];
  try{
    const steps=targets.reduce((steps,id)=>applyInput(loose,steps,id),next);
    return {nodes:steps,drafts:other.filter(d=>d.id!==source)};
  }catch(e){
    if(apply)throw e;
    return {nodes:next,drafts:other.map(d=>d.id===source?{...d,targets}:d)};
  }
}

export function disconnect(nodes:Step[],drafts:LooseInput[],pin:Pin){
  const {source,target,kind}=pin;
  return {nodes:nodes.map(n=>n.id!==target?n:kind?detach(n,kind):{...n,after:n.after.filter(a=>a!==source)}),
    drafts:drafts.map(d=>d.id===source?{...d,targets:d.targets?.filter(t=>t!==target)}:d)};
}
