"use client";
import {useContext,useState,useRef} from "react";
import {PlanContext,ModelPicker,modelMissing} from "./workspace-agent";
import {localURL} from "@testos/platform/projects";
import {
  FolderOpen, Globe, Paperclip, Layers, Workflow, ArrowUp,
  Activity,
  FileCheck2,
  FileText,
  Image,
  ArrowRight,
  type LucideIcon,
} from "lucide-react";
import { translate as tr, useLocale } from "@testos/i18n";

export function IntentComposer({
  goal,
  change,
  start,
  limit,
  hint,
}: {
  goal: string;
  change: (goal: string) => void;
  start: () => void;
  limit: number;
  hint: string;
}) {
  useLocale();
  const ctx=useContext(PlanContext);
  const [folder,attach]=useState("");
  const [url,setUrl]=useState("");
  const [website,toggle]=useState(false);
  const [file,setFile]=useState<{name:string;text:string}>();
  const [error,warn]=useState("");
  const [profile,choose]=useState("");
  const [manual,edit]=useState(false);
  const [reading,wait]=useState(false);
  const input=useRef<HTMLInputElement>(null);
  const needsModel=modelMissing(ctx?.models,profile);
  const planning=!!ctx?.models&&!needsModel&&!manual;
  async function read(f:File){
    warn("");wait(true);
    try{
      if(f.size>65536||!/[.](txt|md|csv|json)$/i.test(f.name))throw Error();
      const text=await f.text();
      if(!text.trim()||text.includes("\0"))throw Error();
      setFile({name:f.name,text});
    }catch{warn(tr("请选择不超过 64 KB 的文本、Markdown、CSV 或 JSON 文件"))}
    finally{wait(false)}
  }
  function send(){
    if(reading)return;
    if(!ctx){start();return}
    if(website&&!localURL(url.trim())){
      warn(tr("本机巡检仅支持 http://127.0.0.1 或 localhost 地址，请检查端口和路径"));return;
    }
    const value=goal.trim();
    if(!value&&!folder&&!url&&!file){start();return}
    ctx.start(value,planning&&value?"model":"draft",{
      folder,url:website?url.trim().replace("://localhost","://127.0.0.1"):"",profile,
      note:file?.text,
    });
  }
  return <>
    <form className="os-intent-composer" onSubmit={e=>{e.preventDefault();send()}}>
      <textarea aria-label={tr("测试目标")} value={goal} rows={2}
        onChange={e=>{change(e.target.value);e.target.style.height="auto";e.target.style.height=Math.min(220,e.target.scrollHeight)+"px"}}
        onKeyDown={e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();send()}}}
        placeholder={tr("例如：检查本次更新是否影响优惠券下单…")} maxLength={Math.min(limit,3000)}/>
      {(folder||file||website)&&<div className="intent-context">
        {folder&&<button type="button" onClick={()=>attach("")} title={folder}>{folder} ×</button>}
        {file&&<button type="button" onClick={()=>setFile(undefined)}>{file.name} ×</button>}
        {website&&<input autoFocus type="url" aria-label={tr("网站地址")} value={url} placeholder="http://127.0.0.1:8080/" onChange={e=>{setUrl(e.target.value);warn("")}}/>}
        <small>{tr("附件仅供本机使用")}</small>
      </div>}
      {error&&<p role="alert">{error}</p>}
      <div className="intent-bar">
        <div className="intent-tools">
          {ctx?.pick&&<button type="button" disabled={reading} onClick={async()=>{
            try{const chosen=await ctx.pick!();if(chosen)attach(chosen)}
            catch{warn(tr("无法选择目录"))}
          }}><FolderOpen size={16}/>{tr("选择目录")}</button>}
          <button type="button" aria-pressed={website} onClick={()=>{toggle(!website);setUrl("");warn("")}}><Globe size={16}/>{tr(website?"移除网址":"添加网址")}</button>
          <input ref={input} hidden type="file" accept=".txt,.md,.json,.csv" onChange={e=>{
            const f=e.target.files?.[0];e.target.value="";if(f)void read(f)
          }}/>
          <button type="button" disabled={reading} title={tr("本地参考资料")} aria-label={tr("本地参考资料")} onClick={()=>input.current?.click()}><Paperclip size={16}/></button>
        </div>
        <div className="intent-tools">
          {ctx?.models?.items.length?<select aria-label={tr("起草方式")} value={manual?"manual":"ai"} onChange={e=>edit(e.target.value==="manual")}>
            <option value="ai">{tr("AI 起草")}</option><option value="manual">{tr("本地编辑")}</option>
          </select>:null}
          {!manual&&<ModelPicker id={profile} onChange={choose}/>}
          <button type="submit" className="button button-primary" disabled={reading}>
            {tr(planning&&goal.trim()?"发送并起草":"开始编辑")}<ArrowUp size={16}/>
          </button>
        </div>
      </div>
      <div className="intent-foot"><span title={hint}>{hint}</span>{needsModel&&!manual&&<small role="status">{tr("当前仅在本机编辑。连接模型后可用 AI 起草。")}</small>}{planning&&<small>{tr("仅发送需求文字和能力摘要")}</small>}</div>
    </form>
    {ctx&&<div className="intent-links">
      <button onClick={()=>ctx.start("","draft",{entry:"templates"})}><Layers size={15}/>{tr("从模板开始")}</button>
      <button onClick={()=>ctx.start("","draft",{entry:"workflows"})}><FolderOpen size={15}/>{tr("打开工作流")}</button>
      <button onClick={()=>ctx.start("","draft",{entry:"blank"})}><Workflow size={15}/>{tr("空白画布")}</button>
    </div>}
  </>;
}

export function AppTile({
  Icon,
  title,
  description,
}: {
  Icon: LucideIcon;
  title: string;
  description: string;
}) {
  return (
    <>
      <div className="os-app-icon">
        <Icon size={24} />
      </div>
      <div>
        <strong>{title}</strong>
        <p>{description}</p>
      </div>
    </>
  );
}

const tabs = [
  ["plan", "测试计划", FileText],
  ["evidence", "检查与证据", Image],
  ["report", "运行报告", Activity],
] as const;
export function EvidenceTabs({
  value,
  onChange,
  children,
}: {
  value: string;
  onChange: (id: string) => void;
  children: React.ReactNode;
}) {
  useLocale();
  return (
    <div className="ws-tabs" role="tablist" aria-label={tr("工作区内容")}>
      {tabs.map(([id, label, Icon]) => (
        <button
          type="button"
          role="tab"
          aria-selected={value === id}
          key={id}
          onClick={() => onChange(id)}
        >
          <Icon size={15} />
          {tr(label)}
        </button>
      ))}
      {children}
    </div>
  );
}
