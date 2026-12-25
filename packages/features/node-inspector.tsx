"use client";
import {useState, useLayoutEffect, type ReactNode} from "react";
import {X, Trash2, Play, Bot, LockKeyhole, Settings2, FileText, ArrowDownToLine, ArrowUpFromLine} from "lucide-react";
import {translate as tr} from "@testos/i18n";
import {capabilities, stepDriver, nodeGroups, type Step, type Proof, type Asset} from "@testos/platform/workflow";

import {inputKindsFor, inputLabels, inputUsage, type InputKind} from "@testos/platform/inputs";

type Props = {
  configureInput: (kind:InputKind)=>void;
  node: Step;
  nodes: Step[];
  icon: ReactNode;
  signal?: {panel:string;evidence?:boolean};
  proof?: Proof;
  time?: string;
  partial?: boolean;
  issue: string;
  close: ()=>void;
  settings: ()=>void;
  remove: ()=>void;
  disconnect: (id:string)=>void;
  debug: ()=>void;
  ask?: ()=>void;
  log: ()=>void;
  rename: (alias:string)=>void;
  status:(proof:Proof)=>string;
  children: ReactNode;
};
const tabs = ["配置","输入输出","执行记录"];
export function NodeInspector({configureInput,node,nodes,icon,proof,time,partial,issue,signal,close,settings,remove,disconnect,debug,ask,log,rename,status,children}:Props){
  const [tab,select]=useState(0);
  useLayoutEffect(()=>select(signal?.evidence?2:0),[signal]);
  const spec=capabilities[node.kind];
  const label=(n:Step)=> (nodes.indexOf(n)+1)+" · "+(n.alias?.trim()||tr(capabilities[n.kind].title));
  const downstream=nodes.filter(n=>n.after.includes(node.id));
  return <>
    <header className="node-header" data-group={spec.group}>
      {icon}
      <div><strong>{tr(spec.title)}</strong><small>{tr(nodeGroups[spec.group])} · {stepDriver(node)}</small></div>
      <button onClick={settings} title={tr("工作流属性")} aria-label={tr("编辑工作流属性")}><Settings2 size={16}/></button>
      <button aria-label={tr("收起属性")} onClick={close}><X size={16}/></button>
    </header>
    <div className="node-tabs">{tabs.map((t,i)=>
      <button key={t} aria-pressed={tab===i} onClick={()=>select(i)}>{tr(t)}</button>)}</div>
    <div className="node-scroll" key={tab}>
      {tab===0 && <>
        {issue && <div className="node-issue" role="status">{issue}</div>}
        {children}
        <details className="node-advanced"><summary>{tr("基本信息")}</summary>
          {!spec.protected && <label>{tr("节点名称")}<input maxLength={40} value={node.alias??""} placeholder={tr(spec.title)}
           onChange={e=>rename(e.target.value)}/></label>}
          <p>{tr(spec.detail)}</p>
        </details>
        {ask && <button className="button button-secondary node-ask" onClick={ask}>
          <Bot size={16}/>{tr("请 Agent 解读此节点")}</button>}
      </>}
      {tab===1 && <>
        {inputKindsFor(node).length>0 && <h3>{tr("输入节点")}</h3>}
        {inputKindsFor(node).map(kind=>{
          const ref=node.inputs?.find(r=>r.kind===kind);
          return <button type="button" className="input-port-row" key={kind} onClick={()=>configureInput(kind)}>
            <strong>{tr(inputLabels[kind])}</strong>
            <span>{ref ? tr("已绑定")+" · v"+ref.version : tr("未引用")} ↗</span>
            <small>{tr(inputUsage[kind])}</small>
          </button>;
        })}
        <h3><ArrowDownToLine size={15}/>{tr("上游依赖")}</h3>
        <small>{(node.kind==="assertion"||node.kind==="metric")?tr("读取本轮 UI 巡检证据 · ui.v1"):tr("连线仅指定执行顺序，不传递凭据。")}</small>
        {!node.after.length && <p>{tr("暂无上游节点")}</p>}
        {node.after.map(id=>{
          const upstream=nodes.find(n=>n.id===id);
          return <div className="node-edge" key={id}>
            {upstream?label(upstream):tr("缺少上游节点")}
            <button onClick={()=>disconnect(id)} aria-label={tr("断开连接")+" "+(upstream?label(upstream):id)}><X size={15}/></button>
          </div>})}
        <h3><ArrowUpFromLine size={15}/>{tr("输出")}</h3>
        <p>{tr(spec.output)}</p>
        {downstream.map(n=><div className="node-edge" key={n.id}>{label(n)}</div>)}
      </>}
      {tab===2 && <>
        {!proof ? <p>{tr("当前计划尚无此节点的执行记录")}</p> : <>
          <strong>{status(proof)}</strong>
          {time && <small>{new Date(time).toLocaleString()}</small>}
          {partial && <p>{tr("局部结果不能替代完整回归。")}</p>}
          <p>{proof.note}</p>{proof.detail&&<p>{proof.detail}</p>}
          {proof.id && <code>{proof.id}</code>}{proof.hash && <code>{node.kind==="ui"||node.kind==="assertion"||node.kind==="metric"?"SHA-256":tr("配置指纹")} · {proof.hash}</code>}
          <button className="button button-secondary" onClick={log}>{tr("执行日志")}</button>
        </>}
      </>}
    </div>
    <footer className="node-footer">
      {spec.protected ? <>
        <small><LockKeyhole size={14}/>{tr("系统节点")}</small>
        <button className="button button-secondary" disabled={!proof} onClick={log}><FileText size={15}/>{tr("查看报告")}</button>
      </> : <>
        <button className="node-delete" onClick={remove}><Trash2 size={15}/>{tr("删除节点")}</button>
        <button className="button button-secondary flow-debug" onClick={debug}><Play size={14}/>{tr("调试此节点")}</button>
      </>}
    </footer>
  </>;
}

// Keep the original frozen payload for comparison and approval. Only display known fields here.
export function ScenarioDetails({asset}:{asset?:Asset}) {
  if (!asset) return null;
  let data:Record<string,unknown>={};
  try {
    const raw=JSON.parse(asset.detail);
    if (raw && typeof raw==="object") data=raw;
  } catch { /* Keep the source visible even for older snapshots. */ }
  const stages=Array.isArray(data.stages)?data.stages.filter(s=>typeof s?.duration==="string" && Number.isFinite(s?.target)):[];
  const slo=Array.isArray(data.slo)?data.slo.filter(s=>typeof s?.metric==="string" && typeof s?.expression==="string"):[];
  return <>
    {stages.length>0 && <section><h3>{tr("负载阶段")}</h3>
      {stages.map((s,i)=><div className="node-edge" key={i}>{s.duration}<strong>{s.target} VU</strong></div>)}
    </section>}
    {slo.length>0 && <section><h3>{tr("验收标准")}</h3>
      {slo.map((s,i)=><div className="node-edge" key={i}>{s.metric}<code>{s.expression}</code></div>)}
    </section>}
    <details><summary>{tr("固定场景配置")}</summary><code>{asset.detail}</code></details>
  </>;
}
