import { useRef, useState, useEffect, type ComponentType } from "react";
import { Workflow, Plus, X, LoaderCircle } from "lucide-react";
import { translate as tr } from "@testos/i18n";
import type { StudioHost } from "@testos/platform/workflow";

export type CloseGuard = {dirty:boolean; save:()=>Promise<boolean>; discard:()=>void};
type Info = {
  name: string;
  busy: boolean;
  documentId: string;
  editing: boolean;
};
export type DocumentProps = {
  host: StudioHost;
  visible: boolean;
  initial: boolean;
  guard: (value:CloseGuard)=>void;
  resume?:string;
  opened: string[];
  publish: (info: Info) => void;
};
const blank = (id: number,resume?:string) => ({
  resume,
  id,
  name: "",
  busy: false,
  documentId: "",
  editing: false,
});
export function EditorTabs({
  host,
  Editor,
}: {
  host: StudioHost;
  Editor: ComponentType<DocumentProps>;
}) {
  const [items, set] = useState([blank(0)]),
    [active, select] = useState(0);
  const counter = useRef(0);
  const guards=useRef(new Map<number, CloseGuard>());
  const recent=useRef<string[]>([]);
  const dialog=useRef<HTMLDialogElement>(null);
  const [closing,confirmClose]=useState<number>();
  const [saving,setSaving]=useState(false);
  const strip=useRef<HTMLElement>(null);
  useEffect(()=>{strip.current?.querySelector('[aria-current="page"]')?.scrollIntoView({block:"nearest",inline:"nearest"})},[active]);
  function add(resume?:string) {
    if(items.length>=8)return;
    const id = ++counter.current;
    set(rows=>[...rows,blank(id,resume)]);
    select(id);
  }
  function finish(id:number,discard=false){
    const pos=items.findIndex(t=>t.id===id);
    const row=items[pos];
    if(!row||row.busy)return;
    if(discard)guards.current.get(id)?.discard();
    else if(row.documentId)recent.current=[row.documentId,...recent.current].slice(0,8);
    guards.current.delete(id);
    const next=items.filter(t=>t.id!==id);
    if(!next.length)next.push(blank(++counter.current));
    set(next);
    if(active===id)select(next[Math.min(pos,next.length-1)].id);
  }
  function close(id:number){
    if(items.find(t=>t.id===id)?.busy||dialog.current?.open)return;
    if(guards.current.get(id)?.dirty){
      confirmClose(id);dialog.current?.showModal();
    }else finish(id);
  }
  useEffect(()=>{
    function keys(e:KeyboardEvent){
      if(!(e.ctrlKey||e.metaKey)||e.altKey||e.repeat||e.isComposing||document.querySelector("dialog[open]"))return;
      if(e.key.toLowerCase()==="t"){
        e.preventDefault();
        if(!e.shiftKey)add();
        else if(items.length<8){
          while(recent.current.length){
            const key=recent.current.pop()!;
            if(!items.some(t=>t.documentId===key)&&sessionStorage.getItem(key)){add(key);break}
          }
        }
      }else if(e.key.toLowerCase()==="w"&&!e.shiftKey){e.preventDefault();close(active)}
      else if(e.key==="Tab"){
        e.preventDefault();select(items[(items.findIndex(t=>t.id===active)+(e.shiftKey?-1:1)+items.length)%items.length].id)
      }
    }
    window.addEventListener("keydown",keys);
    return ()=>window.removeEventListener("keydown",keys);
  });
  return (
    <div className="wf-tabs" data-tabs="true">
      <dialog ref={dialog} className="os-decision tab-decision" aria-label={tr("关闭工作流")} onCancel={e=>{if(saving)e.preventDefault()}}>
        <header><strong>{tr("关闭工作流")}</strong></header>
        <div className="decision-content"><p>{items.find(t=>t.id===closing)?.name||tr("新建测试")}</p>
          {tr("有未保存的更改。放弃后将移除此草稿，已保存的版本和执行记录不受影响。")}</div>
        <footer>
          <button className="button button-secondary" disabled={saving} onClick={()=>dialog.current?.close()}>{tr("取消")}</button>
          <button className="button button-secondary" disabled={saving} onClick={()=>{dialog.current?.close();finish(closing!,true)}}>{tr("放弃更改")}</button>
          <button className="button button-primary" disabled={saving} onClick={async()=>{
            const id=closing!;setSaving(true);
            try{if(await guards.current.get(id)?.save())finish(id);else select(id)}
            finally{setSaving(false);dialog.current?.close()}
          }}>{tr("保存并关闭")}</button>
        </footer>
      </dialog>
      <nav ref={strip} aria-label={tr("工作流标签")} className="wf-tabstrip">
          {items.map((t, i) => (
            <div key={t.id} data-active={t.id === active}>
              <button
                aria-current={t.id === active ? "page" : undefined}
                title={t.name}
                onClick={() => select(t.id)}
              >
                {t.busy ? <LoaderCircle size={14} /> : <Workflow size={14} />}
                <span>{t.name || tr("新建测试")}</span>
              </button>
              <button
                  aria-label={tr("关闭标签") + " " + (i + 1)}
                  disabled={t.busy}
                  onClick={() => close(t.id)}
                >
                  <X size={13} />
                </button>
            </div>
          ))}
          <button
            disabled={items.length >= 8}
            aria-label={tr("新建工作流标签")}
            title={tr("新建工作流标签")}
            onClick={()=>add()}
          >
            <Plus size={16} />
          </button>
      </nav>
      {items.map((t) => (
        <div key={t.id} className="wf-document" hidden={active !== t.id}>
          <Editor
            host={host}
            initial={t.id === 0}
            resume={t.resume}
            guard={value=>guards.current.set(t.id,value)}
            visible={t.id === active}
            opened={items
              .filter((v) => v.id !== t.id && v.editing)
              .map((v) => v.documentId)}
            publish={(info) =>
              set((rows) =>
                rows.map((r) => (r.id === t.id ? { ...r, ...info } : r)),
              )
            }
          />
        </div>
      ))}
    </div>
  );
}
