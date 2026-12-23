import {useEffect,useRef,useState} from "react";
import {translate as tr} from "@testos/i18n";
import type {LocalTools, FormAdvice, FormMove, FormProfile, FormGeneration, TextSurvey, TextProposal} from "@testos/platform/professional";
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
  const valid=/^(form|text):[a-f0-9]{64}$/.test(ref);
  const [mode,setMode]=useState(node.ref.startsWith("text:")?"text":"number");
  const alive=useRef(false);
  useEffect(()=>{alive.current=true;return ()=>{alive.current=false}},[]);
  async function draft(profile:string,params:FormGeneration){
    if(!tools?.generate||!root||busy||node.ref)return;
    setBusy(true);warn("");
    try{
      const result=await tools.generate(root,profile,params);
      if(!alive.current)return;
      if(result.execution!=="NOT_RUN")throw Error();
      if(result.status==="NEEDS_REVIEW")return result.actions;
      if(!params.expected||!params.api_rows||!params.page_rows||!/^form:[a-f0-9]{64}$/.test(result.workflow))throw Error();
      patch({ref:result.workflow,url:""});
    }catch{throw Error(tr("无法生成计划，请核对字段约束、预期和明细位置。"))}
    finally{setBusy(false)}
  }
  async function generate(profile:string,moves:FormMove[]){
    if(!tools?.compile||!root||busy||node.ref)return;
    setBusy(true);warn("");
    try{
      const result=await tools.compile(root,profile,moves);
      if(!/^form:[a-f0-9]{64}$/.test(result.workflow))throw Error();
      if(alive.current)patch({ref:result.workflow,url:""});
    }catch{warn(tr("无法生成计划，请核对来源、记录顺序与数值范围。"))}
    finally{setBusy(false)}
  }
  async function bind(){
    if(!valid||busy||node.ref)return;
    setBusy(true);
    warn("");
    try {
      if(tools&&root)await tools.open(root,ref);
      if(alive.current)patch({ref,url:""});
    } catch {warn(tr("本机未找到匹配的计划。请核对工程、适配器与受管副本。"))}
    finally {setBusy(false)}
  }
  const textMode=mode==="text"&&!!tools;
  const existing=<>
    <label>{tr("本机计划引用")}<input autoComplete="off" value={ref}
      placeholder={!tools?"form:… / text:…":textMode?"text:…":"form:…"} maxLength={80}
      disabled={busy} onChange={e=>{setRef(e.target.value.trim());warn("")}}/></label>
    <button className={textMode?secondary:primary} type="button"
      disabled={busy||!valid||!!tools&&ref.startsWith("text:")!==textMode} onClick={bind}>
      {tr(tools?"核对并绑定计划":"保存计划引用")}</button>
  </>;
  return <section className="wf-sequence">
    {!tools&&<strong>{tr("连续表单验证")}</strong>}
    {tools?.textSources&&tools.textPropose&&root&&!node.ref&&
      <label>{tr("表单类型")}<select disabled={busy} value={mode} onChange={e=>{setMode(e.target.value);setRef("");warn("")}}>
        <option value="number">{tr("数值表单")}</option><option value="text">{tr("AI 文本表单")}</option>
      </select></label>}
    {(mode==="text"||ref.startsWith("text:"))?
      <small>{tr("仅在受管副本中新增一条虚构记录，可再修改一次。每次提交后核对页面和 SQLite。")}</small>:
      <small>{tr("可连续操作多条新记录，每步核对表单、汇总页、接口和数据库。执行前需单独授权。")}</small>}
    {!tools&&<p>{tr("网页仅保存计划引用。请在原电脑的桌面端核对完整计划并授权执行。")}</p>}
    {node.ref?<><code>{node.ref}</code>
      <button type="button" className={secondary} onClick={()=>{setRef("");patch({url:"",ref:""})}}>{tr("重新配置")}</button></>:
    <>{mode==="text"&&tools?.textSources&&tools.textPropose&&root?
      <TextPlanner key={root} root={root} sources={tools.textSources} request={tools.textPropose}
        busy={busy} lock={setBusy} bind={workflow=>patch({ref:workflow,url:""})}/>:
      <FormBuilder tools={tools} root={root} bind={generate} busy={busy} draft={draft}/>}
      {textMode?<details><summary>{tr("绑定已有文本计划")}</summary>{existing}</details>:existing}
      {error&&<p role="alert">{error}</p>}
      <details><summary>{tr("如何获取计划引用")}</summary>
        <p>{tr("准备受管 SQLite 副本与可信的本地适配器，在工程目录预览计划。复制返回的 workflow 字段。")}</p>
        <code>testos form-check sequence.json --adapter harness.py --fixture &lt;ID&gt; --workflow</code>
        <p>{tr("文本计划需先在本机核对表单，再从桌面端生成或使用以下命令。")}</p>
        <code>testos browser-plan --help</code>
      </details>
    </>}
  </section>;
}

function TextPlanner({root,sources,request,bind,busy,lock}:{
  root:string;sources:NonNullable<LocalTools["textSources"]>;request:NonNullable<LocalTools["textPropose"]>;
  bind:(workflow:string)=>void;busy:boolean;lock:(v:boolean)=>void;
}){
  const [items,list]=useState<TextSurvey[]>([]);
  const [source,select]=useState("");
  const [goal,edit]=useState("");
  const [result,show]=useState<TextProposal>();
  const [error,warn]=useState("");
  const [refresh,reload]=useState(0);
  const [loading,load]=useState(true);
  const alive=useRef(false);
  useEffect(()=>{
    let current=true;
    alive.current=true;
    load(true);show(undefined);warn("");select("");list([]);
    sources(root).then(({items,invalid})=>{
      if(!current)return;
      list(items);
      if(items.length===1)select(items[0].ref);
      if(invalid)warn(tr("部分来源已变化，请重新检查表单。"));
    }).catch(()=>{if(current)warn(tr("无法读取本机表单来源。"))})
      .finally(()=>{if(current)load(false)});
    return ()=>{current=false;alive.current=false};
  },[root,sources,refresh]);
  async function next(){
    if(!source||!goal.trim()||busy)return;
    lock(true);warn("");
    try{
      const approval=result?.status==="PREVIEW"?result.approve:undefined;
      const reply=await request(root,source,goal.trim(),approval);
      if(reply.execution!=="NOT_RUN"||(!approval&&reply.status!=="PREVIEW")||
        (reply.status==="DRAFT"&&!/^text:[a-f0-9]{64}$/.test(reply.workflow)))throw Error();
      if(alive.current)show(reply);
    }catch{if(alive.current){show(undefined);warn(tr("请检查默认模型与本机表单来源，再重新预览。"))}}
    finally{if(alive.current)lock(false)}
  }
  return <div className="wf-form-source">
    <label>{tr("已核对的表单来源")}
      <select value={source} disabled={busy||loading||!items.length}
        onChange={e=>{select(e.target.value);show(undefined);warn("")}}>
        <option value="">{tr("选择表单来源")}</option>
        {items.map(s=><option key={s.ref} value={s.ref}>{new Date(s.time).toLocaleString()} · {s.ref.slice(0,8)}</option>)}
      </select>
    </label>
    <button className={secondary} type="button" disabled={busy||loading} onClick={()=>reload(n=>n+1)}>{tr(loading?"正在处理…":"刷新来源")}</button>
    {!loading&&!items.length&&<><p>{tr("请先用 testos browser-survey 核对本机表单、角色与字段映射。")}</p>
      <p>{tr("检查时请使用当前桌面版附带的 Chromium。")}</p>
      <code>testos browser-survey --help</code></>}
    {error&&<small role="alert">{error}</small>}
    {source&&<>
      <p>{tr("只填写可发送给模型的虚构目标。请勿包含账号、网址或真实数据。")}</p>
      <label>{tr("测试目标")}<input value={goal} disabled={busy} maxLength={500} placeholder={tr("例如，新增一条虚构记录，再修改并检查保存结果")}
        onChange={e=>{edit(e.target.value);show(undefined);warn("")}}/></label>
      {result?.status==="PREVIEW"&&<>
        <p>{result.model} · {result.destination} · {tr("调用一次生成草案，不提交表单。")}</p>
        <code>{JSON.stringify(result.send)}</code>
      </>}
      {result?.status==="STOPPED"&&<small role="alert">{tr("未生成可用计划，请补充目标或核对字段。")} · {result.category}</small>}
      {result?.status==="DRAFT"?<>
        {result.draft.actions.map(a=><div key={a.operation}><strong>{tr(a.operation==="create"?"新增":"修改")}</strong>
          <code>{JSON.stringify(a.values)}</code></div>)}
        <small>{tr("执行前需另行授权。")} · {tr("模型调用上限")} {result.limit}</small>
        <button type="button" className={primary} disabled={busy} onClick={()=>bind(result.workflow)}>{tr("核对并绑定计划")}</button>
      </>:<button type="button" className={primary} disabled={busy||!goal.trim()} onClick={next}>
        {tr(busy?"正在处理…":result?.status==="PREVIEW"?"确认发送":"预览请求")}</button>}
    </>}
  </div>;
}

function FormAdvicePanel({request,profile,accept}:{request:NonNullable<LocalTools["suggest"]>;
    profile?:FormProfile;accept?:(actions:FormMove[])=>void}){
  const field=profile?.bounds.create;
  const limits=field?.samples;
  const [goal,write]=useState("");
  const [min,lower]=useState(limits?String(limits[0]):"");
  const [max,upper]=useState(limits?String(limits[limits.length-1]):"");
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
  const steps:FormMove[]=p?.actions??(p?.initial!=null?
    [{operation:"create",slot:1,value:p.initial},...(p.edited!=null?[{operation:"update" as const,slot:1,value:p.edited}]:[])]:[]);
  const matches=profile&&p?.expectation===(profile.metric==="total"?"sum":"count")&&steps.length>0&&
    steps.every(a=>a.operation!=="delete"&&profile.operations.includes(a.operation)&&
      a.value!=null&&!!profile.bounds[a.operation]&&legal(a.value,profile.bounds[a.operation]));
  return <details><summary>{tr("用 AI 建议数值样本")}</summary>
    <p>{tr("仅填写公开需求和允许发送的整数范围。建议需要人工核对，删除操作只能手动添加。")}</p>
    <fieldset disabled={busy} onChange={()=>{show(undefined);warn("")}}>
      <label>{tr("公开需求")}<textarea rows={3} maxLength={500} value={goal} onChange={e=>write(e.target.value)}/></label>
      <div className="wf-bounds">
        <label>{tr("最小整数")}<input inputMode="numeric" value={min} onChange={e=>lower(e.target.value)}/></label>
        <label>{tr("最大整数")}<input inputMode="numeric" value={max} onChange={e=>upper(e.target.value)}/></label>
      </div>
    </fieldset>
    {valid&&<small>{tr("本机边界样本")} · {[...new Set([Number(min),Math.floor((Number(min)+Number(max))/2),Number(max)])].join(" / ")}</small>}
    {advice?.digest&&<p>{advice.model} · {advice.destination}<br/>{tr("发送上述需求、数值范围与匿名控件类型，调用一次。")}</p>}
    {advice?.status==="INVALID"&&<p role="alert">{tr("建议不可用，可修改需求或手动添加操作。")} · {advice.category}</p>}
    {!p&&<button className={secondary} type="button" disabled={!valid||busy} onClick={ask}>
      {tr(busy?"正在处理…":advice?.digest?"确认发送":"预览请求")}</button>}
    {p&&<div role="status">
      <strong>{tr(advice?.status==="CLARIFY"?"需要补充需求":"建议草稿")}</strong>
      {steps.map((m,i)=><p key={i}>{opName(m.operation)} #{m.slot} · {m.value}</p>)}
      <p>{tr("预期指标")} · {tr(p.expectation==="sum"?"合计":p.expectation==="count"?"记录数":"未确定")}</p>
      {p.question&&<p>{p.question} {tr("请补充上方需求，再次预览。")}</p>}
      {profile&&advice?.status==="DRAFT"&&(matches?
        <button className={secondary} type="button" disabled={!accept} onClick={()=>accept?.(steps)}>
          {tr(accept?"采用建议步骤":"已有步骤，请先撤回")}</button>:
        <p>{tr("建议与已核对的指标、操作或数值约束不符。")}</p>)}
    </div>}
    {error&&<p role="alert">{error}</p>}
  </details>;
}

type Operation=FormMove["operation"];
type Sample=FormProfile["bounds"]["create"];
const opName=(op:Operation)=>tr(op==="create"?"新增":op==="update"?"修改":"删除");
const metricName=(metric:FormProfile["metric"])=>tr(metric==="total"?"合计":"记录数");
function legal(n:number,field?:Sample) {
  if(!Number.isInteger(n)||Math.abs(n)>1e9)return false;
  if(!field)return true;
  if(field.kind==="select")return field.options.includes(n);
  return n>=field.low!&&n<=field.high!&&(n-field.low!)%field.step===0;
}

type DraftPlan=(profile:string,params:FormGeneration)=>Promise<FormMove[]|undefined>;

function FormBuilder({tools,root,bind,busy,draft}:{tools?:LocalTools;root?:string;draft:DraftPlan;
    bind:(profile:string,moves:FormMove[])=>void;busy:boolean}){
  const [profiles,list]=useState<FormProfile[]>([]);
  const [selected,choose]=useState("");
  const [error,warn]=useState("");
  const [refresh,reload]=useState(0);
  const [loading,load]=useState(false);
  useEffect(()=>{
    if(!root||!tools?.sources)return;
    let live=true;
    load(true);warn("");
    tools.sources(root).then(({profiles,stale})=>{
      if(!live)return;
      list(profiles);
      choose(prev=>profiles.some(p=>p.profile===prev)?prev:profiles.length===1?profiles[0].profile:"");
      if(stale)warn(tr("部分来源已变化，请重新检查表单。"));
    }).catch(()=>{if(live){list([]);choose("");warn(tr("无法读取本机表单来源。"))}})
      .finally(()=>{if(live)load(false)});
    return ()=>{live=false};
  },[root,refresh,tools?.sources]);
  const profile=profiles.find(p=>p.profile===selected);
  return <>
    {tools&&<div className="wf-form-source">
      <label>{tr("已核对的表单来源")}
        <select disabled={loading||busy||!profiles.length} value={selected} onChange={e=>choose(e.target.value)}>
          <option value="">{tr("选择表单来源")}</option>
          {profiles.map(p=><option key={p.profile} value={p.profile}>
            {p.source} · {p.role} · {metricName(p.metric)} · {p.profile.slice(0,8)}
          </option>)}
        </select>
      </label>
      {!root?<small>{tr("请先选择工程目录")}</small>:<>
        <button className={secondary} type="button" disabled={loading||busy} onClick={()=>reload(r=>r+1)}>
          {tr(loading?"正在处理…":"刷新来源")}</button>
        {!profiles.length&&!loading&&<p>{tr("请先在工程目录用 testos form-discover 核对受管副本、角色与字段。")}</p>}
      </>}
      {error&&<small role="alert">{error}</small>}
    </div>}
    {(!tools||!!(profile&&tools.generate))&&<GuidedPlan key={selected+":"+refresh} {...{profile,draft,busy}}/>}
    {profile||!tools?<StepEditor key={selected} {...{tools,profile,bind,busy}}/>:
      tools.suggest&&<FormAdvicePanel request={tools.suggest}/>}
  </>;
}

function GuidedPlan({profile,draft,busy}:{profile?:FormProfile;draft:DraftPlan;busy:boolean}){
  const [end,setEnd]=useState<Operation>("create");
  const [records,setRecords]=useState(1);
  const [rounds,setRounds]=useState(1);
  const [moves,setMoves]=useState<FormMove[]>([]);
  const [expected,setExpected]=useState("");
  const [page,setPage]=useState("");
  const [api,setApi]=useState("");
  const [rev,setRev]=useState("1");
  const [error,warn]=useState("");
  const limit=Math.min(4,Math.floor(6/records)-(end==="delete"?2:1));
  const updates=end==="create"?1:Math.min(rounds,limit);
  const stepCount=records*(1+(end==="create"?0:updates)+(end==="delete"?1:0));
  const complete=!!(expected.trim()&&page.trim()&&api.trim()&&/^[1-9]\d{0,8}$/.test(rev));
  function reset(){
    setMoves([]);setExpected("");warn("");
  }
  async function submit(){
    if(!profile||busy)return;
    warn("");
    try{
      const actions=await draft(profile.profile,{generate:end,records,updates,...(moves.length?{
        expected:expected.trim(),page_rows:page.trim(),api_rows:api.trim(),rule_revision:Number(rev)
      }:{})});
      if(actions)setMoves(actions);
    }catch{warn(tr("无法生成计划，请核对字段约束、预期和明细位置。"))}
  }
  const options:Operation[]=["create","update","delete"];
  return <details className="wf-guided">
    <summary>{tr("按字段约束生成步骤")}</summary>
    <fieldset disabled={busy} className="wf-form-next">
      <label>{tr("操作范围")}<select value={end} onChange={e=>{reset();setEnd(e.target.value as Operation);setRounds(1)}}>
        {options.map((op,i)=><option key={op} value={op}
          disabled={!!profile&&options.slice(0,i+1).some(o=>!profile.operations.includes(o))}>
          {options.slice(0,i+1).map(opName).join(" → ")}
        </option>)}
      </select></label>
      <div className="wf-bounds">
        <label>{tr("新记录数")}<select value={records} onChange={e=>{reset();setRecords(Number(e.target.value));setRounds(1)}}>
          <option>1</option><option>2</option>
        </select></label>
        {end!=="create"&&<label>{tr("每条修改次数")}<select value={updates} onChange={e=>{reset();setRounds(Number(e.target.value))}}>
          {Array.from({length:limit},(_,i)=><option key={i}>{i+1}</option>)}
        </select></label>}
      </div>
      <small>{stepCount}/6 · {tr("仅操作本计划新增的记录。生成草稿不会提交表单。")}</small>
      {!profile?<><small>{tr("将参数带到原电脑并填写表单来源指纹。此处不执行测试。")}</small>
        <code>testos form-plan --profile PROFILE_SHA --generate {end} --records {records} --updates {updates}</code>
        <small>{tr("根据草稿补充保存预期、页面明细和接口明细，生成计划引用。")}</small></>:
        moves.length===0?<button type="button" className={secondary} onClick={submit}>{tr("预览建议步骤")}</button>:
        <><ol className="wf-form-trail">{moves.map((m,i)=><li key={i}>
          {opName(m.operation)} #{m.slot}{m.value!=null&&<strong>{m.value}</strong>}</li>)}</ol>
          <small>{tr("请按业务规则独立填写预期。原样保存填 same，否则按新增和修改的顺序填写整数，用逗号分隔。")}</small>
          <label>{tr("预期保存值")}<input autoComplete="off" value={expected} maxLength={90} onChange={e=>setExpected(e.target.value)}/></label>
          <label>{tr("页面明细表 ID、键列、值列（从 0 起）")}<input autoComplete="off" placeholder="tableId:0:1" maxLength={150} value={page} onChange={e=>setPage(e.target.value)}/></label>
          <label>{tr("接口明细路径、键字段、值字段")}<input autoComplete="off" placeholder="list:id:value" maxLength={512} value={api} onChange={e=>setApi(e.target.value)}/></label>
          <label>{tr("判据版本")}<input inputMode="numeric" maxLength={9} value={rev} onChange={e=>setRev(e.target.value)}/></label>
          <button type="button" className={primary} disabled={!complete} onClick={submit}>{tr("核对并绑定明细计划")}</button></>}
      {error&&<small role="alert">{error}</small>}
    </fieldset>
  </details>;
}

function StepEditor({tools,profile,bind,busy}:{tools?:LocalTools;profile?:FormProfile;
    bind:(profile:string,moves:FormMove[])=>void;busy:boolean}){
  const [moves,update]=useState<FormMove[]>([]);
  const [op,operation]=useState<Operation>("create");
  const [target,choose]=useState(1);
  const [value,write]=useState("");
  const states=new Map<number,FormMove>();
  moves.forEach(m=>states.set(m.slot,m));
  const created=states.size+1;
  const available=(kind:Operation)=>[...states.values()].filter(m=>m.operation!=="delete"&&
    (kind!=="delete"||m.operation==="update")).map(m=>m.slot);
  const slots=op==="create"?[created]:available(op);
  const slot=slots.includes(target)?target:slots[0];
  const sample=op==="delete"?undefined:profile?.bounds[op];
  const valid=!!slot&&(op==="delete"||(/^-?\d+$/.test(value)&&legal(Number(value),sample)&&
    (op==="create"||states.get(slot)?.value!==Number(value))));
  const options:Operation[]=profile?.operations??["create","update","delete"];
  function reset(next:FormMove[]){
    update(next);operation("create");write("");choose(1);
  }
  const controls=<>
    <small>{tr("编号只对应本计划新建的记录。只能删除已在本计划中修改过的记录。")}</small>
    {profile&&tools?.suggest&&<FormAdvicePanel request={tools.suggest} profile={profile}
      accept={moves.length||busy?undefined:reset}/>}
    {moves.length>0&&<ol className="wf-form-trail">{moves.map((m,i)=><li key={i}>
      {opName(m.operation)} #{m.slot}{m.value!=null&&<strong>{m.value}</strong>}</li>)}</ol>}
    {moves.length<6&&<fieldset disabled={busy} className="wf-form-next">
      <div className="wf-bounds">
        <label>{tr("操作类型")}<select value={op} onChange={e=>{operation(e.target.value as Operation);write("")}}>
          {options.map(o=><option value={o} key={o} disabled={o!=="create"&&!available(o).length}>{opName(o)}</option>)}
        </select></label>
        <label>{tr("记录编号")}<select value={slot} disabled={slots.length<2} onChange={e=>choose(Number(e.target.value))}>
          {slots.map(k=><option value={k} key={k}>#{k}</option>)}
        </select></label>
      </div>
      {op!=="delete"&&<>
        <label>{tr("样本数值")}{sample?.kind==="select"?
          <select value={value} onChange={e=>write(e.target.value)}>
            <option value="">{tr("请选择")}</option>
            {sample.options.map(n=><option key={n} value={n}>{n}</option>)}
          </select>:<input inputMode="numeric" autoComplete="off" maxLength={12} value={value} onChange={e=>write(e.target.value)}/>}
        </label>
        {sample?.kind==="number"&&<><small>{sample.low} … {sample.high} · {tr("步长")} {sample.step}</small>
          <div className="wf-form-samples">{sample.samples.map(n=>
            <button className={secondary} type="button" key={n} onClick={()=>write(String(n))}>{n}</button>)}</div></>}
        {value&&!valid&&<small role="alert">{tr("请选择符合约束且与原值不同的整数。")}</small>}
      </>}
      <button className={secondary} type="button" disabled={!valid}
        onClick={()=>reset([...moves,op==="delete"?{operation:op,slot}:{operation:op,slot,value:Number(value)}])}>
        {tr("添加操作")} · {moves.length}/6</button>
    </fieldset>}
    {!!moves.length&&<>
      <button className={secondary} type="button" disabled={busy} onClick={()=>reset(moves.slice(0,-1))}>
        {tr("撤回最后一步")}</button>
      {profile?<button className={primary} type="button" disabled={busy||!tools?.compile}
        onClick={()=>bind(profile.profile,moves)}>{tr("生成并绑定计划")}</button>:
        <><small>{tr("将参数带到原电脑并填写表单来源指纹。此处不执行测试。")}</small>
          <code>testos form-plan --profile PROFILE_SHA {moves.map(m=>"--step "+[m.operation,m.slot,m.value].filter(v=>v!=null).join(":")).join(" ")}</code></>}
    </>}
  </>;
  return profile?<div className="wf-form-editor">{controls}</div>:
   <details><summary>{tr("编排操作并生成命令")}</summary><div className="wf-form-editor">{controls}</div></details>;
}
