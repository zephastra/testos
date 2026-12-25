"use client";
import { useState } from "react";
import { translate as tr } from "@testos/i18n";
import { askConfirm } from "@testos/ui/decision";
import type { TourPort, TourRow } from "@testos/platform/ui-tour";
import { actionLabel, relationNames } from "./tour-flow";

export type Inventory = {
  map?:{states:number;outside:number;unverified:number;loaded:number;registered:number;gaps:number};
  scope:string; id:string; url:string; ticket:string; pages:string[]; actions:string[];
  labels:Record<string,string>;
  fields:Record<string,{form:number;required:boolean}>;
  paths:{steps:string[];loaded:boolean}[];
  resources:string[]; positions:Record<string,string>; disabled:string[]; results:TourRow[];
};
const button="button button-secondary";

export function discoveryPaths(run:TourRow,routes:string[]):Inventory["paths"]{
  const paths:Inventory["paths"]=[];
  const parent=new Map<number,number>();
  for(const edge of run.edges??[])if(edge.reason==="queued")parent.set(edge.to,edge.from);
  for(const page of run.nodes){
    if(page.navigation!=="loaded")continue;
    const steps=[routes[page.page]];
    let i=page.page;
    while(parent.has(i)&&steps.length<=routes.length){
      i=parent.get(i)!;
      steps.unshift(routes[i]);
    }
    if(i!==0||steps.some(s=>!s))continue;
    if(steps.length>1)paths.push({steps,loaded:true});
    if(page.depth<(run.explore?10:2))for(const path of page.state.suggested_pages??[])
      paths.push({steps:[...steps,path],loaded:false});
  }
  return paths;
}

// Only propose reversible controls. Buttons and additional paths require manual review.
export function DiscoverySummary({offer,pages,limit=10,adopt}:{offer:Inventory;pages:string[];limit?:number;adopt?:(values:string[])=>void}){
  const checks=offer.actions.filter(raw=>{
    const item=JSON.parse(raw);
    return ["text","textarea","search","email","checkbox","select","length","number","tab","range"].includes(item.kind)
      && item.expect==="restore" && item.repeat===1 && pages.includes(item.path)
      && !offer.disabled.includes(item.path+":"+item.test_id);
  });
  const buttons=offer.actions.filter(raw=>JSON.parse(raw).kind==="button").length;
  const byPath=new Map<string,number>();
  const limited=checks.filter(raw=>{
    const path=JSON.parse(raw).path;
    const count=byPath.get(path)??0;
    byPath.set(path,count+1);
    return count<10;
  }).slice(0,limit);
  return <section className="wf-discovered">
    {offer.map&&<div className="wf-map-summary" role="status">
      <strong>{tr("状态地图")}</strong>
      <span>{tr("已加载")} {offer.map.loaded}/{offer.map.registered}</span>
      <span>{tr("页面状态")} {offer.map.states}</span>
      <span>{tr("范围外链接")} {offer.map.outside}</span>
      <span>{tr("未验证控件")} {offer.map.unverified}</span>
      <span>{tr("采集缺口")} {offer.map.gaps}</span>
      <small>{tr("只统计登记的页面。发现控件不代表已验证。")}</small>
    </div>}
    <strong>{tr("本次发现")} · {offer.actions.length} {tr("候选控件")}</strong>
    <small>{tr("可逆检查")} {checks.length} · {tr("按钮")} {buttons} · {tr("初始禁用")} {new Set(offer.disabled).size}</small>
    <small>{tr("按钮和额外页面需手动选择。添加后仍须预检和确认。")}</small>
    {adopt&&!offer.map?.gaps&&!!limited.length&&<button type="button" className={button} onClick={()=>adopt(limited)}>
      {tr("加入可逆检查")} · {limited.length}/{checks.length}
    </button>}
  </section>;
}

function fieldHint(field?:{form:number;required:boolean}){
  return field?" · "+tr("表单")+" "+(field.form+1)+" · "+tr(field.required?"必填":"选填"):"";
}

export function FormChoices({items,offer,add,remaining}:{
  items:string[];offer:Inventory;add:(items:string[])=>void;remaining:number
}){
  const groups=new Map<string,string[]>();
  for(const value of items){
    const a=JSON.parse(value), slot=a.path+":"+a.test_id, field=offer.fields[slot];
    if(!field||offer.disabled.includes(slot))continue;
    const key=a.path+" · "+tr("表单")+" "+(field.form+1);
    const list=groups.get(key)??[];
    list.push(value);
    groups.set(key,list);
  }
  return <>{Array.from(groups,([key,list])=>
    <button type="button" className={button+" wf-form-group"} key={key}
      disabled={list.length>remaining} onClick={()=>add(list)}>
      {tr("加入表单检查")} · {key} · {list.length}
    </button>)}</>;
}

export function DiscoverControls({disabled,discover}:{
  disabled:boolean;discover:(labels:boolean)=>void
}){
  const [labels,select]=useState(false);
  return <div className="wf-label-discovery">
    <button type="button" className={button} disabled={disabled}
      onClick={()=>discover(labels)}>{tr("发现页面与控件")}</button>
    <label><input type="checkbox" checked={labels} disabled={disabled}
      onChange={e=>select(e.target.checked)}/>{tr("同时在本机识别控件短标签")}</label>
    {labels&&<small>{tr("短标签仅供本次查看。发送给模型前需逐项勾选并确认。")}</small>}
  </div>
}

export function localLabel(offer:Inventory|undefined,t:TourRow):string|undefined{
  return t.digest ? offer?.labels[t.path+":"+t.digest] : undefined;
}

export function InteractionDraft({items,offer,port,code,apply}:{
  items:string[]; offer:Inventory; port:TourPort; code:string; apply:(next:string[])=>void
}){
  const [goal,setGoal]=useState("");
  const [pending,setPending]=useState(false);
  const [proposal,propose]=useState<string[]>([]);
  const [message,say]=useState("");
  const [shared,share]=useState<string[]>([]);
  const paths=new Set<string>();
  const candidates=items.slice(0,30).filter(raw=>{
    paths.add(JSON.parse(raw).path);
    return paths.size<=8;
  });
  const hints=candidates.map(v=>{
    const t=JSON.parse(v);
    return offer.disabled.includes(t.path+":"+t.test_id)?undefined:localLabel(offer,t);
  });
  async function generate(){
    setPending(true);say("");propose([]);
    try{
      const groups=new Map<string,number>();
      const controls=candidates.map(v=>{
        const t=JSON.parse(v);
        if(!groups.has(t.path))groups.set(t.path,groups.size);
        const label=shared.includes(v)?localLabel(offer,t):undefined;
        return {page:groups.get(t.path)!,type:t.kind??"toggle",
          ...offer.fields[t.path+":"+t.test_id],
          ...(label?{label}:{}),
          disabled:offer.disabled.includes(t.path+":"+t.test_id)};
      });
      const input={prompt:goal.trim(),controls,...(shared.length?{shareLabels:true}:{})};
      const info=await port({...input,action:"flow_provider"},code.trim());
      if(!info.name||!info.digest)throw Error();
      if(!await askConfirm([info.name,shared.length?
        tr("将发送以下目标、控件类型、页码、禁用状态和已勾选的短标签。请确认没有敏感信息。"):
        tr("发送下方目标及匿名控件类型、页码和禁用状态。不发送网址、页面文字、截图或输入值。"),
        tr("如有表单，将包含表单序号和必填标记。"),
        input.prompt,controls.map((c,i)=>"#"+(i+1)+" · P"+(c.page+1)+" · "+c.type+fieldHint(c.form==null?undefined:c)+
          (c.disabled?" · "+tr("已禁用"):"")+(c.label?" · "+c.label:"")).join("\n")].join("\n"),tr("起草交互顺序")))return;
      const response=await port({...input,action:"flow_plan",approved:info.digest},code.trim());
      const order=response.order;
      if(response.digest!==info.digest||!Array.isArray(order)||order.length>10||
         order.some(i=>!Number.isInteger(i)||i<0||i>=candidates.length)||new Set(order).size!==order.length)
        throw Error();
      // Paired clients may still use an older planner. Never adopt a partial order.
      const disabled=order.some(i=>controls[i].disabled);
      const ambiguous=order.some(i=>{
        const names=controls.filter(t=>!t.disabled&&t.page===controls[i].page&&
          t.type===controls[i].type).map(t=>t.label?.toLowerCase());
        return names.length>1&&(names.includes(undefined)||new Set(names).size!==names.length);
      });
      const mixed=order.some((i,j)=>controls[i].form!=null&&order.slice(0,j).some(k=>
        controls[k].page===controls[i].page&&controls[k].form!=null&&controls[k].form!==controls[i].form));
      if(response.blocked==="cross_form"||mixed)
        say(tr("建议混用了同页的多个表单，请手动选择目标表单。"));
      else if(response.blocked==="page_order"||order.some((i,j)=>j>0&&controls[i].page<controls[order[j-1]].page))
        say(tr("建议顺序与页面访问顺序冲突，请逐页选择。"));
      else if(response.blocked==="disabled"||disabled)
        say(tr("建议中有初始禁用的控件，未采用。请手动核对启用条件。"));
      else if(response.blocked==="ambiguous"||ambiguous)
        say(tr("同页有多个相同类型的控件，无法区分用途。请按位置手动选择。"));
      else if(response.blocked)throw Error();
      else if(!order.length)say(tr("没有可确认的操作。请核对目标或手动选择控件。"));
      else propose(order.map(i=>candidates[i]));
    }catch(error){
      say(tr(/\bHTTP 400\b/.test(String(error))
        ?"模型服务拒绝了规划请求。请检查模型兼容性，或手动选择控件。"
        :"模型不可用或草案无效，请手动选择控件。"))
    }
    finally{setPending(false)}
  }
  return <details className="wf-draft-controls">
    <summary>{tr("AI 建议交互顺序")}</summary>
    <small>{tr("默认仅发送匿名结构。请核对建议并自行指定预期。")}</small>
    {hints.some(Boolean)&&<fieldset className="wf-share-labels" disabled={pending}>
      <legend>{tr("允许发送的短标签")} · {shared.length}</legend>
      <small>{tr("同页同类控件需要不同的标签。请勿勾选姓名或其他敏感信息。")}</small>
      {candidates.map((v,i)=>hints[i]&&<label key={v}>
        <input type="checkbox" checked={shared.includes(v)} onChange={e=>{
          share(e.target.checked?[...shared,v]:shared.filter(x=>x!==v));propose([]);say("");
        }}/>
        <span><strong>{hints[i]}</strong><small>{actionLabel(JSON.parse(v))}</small></span>
      </label>)}
    </fieldset>}
    <textarea disabled={pending} value={goal} maxLength={600} placeholder={tr("填写脱敏的交互目标")}
      onChange={e=>{setGoal(e.target.value);propose([]);say("")}}/>
    <button type="button" disabled={!goal.trim()||pending} onClick={generate} className={button}>
      {tr(pending?"正在规划":"起草交互顺序")}
    </button>
    {message&&<small role="status">{message}</small>}
    {!!proposal.length&&<>
      <ol>{proposal.map(v=><li key={v}>{localLabel(offer,JSON.parse(v))} {actionLabel(JSON.parse(v))}</li>)}</ol>
      <button type="button" className={button} onClick={()=>apply(proposal)}>{tr("采用顺序，继续配置")}</button>
    </>}
  </details>;
}

export function WatchEditor({action,targets,update}:{
  action:TourRow;targets:TourRow[];update:(patch:TourRow)=>void
}){
  const w=action.watch;
  const [slot,pick]=useState(String(w?.slot??targets[0]?.slot??""));
  const [relation,choose]=useState<string>(w?.relation??"changed");
  const [value,write]=useState<string>(w?.value??"");
  const ref=targets.find(t=>String(t.slot)===slot);
  const needsValue=["equals","delta"].includes(relation);
  const valid=!needsValue||(/^-?(0|[1-9][0-9]{0,8})(\.[0-9]{1,6})?$/.test(value)&&
    (relation!=="delta"||Number(value)!==0));
  if(action.cents)return <div className="wf-watch">
    <small>{tr("旧版金额检查已保留。改用通用观察前请先移除旧条件。")}</small>
    <button type="button" className={button} onClick={()=>update({cents:undefined})}>{tr("移除旧条件")}</button>
  </div>;
  if(!targets.length&&!w)return <small className="wf-watch">{tr("没有可绑定的结果区域。当前只检查页面或按钮状态。")}</small>;
  return <details className="wf-watch">
    <summary>{tr("观察指定结果")}{w?" ✓":""}</summary>
    {targets.length>0&&<>
      <label>{tr("结果区域")}
        <select value={slot} onChange={e=>pick(e.target.value)}>
          {targets.map(t=><option key={t.slot} value={t.slot}>#{t.slot+1} · {tr("页面坐标")} {t.x}, {t.y}</option>)}
        </select>
      </label>
      <label>{tr("操作前后")}
        <select value={relation} onChange={e=>choose(e.target.value)}>
          {Object.entries(relationNames).map(([id,label])=><option key={id} value={id}>{tr(label)}</option>)}
        </select>
      </label>
      {needsValue&&<label>{tr("预期数值")}<input type="text" inputMode="decimal" maxLength={17} value={value}
        onChange={e=>write(e.target.value)} /></label>}
      <small>{tr("数值检查限单个十进制数。绑定后才进入计划。")}</small>
      <button type="button" className={button} disabled={!ref||!valid}
        onClick={()=>update({watch:{slot:ref!.slot,digest:ref!.digest,relation,...(needsValue?{value}:{})}})}>
        {tr("绑定结果")}
      </button>
    </>}
    {w&&<button type="button" className={button} onClick={()=>update({watch:undefined})}>{tr("移除结果条件")}</button>}
  </details>;
}
