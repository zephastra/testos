import {translate as tr} from "@/lib/i18n";
import type { LocalTools, LocalResult, Probe } from "@testos/platform/professional";
import type {Step, Proof} from "@testos/platform/workflow";
import {call} from "./desktopRuntime";

export const localTools:LocalTools = {
  sources:root=>call("professional",{action:"form_sources",root}),
  compile:(root,profile,moves)=>call("professional",{action:"form_compile",root,profile,moves}),
  suggest:(form,approved)=>call("professional",{action:"form_suggest",form,approved}),
  scan:p=>call("professional",{...p,action:"scan"}),
  preview:p=>call("professional",{...p,action:"discover_preview"}),
  discover:(p,approved)=>call("professional",{...p,approved,action:"discover_run"}),
  open:(root,ref)=>call("professional",{root,ref,action:"open"}),
  save:(root,text,fixture)=>call("professional",{root,text,fixture,action:"save"}),
  result:(root,pin)=>call("professional",{root,...pin,action:"result"}),
};

function reading(r:LocalResult) {
  return [r.validity, tr("响应")+" "+r.response, tr("延迟")+" "+r.performance,
    r.requests!=null && r.requests+" "+tr("次请求"),
    r.p95_ms!=null && "P95 "+r.p95_ms.toFixed(2)+" ms"].filter(Boolean).join(" · ");
}
const operation=(name:string)=>tr(name==="create"?"新增":name==="update"?"修改":"删除");
function details(r:LocalResult) {
  if(r.lifecycle)return [
    "UI · API · SQLite",
    ...r.lifecycle.map((step,i)=>(i+1)+" · "+operation(step.operation)+" · "+step.business),
    ...(r.discrepancies??[]),
    tr("环境恢复")+" · "+r.recovery,
  ].join("\n");
  if(r.steps) return [
    "UI "+r.steps.ui+" · API "+r.steps.api+" · k6 "+r.steps.load,
    "SQLite · "+(r.data_changed===true?tr("数据已变化"):r.data_changed===false?tr("数据未变化"):tr("未核实")),
    ...(r.consistency||[]).map((v,i)=>tr("接口与数据一致性")+" #"+(i+1)+" · "+v),
    tr("环境恢复")+" · "+r.recovery+" · "+tr("缺口")+" "+r.gaps,
  ].join("\n");
  if(!r.segments) return reading(r);
  return [r.segments.length+"/"+r.requested+" · "+r.measured_seconds+"s · "+r.requests+" "+tr("次请求"),
    ...r.segments.map((v,i)=>"#"+(i+1)+" "+reading(v)),
    tr("段间未测秒数")+" · "+(r.between_windows_seconds?.map(x=>x??"?").join(" / ")||"—"),
    ...(r.parts||[])].join("\n");
}

export async function professional(n:Step,approved?:string,root?:string):Promise<Probe> {
  const verification=n.kind==="verification";
  const form=verification&&n.ref.startsWith("form:");
  const action=(verification?"verify":"load")+(approved?"_run":"_preview");
  const data=await call("professional",{action,approved:approved??"",root:root??"",url:n.url,quick:n.quick,ref:n.ref});
  if(!approved){
    if(!(form?/^[a-f0-9]{32}\.[a-f0-9]{64}$/:/^[a-f0-9]{64}$/).test(data.digest))throw Error("Invalid preview");
    const review=form?[
      root,tr("连续表单验证")+" · "+data.scope.adapter+" · "+data.adapter_sha.slice(0,12),
      tr("恢复受管副本")+" · "+data.fixture,
      tr("每步提交后核对两处页面、接口与数据库。仅恢复受管 SQLite 副本，适配器以当前用户权限运行。"),
      ...data.scope.steps.map((step:{plan:{operation:string;record:number;submit:string;role:string;before:number|null;after:number|null}},i:number)=>{
        const p=step.plan;
        return (i+1)+" · "+operation(p.operation)+" #"+p.record+" · "+p.role+" · POST "+p.submit+" · "+(p.before??"∅")+" → "+(p.after??"∅");
      }),
      tr("请展开完整计划核对所有动作、字段、判据与资源。")
    ].join("\n"):verification?
      [root,data.fixture?tr("恢复受管副本")+" · "+data.fixture:tr("数据库不会自动还原"),
        tr("会保存页面截图，GET 请求也可能影响数据。"),
        "UI · "+data.scope.ui.pages.join(" · ")+" · "+tr("交互")+" × "+data.scope.ui.toggles.length+
          " · "+tr("动态文字")+" × "+(data.scope.ui.dynamic_text?.length??0),
        ...data.scope.api.steps.map((s:{path:string;status:number})=>"GET "+s.path+" → "+s.status),
        "k6 · "+data.scope.load.path+" · "+data.scope.load.users+" VU × "+data.scope.load.seconds+
          "s · 2xx + “"+data.scope.load.contains+"” · "+(data.scope.load.p95_ms?"P95 < "+data.scope.load.p95_ms+" ms":tr("仅观测延迟")),
        "SQLite · "+data.scope.unchanged.file+" / "+data.scope.unchanged.table+" · "+tr("预期行数")+" "+data.scope.unchanged.rows,
        tr("接口与数据一致性")+" × "+(data.scope.consistency?.matches.length??0),
        tr("请展开完整计划核对所有动作、字段、判据与资源。")].join("\n"):
      [data.stages.map((s:{duration:string;target:number})=>s.duration+" → "+s.target+" VU").join(" · "),
        tr("计划总时长")+" "+data.seconds+"s",tr("运行期间请保持应用打开，停止工作流仅阻止后续节点。")].join("\n");
    return {digest:data.digest,version:data.version,review,...(verification?{scope:JSON.stringify(data.scope,null,2)}:{})};
  }
  const r:LocalResult=data.result;
  if(data.digest!==approved||r.plan!==approved||r.release!=="UNDECIDED"||
    !["PASS","BLOCK","INCONCLUSIVE"].includes(r.gate)||
    !/^[a-f0-9]{32}$/.test(r.id)||!/^[a-f0-9]{64}$/.test(data.sha)||
    data.kind!==(form?"form":verification?"verification":(n.quick?.segments??1)>1?"series":"load"))
    throw Error("Invalid measurement");
  const proof: Proof={
    id:r.id,hash:data.sha,state:r.gate==="PASS"?"done":"review",
    verdict:r.gate==="PASS"?"PASS":r.gate==="BLOCK"?"FAIL":"INCONCLUSIVE",
    note:r.gate,detail:details(r),
    professional:{kind:data.kind,plan:approved,measuredOnly:!verification&&!n.quick?.p95,
      changed:r.data_changed===true,gaps:r.gaps??0},
  };
  return {digest:approved,version:"",proof};
}
