"use client";
import {ExtensionMenu,useExtensions,recipeTitle,routeOf} from "./extensions";
import {
  useState,
  useEffect,
  useRef,
  useLayoutEffect,
  type ReactNode,
  type CSSProperties,
} from "react";
import {
  Plus, FolderOpen, Database, Target, FileText, ShieldCheck, ListChecks,
  Maximize,
  ZoomIn,
  ZoomOut,
  Workflow,
  PanelRight,
  ListOrdered,
  LayoutGrid,
  Sparkles,
  Terminal,
  X,
  Search,
  Network, Settings2, ChevronRight, LockKeyhole,
} from "lucide-react";
import { translate as tr } from "@testos/i18n";
import {
  capabilities as catalog, nodeGroups,
  order,
  positionLimit,
  type Kind,
  type Step,
  type Proof,
  type Version,
} from "@testos/platform/workflow";


import { ReactFlow, Handle, Position, Background, MiniMap, useUpdateNodeInternals, SelectionMode,
 type Node, type NodeProps, type Edge, type Connection, type ReactFlowInstance } from "@xyflow/react";
import type {Pin,Positions} from "./graph-inputs";
import {draftSource,type LooseInput} from "./loose-input";
import {readSamples} from "@testos/platform/sample-data";
import {accepts,sources,valueOfInput,inputLabels,inputKindsFor as ports,type InputKind} from "@testos/platform/inputs";
const inputIcons={project:FolderOpen,samples:Database,target:Target,requirement:FileText,criterion:ShieldCheck,dataset:ListChecks};

function sampleSummary(value:string){
  if(!value)return "CSV / TSV / JSON / XLSX";
  try{
    const rows=readSamples(value);
    return tr("边界样本")+" · "+rows.length+"\n"+rows[0].input+" → "+String(rows[0].expected)+(rows.length>1?"  …":"");
  }catch{return tr("测试数据无效")}
}

type Point={x:number;y:number};
const W=214,H=196;
const tint:Record<InputKind,string>={project:"var(--primary)",requirement:"var(--info)",samples:"var(--success)",dataset:"var(--success)",criterion:"var(--warning)",target:"var(--info)"};
const title=(n:Step)=>tr(catalog[n.kind].title);
const btn="button button-secondary";
const clamp=(n:number,min:number,max:number)=>Math.min(max,Math.max(min,n));
type GraphNode=Node<{content:ReactNode; ports:string; focus:()=>void; active:boolean; state:string; kind:string; group?:string; loose?:boolean},"card">;
type GraphEdge=Edge<{pin:Pin}>;
function Card({id,data,selected}:NodeProps<GraphNode>){
 const refresh=useUpdateNodeInternals();
 useLayoutEffect(()=>{refresh(id)},[data.ports,refresh,id]);
 const input=data.loose!==undefined;
 return <div className={"wf-node"+(input?" in-source":"")} data-active={selected||data.active} data-id={id}
    data-state={data.state} data-kind={input?undefined:data.kind} data-type={input?data.kind:undefined}
    data-group={data.group} data-loose={data.loose} onClick={e=>{if(!(e.target as Element).closest(".react-flow__handle"))data.focus()}}>
    {data.content}
 </div>
}
const nodeTypes={card:Card};
function face(icon:ReactNode,label:string,ordinal:string,summary:string,driver:string,state:string,focus:()=>void,help?:string){
 return <>
 <button type="button" className="wf-head" onClick={e=>{e.stopPropagation();focus()}}>{icon}<span title={label}>{label}</span><small>{ordinal}</small></button>
 <button type="button" className="wf-body" title={help||summary} onClick={e=>{e.stopPropagation();focus()}}><span>{summary}</span><small><b>{driver}</b><em>{state}</em></small></button>
 </>
}
// Derive columns from dependencies without changing execution order or node IDs.
export function arrange(nodes: Step[]) {
  const levels = new Map<string, number>(),
    rows = new Map<number, number>();
  const positions = new Map<string, Point>();
  for (const n of order(nodes)) {
    const depth = Math.max(0, ...n.after.map((id) => levels.get(id)! + 1));
    const row = rows.get(depth) ?? 0;
    levels.set(n.id, depth);
    rows.set(depth, row + 1);
    positions.set(n.id, { x: 48 + depth * 302, y: 64 + row * 236 });
  }
  const max = Math.max(...rows.values());
  return nodes.map((n) => {
    const { x, y } = positions.get(n.id)!;
    return { ...n, x, y: y + (max - rows.get(levels.get(n.id)!)!) * 118 };
  });
}
type Props = {
  loose:LooseInput[];
  sourceId:string;projectName?:string;projectHash?:string;
  compose:(k:InputKind,id?:string,at?:Point)=>void;
  attachInput:(from:string,to:string,old?:Pin)=>void;
  cut:(pin:Pin)=>void;
  positions:Positions;
  moveNodes:(nodes:Step[],positions:Positions)=>void;
  removeNode:(id:string)=>void;
  duplicate:(id:string)=>void;
  measure:boolean;
  openInput:(id:string,k:InputKind)=>void;
  nodes: Step[];
  active?: Step;
  recent: Kind[];
  problem: (n: Step) => string;
  nodeStatus:(n:Step)=>string;
  nodeHint:(n:Step)=>string|undefined;
  wire: string;
  working: boolean;
  select: (id: string) => void;
  link: (id: string) => void;
  connect: (id: string, source?: string,old?:Pin) => void;
  add: (k: Kind, point?: Point,source?:string,inputId?:string) => void;
  edit: (next: Step[]) => void;
  icon: (k: Kind) => ReactNode;
  settings: (n: Step) => string | undefined;
  signal?: {panel:"ai"|"node"|"log"};
  total: number;
  states?: Record<string, Proof>;
  status: (p: Proof) => string;
  ai: ReactNode;
  results: ReactNode;
  inspector: (onClose: () => void, onLog: () => void) => ReactNode;
  versions: Version[];
  insert: (v: Version) => void;
  error: (s: string) => void;
};
export function WorkflowCanvas({
  openInput,loose,cut,positions,moveNodes,removeNode,duplicate,measure,compose,attachInput, sourceId,projectName,projectHash,
  nodes,
  active,
  recent,
  problem,
  nodeStatus,
  nodeHint,
  wire,
  working,
  select,
  link,
  connect,
  add,
  edit,
  icon,
  settings,
  states,
  total,
  signal,
  status,
  ai,
  results,
  inspector,
  versions,
  insert,
  error,
}: Props) {
  const extensions=useExtensions();
  const surface = useRef<HTMLDivElement>(null);
  const [side, setSide] = useState(360),
    [visible, toggle] = useState(true);
  const [drawer, show] = useState<"library" | "ai" | "log" | "">("");
  const [query, search] = useState(""),
    [where, place] = useState<Point>();
  const [folded, fold] = useState<string[]>([]);
  const [list, steps] = useState(false);
  const [flow,setFlow]=useState<ReactFlowInstance<GraphNode,GraphEdge>>();
  const [zoomLevel,setZoom]=useState(1);
  const [dragged,drag]=useState<Positions>({});
  const [group,mark]=useState<string[]>([]);
  const [selectedEdge,selectEdge]=useState("");
  const [menu,popup]=useState<{x:number;y:number;pin?:Pin;id?:string}>();
  const [pulling,pull]=useState<string>();
  const [fromInput,from]=useState("");
  const cancelled=useRef(false);
  const [width,resize]=useState(800);
  const fitNext=useRef(true);
  const valid=useRef(false);
  const clickSource=useRef("");
  const [epoch,restart]=useState(0);
  const left=Math.min(...nodes.map(n=>n.x))-302;
  const all=[...sources(nodes),...loose.map(d=>({...draftSource(d),uses:nodes.filter(n=>d.targets?.includes(n.id))}))];
  const middle=(Math.min(...nodes.map(n=>n.y))+Math.max(...nodes.map(n=>n.y)))/2;
  const taken=all.flatMap(s=>positions[s.ref.id]?[positions[s.ref.id]]:[]);
  const cards=all.map((s,i)=>{
    if(positions[s.ref.id])return {...s,point:positions[s.ref.id]};
    const point={x:Math.max(-positionLimit,left),y:middle+(i-(all.length-1)/2)*232};
    while(taken.some(p=>Math.abs(p.x-point.x)<W+8&&Math.abs(p.y-point.y)<H+8))point.y+=232;
    taken.push(point);
    return {...s,point}
  });
  const coords:Positions=Object.fromEntries(cards.map(c=>[c.ref.id,c.point]));
  const pending=cards.find(c=>c.ref.id===fromInput);
  const edges:GraphEdge[]=[];
  function edge(pin:Pin,draft=false){
    const {source,target,kind}=pin;
    const id=source+":"+target+":"+(kind||"step");
    const evidence=!kind&&nodes.some(n=>n.id===target&&(n.kind==="assertion"||n.kind==="metric"));
    edges.push({id,source,target,sourceHandle:"out",targetHandle:kind||"in",data:{pin},
      selected:id===selectedEdge,zIndex:id===selectedEdge?1200:0,interactionWidth:22,reconnectable:"target",
      className:evidence?"evidence-edge":kind?"input-edge":"order-edge",
      animated: !draft && working && states?.[target]?.state==="running",
      ariaLabel:kind?tr(inputLabels[kind]):tr("上游依赖"),
      style:{stroke:id===selectedEdge?"var(--warning)":kind?tint[kind]:"var(--primary)",strokeWidth:id===selectedEdge?3:2,strokeDasharray:draft?"4 5":undefined}});
  }
  for(const n of nodes)for(const source of n.after)edge({source,target:n.id});
  for(const c of cards)for(const n of c.uses)edge({source:c.ref.id,target:n.id,kind:c.ref.kind},loose.some(d=>d.id===c.ref.id));
  function clear(){mark([]);popup(undefined);selectEdge("");link("");pull(undefined);from("")}
  function focus(id:string){clear();select(id);toggle(true);show("")}
  function autoFit(){
    fitNext.current=true;
    if(!flow||!surface.current?.clientWidth)return;
    const w=surface.current.clientWidth,h=surface.current.clientHeight;
    const pts=[...nodes,...cards.map(c=>c.point)];
    const lowX=Math.min(...pts.map(p=>p.x)),lowY=Math.min(...pts.map(p=>p.y));
    const dx=Math.max(...pts.map(p=>p.x))+W-lowX,dy=Math.max(...pts.map(p=>p.y))+H-lowY;
    const zoom=clamp(Math.min((w-62)/dx,(h-136)/dy),0.035,1);
    void flow.setViewport({zoom,x:(w-dx*zoom)/2-lowX*zoom,y:(h-dy*zoom)/2-lowY*zoom});
  }
  const fitting=useRef(autoFit);
  fitting.current=autoFit;
  const identity=[...nodes.map(n=>n.id),...cards.map(s=>s.ref.id)].sort().join("/");
  useLayoutEffect(()=>{
    if(!flow||!surface.current||list)return;
    const observer=new ResizeObserver(()=>{if(surface.current)resize(surface.current.clientWidth);if(fitNext.current)fitting.current()});
    observer.observe(surface.current);fitting.current();
    return ()=>observer.disconnect()
  },[flow,list,identity]);
  useLayoutEffect(()=>{show(states?"log":"")},[!!states]);
  useLayoutEffect(()=>{
    if(!signal)return;
    show(signal.panel==="node"?"":signal.panel);
    if(signal.panel==="node"){
      toggle(true);surface.current?.closest(".flow-space")?.querySelector(".flow-inspector .node-scroll")?.scrollTo(0,0)
    }
  },[signal]);
  function library(p?:Point,src="",kind?:string){
    clear();place(p);search("");show("library");
    if(kind)from(src);else link(src)
  }
  function resetDrag(){drag({});}
  function finish(rows:GraphNode[]){
    resetDrag();
    if(cancelled.current||working||rows.every(r=>{const p=nodes.find(n=>n.id===r.id)??coords[r.id];return p&&p.x===r.position.x&&p.y===r.position.y}))return;
    const points:Positions={...coords};
    const updated=nodes.map(n=>{
      const row=rows.find(r=>r.id===n.id);
      return row?{...n,...row.position}:n;
    });
    for(const n of rows)if(n.id in coords)points[n.id]=n.position;
    moveNodes(updated,points);
  }
  function connected(c:Connection,old?:Pin){
    valid.current=true;
    if(working||cancelled.current)return;
    clear();show("");
    if(old&&old.target===c.target&&old.source===c.source)return;
    if(c.targetHandle==="in")connect(c.target,c.source,old);
    else attachInput(c.source,c.target,old);
  }
  function canConnect(c:Connection|Edge){
    if(working||c.target===c.source)return false;
    const node=nodes.find(n=>n.id===c.target);
    const source=cards.find(s=>s.ref.id===c.source);
    if(!node)return false;
    if(source)return source.ref.kind===c.targetHandle&&accepts(node,source.ref.kind)&&
      !edges.some(e=>e.target===node.id&&e.targetHandle===c.targetHandle);
    return c.targetHandle==="in"&&((node.kind!=="assertion"&&node.kind!=="metric")||nodes.some(n=>n.id===c.source&&n.kind==="ui"));
  }
  function editSource(id:string){
    const c=cards.find(s=>s.ref.id===id);
    if(!c)return;
    clear();toggle(true);show("");
    if(loose.some(d=>d.id===id))compose(c.ref.kind,id);
    else openInput(c.node.id,c.ref.kind)
  }
  function pin(type:"target"|"source",top:number,label:string,handle:string,k?:InputKind,attached=false,aria?:string,open?:()=>void){
    const right=type==="source";
    const color=k?tint[k]:"var(--primary)";
    const ready=!right&&pulling===handle&&(!k||!attached);
    return <span key={handle} className={"rf-socket "+(right?"rf-out":"rf-in")} style={{top,"--port":color} as CSSProperties}
      data-lit={ready} data-bound={attached||right}>
      <Handle id={handle} position={right?Position.Right:Position.Left} type={type} aria-label={aria||label}
        className={(right?"out ":"")+(k?"type-pin":"order-pin")} data-socket={!right&&k?k:undefined}
        title={label} isConnectableStart={right} isConnectableEnd={!right} style={{pointerEvents:"all"}}
        onClickCapture={e=>{if(!right&&!pulling&&!wire&&!clickSource.current)open?.()}}/>
      <span>{label}</span>
    </span>
  }
  const graphical:GraphNode[]=nodes.map((n,i)=>{
    const result=states?.[n.id],issue=problem(n);
    const summary=result?((n.kind==="suite"?result.note:result.detail)||result.note||status(result)):settings(n)||issue||tr(catalog[n.kind].output);
    const label=n.alias?.trim()||title(n);
    const inputs=ports(n);
    const need=cards.some(s=>s.uses.includes(n)&&loose.some(d=>d.id===s.ref.id));
    const open=()=>focus(n.id);
    return {id:n.id,position:dragged[n.id]||{x:n.x,y:n.y},type:"card",width:W,height:H,selected:group.includes(n.id),
    data:{kind:n.kind,group:catalog[n.kind].group,state:result?.verdict??result?.state??(issue||need?"missing":"configured"),
      ports:inputs.join(),active:!sourceId&&active?.id===n.id,focus:open,content:<>
      {face(icon(n.kind),label,String(i+1).padStart(2,"0"),summary,catalog[n.kind].driver,result?status(result):need?tr("待配置"):nodeStatus(n),open,[nodeHint(n),summary,issue].filter(Boolean).join("\n"))}
      {pin("target",99,(n.kind==="assertion"||n.kind==="metric")?"UI · ui.v1":tr("上游依赖"),"in",undefined,n.after.length>0,"input "+(i+1))}
      {inputs.map((k,j)=>{
        const ref=cards.find(c=>c.uses.includes(n)&&c.ref.kind===k);
        return pin("target",119+j*20,tr(inputLabels[k]),k,k,!!ref,undefined,()=>{if(ref)editSource(ref.ref.id);else{focus(n.id);openInput(n.id,k)}})
      })}
      {n.kind!=="report"&&pin("source",99,n.kind==="ui"?"UI · ui.v1":n.kind==="metric"?"metric.v1":tr("执行顺序"),"out",undefined,false,"output "+(i+1))}
      </>}}
  });
  for(const c of cards){
    const {ref:{id,kind:k,version},node,ref}=c;
    const draft=loose.find(d=>d.id===id);
    const Icon=inputIcons[k];
    const raw=valueOfInput(node,ref)||"";
    const detail=k==="project"?(raw&&projectHash===raw?projectName+"\n"+raw.slice(0,12):tr("请选择工程目录")):
      k==="samples"?sampleSummary(raw):k==="requirement"?(ref.description||tr("请填写需求简述")):raw;
    const open=()=>editSource(id);
    graphical.push({id,type:"card",width:W,height:H,position:dragged[id]||c.point,selected:group.includes(id),
      data:{kind:k,state:draft?"missing":"configured",ports:k,focus:open,active:sourceId===id,loose:!!draft,
        content:<>
        {face(<Icon size={16}/>,tr(inputLabels[k]),"v"+version,detail||tr("待配置"),tr("输入节点"),
          draft?(c.uses.length?tr("待配置"):tr("未连接")):tr("已连接")+" · "+c.uses.length,open)}
        {pin("source",99,tr(inputLabels[k]),"out",k)}
        {k==="samples"&&<small className="rf-format">{tr("整数 → 整数或布尔值")}</small>}
        </>}})
  }

  function context(e:{clientX:number;clientY:number},info:{pin?:Pin;id?:string}){
    const r=surface.current!.getBoundingClientRect();
    popup({...info,x:clamp(e.clientX-r.left,0,r.width-161),y:clamp(e.clientY-r.top,0,r.height-106)})
    surface.current?.focus();
  }
  function protectedId(id:string){return nodes.some(n=>n.id===id&&catalog[n.kind].protected)}
  function zoom(f:number){fitNext.current=false;void flow?.zoomTo(zoomLevel*f)}
  const matchingInputs=(Object.keys(inputLabels) as InputKind[]).filter(k=>!wire&&!pending&&tr(inputLabels[k]).toLowerCase().includes(query.trim().toLowerCase()));
  function chooseInput(k:InputKind){
    show("");steps(false);toggle(true);clear();
    compose(k,undefined,where?{x:where.x-W/2,y:where.y-H/2}:undefined)
  }
  let ordered = nodes;
  if (list) {
    try {
      ordered = order(nodes);
    } catch {
      /* Allow users to reconnect incomplete drafts. */
    }
  }
  const options = (Object.keys(catalog) as Kind[]).filter(
    (k) => (!pending||accepts({kind:k,quick:k==="performance"&&measure?{}:undefined} as Step,pending.ref.kind))&&(!wire||(!catalog[k].protected&&((k!=="assertion"&&k!=="metric")||nodes.some(n=>n.id===wire&&n.kind==="ui"))))&&
      [tr(catalog[k].title), catalog[k].driver, k, tr(catalog[k].detail),tr(nodeGroups[catalog[k].group])]
        .join(" ")
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );
  useEffect(()=>{if(extensions.pending)show("")},[extensions.pending]);
  function pick(k: Kind) {
    if (catalog[k].protected) {
      const report = nodes.find(n=>n.kind===k);
      if (report) {mark([]);focus(report.id);autoFit()}
      link("");
    } else {
      if(nodes.length>=24) return;
      add(k,where,wire,pending?.ref.id);from("");
      toggle(true);
    }
    show("");
  }
  const actions = (
    <div className="wf-tools">
      <button
        className={btn}
        onClick={() => (drawer === "library" ? show("") : library())}
      >
        <Plus size={16} />
        {tr("节点库")}
      </button>
      <button className={btn} onClick={() => steps(!list)}>
        {list ? <LayoutGrid size={16} /> : <ListOrdered size={16} />}
        {tr(list ? "画布" : "步骤")}
      </button>
      {!list && (
        <button
          className={btn}
          title={tr("自动排列")}
          onClick={() => {
            try {
              clear();const data=arrange(nodes);moveNodes(data,{});requestAnimationFrame(()=>fitting.current());
            } catch (e) {
              error(tr((e as Error).message));
            }
          }}
        >
          <Network size={16} />
          {tr("自动排列")}
        </button>
      )}
      <button
        className={btn}
        aria-label={tr("节点属性")}
        title={tr("节点属性")}
        aria-pressed={visible}
        onClick={() => toggle(!visible)}
      >
        <PanelRight size={16} />
      </button>
      <button className={btn} title={tr("工作流属性")} aria-label={tr("工作流属性")}
        aria-pressed={!active && visible} onClick={()=>{show("");mark([]);link("");focus("")}}>
        <Settings2 size={16}/>
      </button>
    </div>
  );
  return (
    <div
      className="wf-layout flow-space"
      onKeyDown={(e) => {
        if(e.target instanceof Element&&e.target.closest("input,textarea,select,[contenteditable]"))return;
        if(e.key==="Delete"||e.key==="Backspace"){
          const pin=edges.find(edge=>edge.id===selectedEdge)?.data?.pin;
          if(pin&&!working){e.preventDefault();cut(pin);clear()}
        }
        if(e.key==="Escape"){
          show("");
          link("");

          cancelled.current=true;clear();resetDrag();
          if(clickSource.current){clickSource.current="";restart(v=>v+1)}
        }
      }}
    >
    <div className="flow-stage" data-narrow={width<=720} data-small={width<=460}>
      {actions}
      {!list ? (
<div className="wf-scroll" data-canvas="" ref={surface} tabIndex={0}
  onDoubleClick={e=>{if((e.target as Element).classList.contains("react-flow__pane"))library(flow?.screenToFlowPosition({x:e.clientX,y:e.clientY}))}}>
  <ReactFlow<GraphNode,GraphEdge> key={epoch} nodes={graphical} edges={edges} nodeTypes={nodeTypes}
    minZoom={0.035} maxZoom={2.5} onInit={setFlow} nodeExtent={[[-positionLimit,-positionLimit],[positionLimit+W,positionLimit+H]]}
    nodeDragThreshold={0} connectionDragThreshold={2} zoomOnDoubleClick={false} selectionMode={SelectionMode.Partial}
    nodesDraggable={!working} nodesConnectable={!working} edgesReconnectable={!working}
    autoPanOnNodeDrag={false} autoPanOnConnect={false} deleteKeyCode={null}
    onMove={(event,v)=>{if(event)fitNext.current=false;setZoom(v.zoom)}}
    onNodesChange={changes=>{
      const edits=changes.filter(c=>c.type==="select");
      if(edits.length)mark(old=>{const ids=new Set(old);for(const c of edits)c.selected?ids.add(c.id):ids.delete(c.id);return [...ids]});
      const moves=changes.filter(c=>c.type==="position");
      if(moves.length&&!cancelled.current)drag(prev=>{const next={...prev};for(const c of moves)if(c.position&&c.dragging)next[c.id]=c.position;return next});
    }}
    onSelectionStart={()=>popup(undefined)}
    onNodeDragStart={()=>{cancelled.current=false;selectEdge("");popup(undefined)}}
    onNodeDragStop={(_,__,rows)=>finish(rows)}
    onSelectionDragStart={()=>{cancelled.current=false;popup(undefined)}}
    onSelectionDragStop={(_,rows)=>finish(rows)}
    onConnectStart={(_,p)=>{valid.current=false;cancelled.current=false;popup(undefined);const c=cards.find(s=>s.ref.id===p.nodeId);pull(c?.ref.kind||"in")}}
    onConnectEnd={(e,state)=>{
      pull(undefined);
      if(valid.current||cancelled.current||!state.fromNode||state.fromHandle?.type!=="source")return;
      const p="changedTouches" in e?e.changedTouches[0]:e;
      if(!p)return;
      const end=document.elementFromPoint(p.clientX,p.clientY);
      if(end?.classList.contains("react-flow__pane")){
        const src=state.fromNode.id;
        library(flow?.screenToFlowPosition({x:p.clientX,y:p.clientY}),src,cards.find(c=>c.ref.id===src)?.ref.kind)
      }else if(end?.closest(".react-flow__node")&&!end?.closest(".react-flow__handle.source"))error(tr("输入类型不匹配或端口已连接"))
    }}
    onPaneClick={()=>{clear();show("")}}
    onClickConnectStart={(_,p)=>{clickSource.current=p.nodeId||"";cancelled.current=false;pull(cards.find(c=>c.ref.id===p.nodeId)?.ref.kind||"in")}}
    onClickConnectEnd={()=>{clickSource.current="";pull(undefined)}}
    onConnect={c=>connected(c)}
    isValidConnection={canConnect}
    onReconnectStart={(_,e)=>{valid.current=false;cancelled.current=false;pull(e.targetHandle||"in")}} onReconnectEnd={()=>pull(undefined)}
    onReconnect={(edge,c)=>connected(c,edge.data?.pin)}
    onEdgeClick={(_,e)=>{mark([]);selectEdge(e.id);popup(undefined);surface.current?.focus()}}
    onEdgeContextMenu={(e,edge)=>{e.preventDefault();selectEdge(edge.id);context(e,{pin:edge.data!.pin})}}
    onNodeContextMenu={(e,n)=>{e.preventDefault();selectEdge("");context(e,{id:n.id})}}>
    <Background gap={20} size={1.15} color="var(--border-strong)"/>
    <MiniMap className="flow-map" pannable zoomable nodeColor={n=>n.selected?"var(--primary)":"var(--muted)"} maskColor="transparent" maskStrokeColor="var(--success)" maskStrokeWidth={2} />
  </ReactFlow>
  {menu&&<div className="rf-menu" role="menu" style={{top:menu.y,left:menu.x}}>
    {menu.pin?<button disabled={working} onClick={()=>{cut(menu.pin!);clear()}}>{tr("删除连线")}</button>:<>
    <button disabled={working||protectedId(menu.id!)} onClick={()=>{duplicate(menu.id!);clear()}}>{tr("复制节点")}</button>
    <button disabled={working||protectedId(menu.id!)} onClick={()=>{removeNode(menu.id!);clear()}}>{tr("删除节点")}</button></>}
  </div>}
</div>
        ) : (
          <div className="flow-list">
            {ordered.map((n, i) => (
              <button
                key={n.id}
                className="wf-row"
                aria-pressed={active?.id === n.id}
                onClick={() => focus(n.id)}
              >
                {icon(n.kind)}
                <strong>
                  {i + 1} · {n.alias?.trim() || title(n)}
                </strong>
                <span>{settings(n)}</span>
                <small>
                  {tr("上游依赖")} ·{" "}
                  {n.after
                    .map((id) => ordered.findIndex((s) => s.id === id) + 1)
                    .join(", ") || "—"}
                </small>
                {states?.[n.id] && status(states[n.id])}
              </button>
            ))}
          </div>
        )}

        {!list && (
          <>
            <div className="flow-zoom">
              <button aria-label="Zoom out" onClick={() => zoom(0.8)}>
                <ZoomOut size={16} />
              </button>
              <button onClick={() => zoom(1 / zoomLevel)}>
                {Math.round(zoomLevel * 100)}%
              </button>
              <button aria-label="Zoom in" onClick={() => zoom(1.25)}>
                <ZoomIn size={16} />
              </button>
              <button
                aria-label={tr("适应画布")}
                title={tr("适应画布")}
                onClick={() => autoFit()}
              >
                <Maximize size={16} />
              </button>
            </div>
            <small className="flow-tip">
              {wire
                ? tr("点击输入端连接或断开执行依赖")
                : tr("双击添加 · 右键管理连线 · Shift 框选")}
            </small>
          </>
        )}
        <div className="flow-dock">
          <button
            aria-pressed={drawer === "ai"}
            onClick={() => show(drawer === "ai" ? "" : "ai")}
          >
            <Sparkles size={16} />
            {tr("用 AI 调整步骤")}
          </button>
          <button
            aria-pressed={drawer === "log"}
            onClick={() => show(drawer === "log" ? "" : "log")}
          >
            <Terminal size={16} />
            {tr("执行日志")} · {Object.values(states ?? {}).filter(p=>p.state!=="running").length}/{total}
          </button>
        </div>
        {drawer && (
          <section className={"flow-float flow-" + drawer}>
            <header>
              <strong>
                {tr(
                  drawer === "library"
                    ? "节点库"
                    : drawer === "ai"
                      ? "用 AI 调整步骤"
                      : "执行日志",
                )}
              </strong>
              <button
                aria-label={tr("关闭")}
                onClick={() => {
                  show("");
                  link("");
                }}
              >
                <X size={16} />
              </button>
            </header>
            {drawer === "library" ? (
              <>
                {wire && (
                  <small>
                    {tr("上游依赖")} ·{" "}
                    {nodes.find(n=>n.id===wire)?.kind}
                  </small>
                )}
                <label>
                  <Search size={16} />
                  <input
                    autoFocus
                    placeholder={tr("搜索节点或驱动")}
                    value={query}
                    onChange={(e) => search(e.target.value)}
                    onKeyDown={(e) => {
                      if (
                        e.key === "Enter" &&
                        (options.length || matchingInputs.length) &&
                        !e.nativeEvent.isComposing
                      ) {
                        e.preventDefault();
                        if(matchingInputs.length&&query.trim())chooseInput(matchingInputs[0]);else if(options.length)pick(options[0]);
                      }
                    }}
                  />
                </label>
                {!query.trim() && !wire&&!pending&&!!recent.length && <div className="node-recents">
                  <small>{tr("最近使用")}</small>
                  {recent.map(k=><button key={k} disabled={nodes.length>=24} onClick={()=>pick(k)}
                    title={tr(catalog[k].title)} aria-label={tr("最近使用")+" · "+tr(catalog[k].title)}>{icon(k)}</button>)}
                </div>}

                {!!matchingInputs.length&&<section className="node-group in-library">
                <button className="node-group-title" aria-expanded={!!query.trim()||!folded.includes("inputs")} onClick={()=>fold(folded.includes("inputs")?folded.filter(k=>k!=="inputs"):[...folded,"inputs"])}>
                  <ChevronRight size={14}/>{tr("输入节点")}<small>{matchingInputs.length}</small>
                </button>
                {(!!query.trim()||!folded.includes("inputs"))&&matchingInputs.map(k=>{
                  const Icon=inputIcons[k];
                  return <button key={k} className="wf-row in-option" disabled={working} onClick={()=>chooseInput(k)}>
                  <Icon size={16}/><span><strong>{tr(inputLabels[k])}</strong>
                  <small>{tr(({project:"选择本机源码目录",requirement:"记录需求和业务规则",samples:"整数 → 整数或布尔值",target:"网站地址",dataset:"页面路径",criterion:"引用 UI 验收规则"})[k])}</small></span><Plus size={14}/></button>
                })}
                </section>}
                {Object.entries(nodeGroups).map(([group, caption])=>{
                  const matches=options.filter(k=>catalog[k].group===group);
                  if (!matches.length) return null;
                  const open=!!query.trim() || !folded.includes(group);
                  return <section className="node-group" key={group} data-group={group}>
                    <button className="node-group-title" aria-expanded={open} disabled={!!query.trim()}
                      onClick={()=>fold(open?[...folded,group]:folded.filter(g=>g!==group))}>
                      <ChevronRight size={14}/>{tr(caption)}<small>{matches.length}</small>
                    </button>
                    {open && matches.map(k=><button key={k} className="wf-row" disabled={!catalog[k].protected && nodes.length>=24}
                      onClick={()=>pick(k)}>
                      {icon(k)}<span><strong>{tr(catalog[k].title)}</strong>
                      <small>{tr(catalog[k].protected ? "系统节点 · 点击定位" : catalog[k].detail)}</small></span>
                      {catalog[k].protected ? <LockKeyhole size={14}/> : <Plus size={14}/>}
                    </button>)}
                  </section>
                })}
                {!wire&&!pending&&<ExtensionMenu compact filter={query}/>}
                {!options.length && !matchingInputs.length && (wire||pending||!extensions.choices.some(c=>(recipeTitle(c)+" "+c.bundle.manifest.name+" "+routeOf(c.recipe)).toLowerCase().includes(query.trim().toLowerCase()))) && <p>{tr("未找到匹配节点")}</p>}
                <small>
                  {nodes.length} / 24 · {tr("新节点自动连接汇总报告")}
                </small>
                {!wire&&!pending && !!versions.length && (
                  <details>
                    <summary>{tr("插入已保存工作流")}</summary>
                    {versions
                      .filter((v) =>
                        v.name.toLowerCase().includes(query.toLowerCase()),
                      )
                      .map((v) => (
                        <button
                          key={v.id}
                          className="wf-row"
                          onClick={() => {
                            insert(v);
                            show("");
                          }}
                        >
                          <Workflow size={16} />
                          {v.name} · {v.id.slice(0, 8)}
                        </button>
                      ))}
                  </details>
                )}
              </>
            ) : drawer === "ai" ? (
              ai
            ) : (
              results || <p>{tr("暂无执行记录")}</p>
            )}
          </section>
        )}
      </div>
      {visible && (
        <aside className="wf-box flow-inspector" data-compact={side<=290} style={{ width: side }}>
          <div
            role="separator"
            tabIndex={0}
            aria-label={tr("调整属性面板宽度")}
            aria-orientation="vertical"
            aria-valuenow={side}
            aria-valuemin={240}
            aria-valuemax={520}
            onPointerDown={(e) =>
              e.currentTarget.setPointerCapture(e.pointerId)
            }
            onPointerMove={(e) => {
              if (e.currentTarget.hasPointerCapture(e.pointerId))
                setSide(
                  clamp(
                    e.currentTarget.parentElement!.getBoundingClientRect()
                      .right - e.clientX,
                    240,
                    520,
                  ),
                );
            }}
            onKeyDown={(e) => {
              if (["ArrowLeft", "ArrowRight"].includes(e.key)) {
                e.preventDefault();
                setSide(
                  clamp(side + (e.key === "ArrowLeft" ? 20 : -20), 240, 520),
                );
              }
            }}
          />
          {inspector(()=>toggle(false),()=>show("log"))}
        </aside>
      )}
    </div>
  );
}
