import {useState} from "react";
import {translate as tr} from "@testos/i18n";
import type {LocalTools, FormAdvice} from "@testos/platform/professional";
import type {Step} from "@testos/platform/workflow";

const primary="button button-primary";
const secondary="button button-secondary";
type Props={
  node:Step; tools?:LocalTools; root?:string;
  patch:(value:Pick<Step,"ref"|"url">)=>void;
};

export function FormSequenceSettings({node,tools,root,patch}:Props){
  const [ref,setRef]=useState(node.ref);
  const [busy,setBusy]=useState(false);
  const [error,warn]=useState("");
  const valid=/^form:[a-f0-9]{64}$/.test(ref);
  async function bind(){
    if(!valid||busy||node.ref)return;
    setBusy(true);
    warn("");
    try {
      if(tools&&root)await tools.open(root,ref);
      patch({ref,url:""});
    } catch {warn(tr("本机未找到匹配的计划。请核对工程、适配器与受管副本。"))}
    finally {setBusy(false)}
  }
  return <section className="wf-sequence">
    {!tools&&<strong>{tr("连续表单验证")}</strong>}
    <small>{tr("新增后修改同一条记录，每步核对表单、汇总页、接口和数据库。仅在计划明确指定时删除新记录。")}</small>
    {!tools&&<p>{tr("网页仅保存计划引用。请在原电脑的桌面端核对完整计划并授权执行。")}</p>}
    {node.ref?<><code>{node.ref}</code>
      <button type="button" className={secondary} onClick={()=>{setRef("");patch({url:"",ref:""})}}>{tr("重新配置")}</button></>:
    <><label>{tr("本机计划引用")}<input autoComplete="off" value={ref} placeholder="form:…" maxLength={80}
      disabled={busy} onChange={e=>{setRef(e.target.value.trim());warn("")}}/></label>
      <button className={primary} type="button" disabled={busy||!valid} onClick={bind}>
        {tr(tools?"核对并绑定计划":"保存计划引用")}</button>
      {error&&<p role="alert">{error}</p>}
      <details><summary>{tr("如何获取计划引用")}</summary>
        <p>{tr("准备受管 SQLite 副本与可信的本地适配器，在工程目录预览计划。复制返回的 workflow 字段。")}</p>
        <code>testos form-check sequence.json --adapter harness.py --fixture &lt;ID&gt; --workflow</code>
      </details>
      {tools?.suggest&&<FormAdvicePanel request={tools.suggest}/>}
    </>}
  </section>;
}

function FormAdvicePanel({request}:{request:NonNullable<LocalTools["suggest"]>}){
  const [goal,write]=useState("");
  const [min,lower]=useState("");
  const [max,upper]=useState("");
  const [advice,show]=useState<FormAdvice>();
  const [busy,lock]=useState(false);
  const [error,warn]=useState("");
  const valid=!!goal.trim()&&[min,max].every(v=>/^-?\d+$/.test(v)&&Math.abs(Number(v))<=1e9)&&Number(min)<=Number(max);
  async function ask(){
    if(!valid||busy)return;
    lock(true);warn("");
    try{
      show(await request({requirement:goal.trim(),minimum:Number(min),maximum:Number(max),
        controls:["number","submit"]},advice?.digest));
    }catch{show(undefined);warn(tr("未取得有效建议。请核对默认模型或手动编写计划。"))}
    finally{lock(false)}
  }
  const p=advice?.proposal;
  return <details><summary>{tr("用 AI 建议数值样本")}</summary>
    <p>{tr("单个数字输入框和提交按钮。只填写公开需求，建议需人工核对，不会改动计划。")}</p>
    <fieldset disabled={busy} onChange={()=>{show(undefined);warn("")}}>
      <label>{tr("公开需求")}<textarea rows={3} maxLength={500} value={goal} onChange={e=>write(e.target.value)}/></label>
      <div className="wf-bounds">
        <label>{tr("最小整数")}<input inputMode="numeric" value={min} onChange={e=>lower(e.target.value)}/></label>
        <label>{tr("最大整数")}<input inputMode="numeric" value={max} onChange={e=>upper(e.target.value)}/></label>
      </div>
    </fieldset>
    {valid&&<small>{tr("本机边界样本")} · {[...new Set([Number(min),Math.floor((Number(min)+Number(max))/2),Number(max)])].join(" / ")}</small>}
    {advice?.digest&&<p>{advice.model} · {advice.destination}<br/>{tr("发送上述需求、数值范围与匿名控件类型，调用一次。")}</p>}
    {!p&&<button className={secondary} type="button" disabled={!valid||busy} onClick={ask}>
      {tr(busy?"正在处理…":advice?.digest?"确认发送":"预览请求")}</button>}
    {p&&<div role="status">
      <strong>{tr(advice?.status==="CLARIFY"?"需要补充需求":"建议草稿")}</strong>
      {p.initial!=null&&<p>{tr("新增值")} · {p.initial}{p.edited!=null&&<> → {tr("修改值")} · {p.edited}</>}</p>}
      <p>{tr("预期指标")} · {tr(p.expectation==="sum"?"合计":p.expectation==="count"?"记录数":"未确定")}</p>
      {p.question&&<p>{p.question}</p>}
    </div>}
    {error&&<p role="alert">{error}</p>}
  </details>;
}
