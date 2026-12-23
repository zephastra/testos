import {FormSequenceSettings} from "./form-sequence";
import {useEffect, useRef, useState} from "react";
import {FileJson, FolderOpen, ScanSearch} from "lucide-react";
import {translate as tr} from "@testos/i18n";
import type {LocalTools, Pin} from "@testos/platform/professional";
import type {Proof,Step} from "@testos/platform/workflow";

const secondary="button button-secondary";
type Props={
  node:Step; tools:LocalTools; root:string; select:()=>void;
  patch:(value:Pick<Step,"ref"|"url">)=>void;
};
const defaults={origin:"",page:"/",assets:"",path:"",field:"",file:"",table:"",rows:"",
  probe:"",marker:"",p95:"",fixture:""};
type Field = keyof typeof defaults;
const pretty=(v:unknown)=>JSON.stringify(v,null,2);

export function VerificationSettings({node,tools,root,select,patch}:Props) {
  const [fields,set]=useState(defaults);
  const [text,edit]=useState("");
  const [advanced,expand]=useState(false);
  const [sequence,setSequence]=useState(/^(form|text):/.test(node.ref));
  const [busy,setBusy]=useState(false);
  const [error,warn]=useState("");
  const [scan,inventory]=useState<Awaited<ReturnType<LocalTools["scan"]>>>();
  const [preview,review]=useState<Awaited<ReturnType<LocalTools["preview"]>>>();
  const [proposal,offer]=useState<Awaited<ReturnType<LocalTools["discover"]>>>();
  const [selected,choose]=useState<number[]>([]);
  const alive=useRef(false);
  const locked=!!node.ref;
  useEffect(()=>{
    alive.current=true;
    if(root&&node.ref)void task(async()=>{
      const saved=await tools.open(root,node.ref);
      if(alive.current){edit(pretty(saved.plan));set(f=>({...f,fixture:saved.fixture}));expand(true)}
    });
    return ()=>{alive.current=false};
  },[]);
  async function task(work:()=>Promise<void>){
    warn("");setBusy(true);
    try{await work()}catch(e){if(alive.current)warn(String(e))}
    finally{if(alive.current)setBusy(false)}
  }
  const {origin,page,assets,path,field,file,table,rows,probe,marker,p95,fixture}=fields;
  const target={root,origin,page,assets:assets.trim().split(/\s+/).filter(Boolean)};
  function input(k:Field,label:string,hint:string){
    return <label>{tr(label)}
      <input value={fields[k]} placeholder={hint} autoComplete="off"
        onChange={e=>{
          set({...fields,[k]:e.target.value});
          if(["origin","page","assets"].includes(k)){
            review(undefined);offer(undefined);inventory(undefined);choose([]);
          }
        }}/>
    </label>;
  }
  async function scanScope(){
    const next=await tools.scan(target);
    if(!alive.current)return;
    inventory(next);
    const endpoints=(next.api?.steps??[]).flatMap(s=>Object.entries(s.fields).filter(([,v])=>v==="array").map(([field])=>({field,path:s.path})));
    if(endpoints.length===1&&!field&&!path)set(f=>({...f,...endpoints[0]}));
    const approved=await tools.preview(target);
    if(alive.current)review(approved);
  }
  async function discover(){
    const found=await tools.discover(target,preview!.digest);
    if(alive.current){offer(found);choose([])}
  }
  const plan=proposal&&{
    ui:{...proposal.ui,dynamic_text:proposal.discovery.dynamic_candidates.filter((_,i)=>selected.includes(i))},
    api:{origin,steps:[{path,fields:{[field]:"array"}}]},
    consistency:{matches:[{step:1,path:[field],operation:"length",database:"rows"}]},
    unchanged:{file,table,rows:Number(rows)},
    load:{path:probe,contains:marker,p95_ms:p95?Number(p95):null,users:1,seconds:5},
  };
  const ready=!!proposal?.discovery.actions&&[path,field,file,table,probe,marker].every(v=>v.trim())&&
    /^\d{1,7}$/.test(rows)&&(!p95||/^[1-9]\d{0,4}$/.test(p95));
  async function save(){
    const saved=await tools.save(root,advanced?text:pretty(plan),fixture);
    if(alive.current)patch({url:saved.url,ref:saved.ref});
  }
  return <section className="wf-local">
    <button type="button" className={secondary} onClick={select} disabled={busy}><FolderOpen size={15}/>{tr(root?"更换工程目录":"选择工程目录")}</button>
    {root&&<small>{root}</small>}
    {error&&<div className="node-issue" role="alert">{error}</div>}
    {busy&&<small role="status">{tr("正在核对本机范围…")}</small>}
    {root&&<fieldset disabled={busy}>
      {locked?<><strong>{node.ref.startsWith("text:")?tr("AI 文本表单"):sequence?tr("连续表单验证"):node.url}</strong>
        <small>{tr("计划已固定")} · {node.ref.slice(0,12)}</small>
        {fixture&&<small>{tr("恢复受管副本")} · {fixture}</small>}
        {text&&<details><summary>{tr("完整计划")}</summary><pre>{text}</pre></details>}
        <button type="button" className={secondary} onClick={()=>patch({url:"",ref:""})}>{tr("重新配置")}</button>
      </>:<>
        {!sequence&&<small>{tr("仅限隔离的本机服务与公开测试数据。请勿填写凭据。")}</small>}
        <label>{tr("配置方式")}<select value={sequence?"sequence":advanced?"json":"form"} onChange={e=>{
          setSequence(e.target.value==="sequence");
          const next=e.target.value==="json";
          if(next&&plan&&!text)edit(pretty(plan));
          if(!next)set(f=>({...f,fixture:""}));expand(next);warn("");
        }}>
          <option value="form">{tr("引导配置")}</option><option value="json">{tr("导入或编辑计划")}</option>
          <option value="sequence">{tr("连续表单验证")}</option>
        </select></label>
        {sequence?<FormSequenceSettings key={root} {...{node,tools,root,patch}}/>:<>
        {advanced?<><label className={secondary}><FileJson size={16}/>verify.json
          <input hidden type="file" accept=".json" onChange={e=>{
            const f=e.target.files?.[0];
            if(f)void task(async()=>{if(f.size>65536)throw Error("64 KiB");edit(await f.text())});
            e.target.value="";
          }}/>
        </label><textarea aria-label="verify.json" value={text} rows={12} maxLength={65536} onChange={e=>edit(e.target.value)}/>
          {input("fixture","受管副本编号（可选）","32 hex")}
        </>:<>
          <strong>01 · {tr("发现页面与接口")}</strong>
          {input("origin","服务地址","http://127.0.0.1:8080")}
          {input("page","入口路径","/")}
          {input("assets","允许的静态资源（空格分隔）","/app.js /app.css")}
          <button className={secondary} type="button" disabled={!origin||!page} onClick={()=>task(scanScope)}>
            <ScanSearch size={15}/>{tr("扫描工程并预览")}
          </button>
          {scan&&<small>{tr("测试文件")} {scan.inventory.tests} · OpenAPI GET {scan.api?.steps.length??0}
            {scan.gaps.some(g=>["partial_inventory","partial_api_scope","spec_limit","unsupported_spec"].includes(g))&&" · "+tr("扫描范围不完整")}</small>}
          {preview&&<>
            <small>Chromium {preview.version} · {origin}{page}<br/>{tr("仅访问上述页面和允许的资源。GET 请求可能影响数据。")}</small>
            <button type="button" className={secondary} onClick={()=>task(discover)}>{tr("确认访问并发现控件")}</button>
          </>}
          {proposal&&<>
            <small role="status">{tr("可逆操作")} {proposal.discovery.actions} · {tr("缺口")} {proposal.discovery.gaps}</small>
            {proposal.discovery.suggested_assets.length>0&&<small>{tr("待核对的资源")} · {proposal.discovery.suggested_assets.join(" ")}</small>}
            {!proposal.discovery.actions&&<small>{tr("未找到可复位控件，请核对资源、入口或导入完整计划。")}</small>}
            {proposal.discovery.dynamic_candidates.length>0&&<details><summary>{tr("动态文字（默认全部核对）")}</summary>
              <small>{tr("仅勾选与验收无关的时间或标识。")}</small>
              {proposal.discovery.dynamic_candidates.map((rule,i)=><label key={i}>
                <input type="checkbox" checked={selected.includes(i)} onChange={e=>choose(e.target.checked?[...selected,i]:selected.filter(v=>v!==i))}/>
                {String(rule.tag)} #{String(rule.ordinal)} · {String(rule.kind)}
              </label>)}
            </details>}
          </>}
          <strong>02 · {tr("校验列表与数据库")}</strong>
          <small>{tr("要求接口数组长度等于表行数，测试前后行数保持不变。数据库不会自动还原。")}</small>
          {input("path","GET 路径","/items")}
          {input("field","数组字段","items")}
          {input("file","工程根目录的 SQLite 文件","data.sqlite")}
          <div className="wf-local-pair">{input("table","表名","items")}{input("rows","预期行数","0")}</div>
          <strong>03 · {tr("验证负载响应")}</strong>
          <small>k6 · GET · 1 VU × 5s · 2xx</small>
          {input("probe","负载路径","/status")}
          {input("marker","响应关键字","ready")}
          {input("p95","P95 上限 (ms)",tr("仅观测延迟"))}
          {ready&&<details><summary>{tr("完整计划")}</summary><pre>{pretty(plan)}</pre></details>}
        </>}
        <button type="button" className="button button-primary" disabled={advanced?!text.trim():!ready} onClick={()=>task(save)}>{tr("保存到节点")}</button></>}
      </>}
    </fieldset>}
  </section>;
}

export function EvidenceReader({tools,root,item}:{tools:LocalTools;root:string;item:Proof}){
  const [state,set]=useState("");
  const [link,show]=useState(false);
  const [git,enable]=useState(false);
  const pin=item.professional;
  if(!pin||!item.id||!item.hash||!/^[a-f0-9]{32}$/.test(item.id)||!/^[a-f0-9]{64}$/.test(item.hash)||
     !["verification","load","series","form","browser"].includes(pin.kind))return null;
  const ref:Pin={kind:pin.kind,id:item.id,sha:item.hash};
  const verification=pin.kind==="verification";
  const args=verification?"--verification "+ref.id+" --verification-sha "+ref.sha:"--measurement "+[pin.kind,ref.id,ref.sha].join(":");
  async function check(){
    set(tr("正在核对本机范围…"));show(false);
    try{
      const result=await tools.result(root,ref);
      if(result.plan!==pin?.plan)throw Error();
      if(result.gate!==(item.verdict==="FAIL"?"BLOCK":item.verdict))throw Error();
      set(tr("原始证据已核对")+" · "+result.gate);enable(result.mcp);show(true);
    }catch{set(tr("无法核实原始证据，请检查工程目录与记录完整性。"))}
  }
  return <details className="wf-local-read">
    <summary>{tr("复核证据与 Agent 接入")}</summary>
    <button type="button" className={secondary} onClick={check}>{tr("重新核对证据")}</button>
    <p role="status">{state}</p>
    {link&&git&&<>
      <p>{tr("在原 Git 工程根目录使用已安装的 TestOS CLI。此配置只允许读取本次结果。")}</p>
      <code>testos mcp --project . --local-only {args}</code>
      {verification&&item.verdict==="FAIL"&&<><p>{tr("复测需要单独批准。以下命令只预览，不执行。")}</p>
        <code>testos approve-retest {ref.id} --sha {ref.sha} --project .</code></>}
    </>}
    {link&&!git&&<p>{tr("Agent 接入仅支持运行前已选择的本机 Git 工程根目录。")}</p>}
  </details>;
}
