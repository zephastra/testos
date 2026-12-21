"use client";
import { useRef, type ReactNode } from "react";
import { ArrowRight, ChevronRight, FileSearch, GitMerge, Link2, Plus, Unplug } from "lucide-react";
import { translate as tr } from "@testos/i18n";
import { inputLabels, type InputKind } from "@testos/platform/inputs";
import { capabilities, stepDriver, order, type Kind, type Proof, type Step } from "@testos/platform/workflow";

type Input = { id:string; kind:InputKind; draft:boolean; targets:string[] };
type Props = {
  nodes: Step[];
  inputs: Input[];
  active?: string;
  states?: Record<string,Proof>;
  problem:(n:Step)=>string;
  nodeStatus:(n:Step)=>string;
  settings:(n:Step)=>string|undefined;
  status:(p:Proof)=>string;
  icon:(k:Kind)=>ReactNode;
  focus:(id:string)=>void;
  editSource:(id:string)=>void;
  viewEvidence:(id:string)=>void;
  add:()=>void;
};

const number = (i:number) => String(i+1).padStart(2,"0");
const label = (n:Step) => n.alias?.trim() || tr(capabilities[n.kind].title);

function tone(proof:Proof|undefined, gap:string) {
  if (!proof) return gap ? "warning" : "idle";
  if (proof.business==="BLOCK" || proof.verdict==="FAIL" || proof.state==="blocked") return "danger";
  if (proof.state==="running") return "active";
  if (proof.state!=="done" || proof.verdict==="INCONCLUSIVE") return "warning";
  return "done";
}

// Read the same graph as the canvas. Inputs are references, never extra execution steps.
export function WorkflowSteps({nodes,inputs,active,states,problem,nodeStatus,settings,status,
  icon,focus,editSource,viewEvidence,add}:Props) {
  const rows=useRef(new Map<string,HTMLButtonElement>());
  let sorted=nodes;
  let issue="";
  try { sorted=order(nodes); }
  catch (e) { issue=tr((e as Error).message); }
  // Canvas, preflight and Agent references use the original node index even after sorting.
  const ordinal=(n:Step)=>number(nodes.findIndex(item=>item.id===n.id));
  const problems=sorted.filter(n=>problem(n));
  const loose=inputs.filter(input=>!input.targets.length);
  const jump=(id:string)=>{
    focus(id);
    const row=rows.current.get(id);
    row?.focus({preventScroll:true});
    row?.scrollIntoView({block:"nearest"});
  };
  const inputChip=(item:Input)=><button type="button" key={item.id} className="step-chip"
    data-draft={item.draft} onClick={()=>editSource(item.id)}>
    {item.draft?<Unplug size={13}/>:<Link2 size={13}/>}
    {tr(inputLabels[item.kind])}{item.draft&&" · "+tr(item.targets.length?"待应用输入":"未连接")}
  </button>;
  return <div className="flow-list">
    <div className="step-sheet">
      <div className="step-heading">
        <div>
          <h2>{tr("执行步骤")} <span>{sorted.length}</span></h2>
          <small>{tr("输入节点")} · {inputs.length}　{tr("执行依赖")} · {nodes.reduce((sum,n)=>sum+n.after.length,0)}</small>
        </div>
        {!!problems.length&&<button type="button" className="step-fix" onClick={()=>jump(problems[0].id)}>
          {tr("待完善")} · {problems.length}<ArrowRight size={14}/>
        </button>}
        <button type="button" className="button button-secondary" onClick={add}><Plus size={15}/>{tr("添加节点")}</button>
      </div>
      {!issue&&sorted.some((n,i)=>n.id!==nodes[i].id)&&<small>{tr("按依赖顺序排列，编号与画布一致。")}</small>}
      {issue&&<p className="step-warning" role="status">{tr("执行顺序待确认")} · {issue}</p>}
      {!!loose.length&&<div className="step-links step-loose">
        <small>{tr("未连接的输入")}</small>{loose.map(inputChip)}
      </div>}
      <ol className="step-track">
        {sorted.map(n=>{
          const cap=capabilities[n.kind], result=states?.[n.id], gap=problem(n);
          const linked=inputs.filter(item=>item.targets.includes(n.id));
          const summary=settings(n)?.trim().replace(/\n/g," · ");
          const text=result ? result.business||status(result) : nodeStatus(n);
          return <li key={n.id} data-group={cap.group} data-tone={tone(result,gap)}>
            <span className="step-number" title={tr("画布编号")}>{ordinal(n)}</span>
            <div className="step-record" data-current={active===n.id}>
              <button type="button" className="wf-row step-main" onClick={()=>focus(n.id)}
                ref={el=>{if(el)rows.current.set(n.id,el);else rows.current.delete(n.id)}}
                aria-current={active===n.id?"step":undefined}>
                <span className="step-icon">{icon(n.kind)}</span>
                <span className="step-description"><strong>{label(n)}</strong>
                  <small>{n.alias?.trim()&&tr(cap.title)+" · "}{stepDriver(n)}</small>
                </span>
                <span className="step-status">{text}</span><ChevronRight size={16}/>
                <span className="step-summary">{summary||tr(cap.output)}</span>
                {gap&&gap!==summary&&<span className="step-gap">{gap}</span>}
              </button>
              {(!!n.after.length||!!linked.length||result)&&<div className="step-links">
                {!!n.after.length&&<small><GitMerge size={13}/>{tr("上游依赖")}</small>}
                {n.after.map(id=>{
                  const j=sorted.findIndex(row=>row.id===id);
                  return j<0?<small key={id}>{tr("缺少上游节点")}</small>:
                    <button type="button" key={id} className="step-chip" onClick={()=>jump(id)}>
                      {ordinal(sorted[j])} · {label(sorted[j])}
                    </button>;
                })}
                {linked.map(inputChip)}
                {result&&<button type="button" className="step-evidence" onClick={()=>viewEvidence(n.id)}>
                  <FileSearch size={14}/>{tr("执行记录")}
                </button>}
              </div>}
            </div>
          </li>;
        })}
      </ol>
    </div>
  </div>;
}
