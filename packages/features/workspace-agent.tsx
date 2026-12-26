"use client";
import {useExtensions} from "./extensions";
import { createContext, useContext, useEffect, useState, useRef } from "react";
import {
  Bot,
  ArrowUp,
  ChevronRight,
  ShieldCheck,
  Trash2,
  X,
  FileText,
  ScanSearch,
} from "lucide-react";
import { translate as tr, useLocale } from "@testos/i18n";

type PlanAction = "model" | "draft" | "preflight" | "debug" | "missing" | "evidence" | "explore" | "retest";
type Options={thread?:string;nodeId?:string;run?:string;step?:number;profile?:string;folder?:string;url?:string;note?:string;entry?:"blank"|"templates"|"workflows"};
export type PlanningSession={modelId:string;thread:string;goal:string;summary?:string;ready:boolean};
export type PlanRequest = { options?:Options; goal: string; scope: string; action: PlanAction };
export const PlanContext = createContext<{
  request?: PlanRequest;
  consume: () => void;
  open: () => void;
  start: (goal: string, action?: PlanAction, options?:Options) => void;
  models?:AssistantHost["models"];
  settings?:()=>void;
  pick?:AssistantHost["pick"];
  bind?:(next?:PlanningSession)=>void;
  session?:PlanningSession;
  selection?:{thread:string;id:string};
  selectModel?:(id:string)=>void;
  history:Map<string, Turn[]>;
} | null>(null);

export type AgentPage = {
  workflow?: { explore?:"page"|"project"; nodeId?:string;retry?:string; run?:string; missing?:boolean; ready: boolean; node?: string };
  id: string;
  title: string;
  facts: string[];
  hint: string;
};
type Payload = {
  question: string;
  language: string;
  facts: Record<string, string>;
  history: string[];
};
type Preview = { digest: string; model: string; endpoint: string };
type Reply = { suggestion?:"draft"|"preflight"; answer: string; sources: string[]; next: string };
export type AssistantHost = {
  scope: string;
  page: string;
  fallback?: AgentPage;
  pick?:()=>Promise<string|undefined>;
  models?:{items:{id:string;name?:string;model:string}[];active:string};
  ask: (payload: Payload, digest?: string, profile?:string) => Promise<Preview | Reply>;
  settings?: () => void;
  newTest: () => void;
};
export type Turn = Reply & { localRun?:string; payload: Payload; model: string };
export const AgentContext = createContext<(value: AgentPage | null) => void>(
  () => {},
);
// Register only deliberately selected fields. Never scrape DOM, inputs or page markup.
export function useAgentPage(value: AgentPage | null, enabled=true) {
  const register = useContext(AgentContext);
  const snapshot = JSON.stringify(value);
  useEffect(() => {
    if(!enabled)return;
    register(JSON.parse(snapshot));
    return () => register(null);
  }, [register, snapshot, enabled]);
}
export function planFacts(plan: {
  requirements: unknown[];
  cases: { steps: unknown[] }[];
  questions: string[];
  limitations: string[];
}) {
  return [
    tr("需求 / 用例 / 步骤") +
      " · " +
      [
        plan.requirements.length,
        plan.cases.length,
        plan.cases.reduce((s, c) => s + c.steps.length, 0),
      ].join(" / "),
    tr("待确认 / 限制") +
      " · " +
      plan.questions.length +
      " / " +
      plan.limitations.length,
    ...plan.cases
      .slice(0, 16)
      .map((c, i) => "#" + (i + 1) + " · " + c.steps.length + " " + tr("步骤")),
  ];
}
export function AgentButton({
  open,
  toggle,
}: {
  open: boolean;
  toggle: () => void;
}) {
  return (
    <button
      type="button"
      className="agent-toggle"
      title="TestOS Agent · Ctrl + Shift + J"
      aria-label="TestOS Agent"
      aria-expanded={open}
      onClick={toggle}
    >
      <Bot size={17} />
      <span>Agent</span>
    </button>
  );
}
export function modelMissing(models:AssistantHost["models"], id:string) {
  return !!models && !models.items.some(item=>item.id===(id||models.active));
}
export function ModelPicker({id,onChange,disabled,close}:{id:string;onChange:(id:string)=>void;disabled?:boolean;close?:()=>void}){
  const ctx=useContext(PlanContext), models=ctx?.models;
  if(!models)return null;
  if(!models.items.length)return <button type="button" className="model-choice" disabled={disabled} onClick={()=>{close?.();ctx?.settings?.()}}>{tr("配置模型")}</button>;
  const current=models.items.find(m=>m.id===models.active);
  return <select className="model-choice" aria-label={tr("会话模型")} value={id} disabled={disabled} onChange={e=>onChange(e.target.value)}>
    <option value="">{tr("默认模型")} {current?.name||current?.model}</option>
    {id&&!models.items.some(m=>m.id===id)&&<option value={id} disabled>{tr("模型不可用")}</option>}
    {models.items.map(m=><option key={m.id} value={m.id}>{m.name||m.model}{m.name&&m.name!==m.model?" · "+m.model:""}</option>)}
  </select>
}
export function AgentPanel({
  host,
  page,
  close,
  hidden,
}: {
  host: AssistantHost;
  page: AgentPage;
  close: () => void;
  hidden: boolean;
}) {
  const { locale } = useLocale();
  const planning = useContext(PlanContext);
  const [width, resize] = useState(388);
  const [query, write] = useState("");
  const extensions=useExtensions();
  const available=[...new Set(extensions.choices.flatMap(c=>c.recipe.steps.map(p=>p.op)))].sort();
  const session=planning?.session;
  const [localModel,switchModel]=useState("");
  const profile=session?.modelId??localModel;
  const [intent,setIntent]=useState("ask");
  const key=JSON.stringify([host.scope,host.page,page.id,locale]);
  const [turns, save] = useState<Turn[]>(()=>planning?.history.get(key)??[]);
  useEffect(()=>{
    const log=planning?.history;
    if(!log)return;
    if(!turns.length)log.delete(key);
    else {log.set(key,turns);if(log.size>20)log.delete(log.keys().next().value!)}
  },[turns,key]);
  const [pending, stage] = useState<Preview & { payload: Payload }>();
  const [busy, wait] = useState(false),
    [error, warn] = useState("");
  const [include, attach] = useState(false),
    [follow, remember] = useState(false);
  const [local, explain] = useState(false);
  const transcript = useRef<HTMLDivElement>(null);
  const seq = useRef(0);
  const context = JSON.stringify([page.workflow?.run,available,page.facts]);
  useEffect(() => {
    seq.current++;
    wait(false);
    stage(undefined);
    warn("");
    remember(false);
    attach(false);
    explain(false);
    return () => {
      seq.current++;
    };
  }, [context, locale, profile]);
  useEffect(() => {
    const e = transcript.current;
    if (e && !hidden && (pending || turns.length || error))
      e.scrollTop = e.scrollHeight;
  }, [pending, turns, hidden, error]);
  function reset() {
    seq.current++;
    write("");
    warn("");
    save([]);
    stage(undefined);
    remember(false);
    wait(false);
    explain(false);
  }
  async function submit() {
    if (busy || !query.trim()) return;
    if(intent!=="draft" && modelMissing(host.models,profile)){
      warn(tr("请先配置或选择可用模型。内容尚未发送。"));return;
    }
    if(!pending&&intent!=="ask"&&planning){
      if(session?.ready===false)return;
      planning.start(query.trim(),intent==="model"?"model":"draft",{profile});
      write("");setIntent("ask");return;
    }
    const id = ++seq.current;
    wait(true);
    warn("");
    const payload = pending?.payload ?? {
      question: query.trim(),
      language: locale === "en-US" ? "en" : "zh",
      facts: include
        ? Object.fromEntries(
            [...(available.length?["Local templates (requires review): "+available.join(", ")]:[]), ...page.facts]
              .slice(0, 26)
              .map((v, i) => ["F" + (i + 1), v.slice(0, 240)]),
          )
        : {},
      history: follow
        ? turns
            .slice(-2)
            .map((t) => (t.payload.question + "\n" + t.answer).slice(0, 1600))
        : [],
    };
    try {
      let response = await host.ask(payload, pending?.digest,profile);
      let model=pending?.model;
      if (id !== seq.current) return;
      if (!pending && "digest" in response) {
        if (include || follow){
          stage({ ...response, payload });
          return;
        }
        model=response.model;
        response=await host.ask(payload,response.digest,profile);
        if(id!==seq.current)return;
      }
      if (
        !model ||
        !("answer" in response) ||
        !Array.isArray(response.sources) ||
        response.sources.some((k) => !Object.hasOwn(payload.facts, k))
      )
        throw Error(tr("无效的助手回复"));
      save((prev) => [
        ...prev.slice(-9),
        { ...response, payload, model: model!, localRun:page.workflow?.run },
      ]);
      write("");
      stage(undefined);
    } catch (e) {
      if (id === seq.current) {
        stage(undefined);
        warn(e instanceof Error ? e.message : String(e));
      }
    } finally {
      if (id === seq.current) wait(false);
    }
  }
  const excerpt = (data: Payload) => (
    <div className="agent-data">
      <p>{data.question}</p>
      {Object.entries(data.facts).map(([id, fact]) => (
        <p key={id}>
          <b>{id}</b> {fact}
        </p>
      ))}
      {data.history.map((h, i) => (
        <p key={i}>{h}</p>
      ))}
    </div>
  );
  return (
    <aside
      hidden={hidden}
      className="agent-panel"
      aria-busy={busy}
      aria-label={tr("测试助手")}
      style={{ width }}
    >
      <div
        className="agent-split"
        role="separator"
        aria-orientation="vertical"
        tabIndex={0}
        aria-valuemin={320}
        aria-valuemax={680}
        aria-valuenow={width}
        aria-label={tr("调整助手宽度")}
        onPointerDown={(e) => e.currentTarget.setPointerCapture(e.pointerId)}
        onPointerMove={(e) => {
          if (e.currentTarget.hasPointerCapture(e.pointerId))
            resize(Math.max(320, Math.min(680, window.innerWidth - e.clientX)));
        }}
        onKeyDown={(e) => {
          if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
            e.preventDefault();
            resize(
              Math.max(
                320,
                Math.min(680, width + (e.key === "ArrowLeft" ? 24 : -24)),
              ),
            );
          }
        }}
      />
      <header>
        <Bot size={21} />
        <strong>TestOS Agent</strong>
        <button
          aria-label={tr("清空对话")}
          title={tr("清空对话")}
          onClick={reset}
        >
          <Trash2 size={16} />
        </button>
        <button aria-label={tr("关闭助手")} onClick={close}>
          <X size={17} />
        </button>
      </header>
      <div className="agent-body" ref={transcript}>
        <div className="agent-context">
          <FileText size={16} />
          <strong>{page.title}</strong>
          <small>{tr("执行前确认")}</small>
        </div>
        {session?.goal&&<div className="agent-thread">
          <small>{tr("当前测试目标")}</small><p>{session.goal}</p>
          {session.summary&&<p>{session.summary}</p>}
        </div>}
        <p>{page.hint}</p>
        {page.workflow && planning && !pending && (
          <div className="agent-suggestions">
            <button disabled={busy || !page.workflow.ready} onClick={()=>planning.start("", "preflight")}>
              <ScanSearch size={15}/>{tr("检查当前工作流")}
            </button>
            {page.workflow.explore&&<button disabled={busy||!page.workflow.ready}
              onClick={()=>planning.start("","explore",{thread:session?.thread,nodeId:page.workflow?.nodeId})}>
              <ScanSearch size={15}/>{tr(page.workflow.explore==="page"?"预览页面发现范围":"审查工程与测试入口")}
            </button>}
            {page.workflow.retry&&<button disabled={busy||!page.workflow.ready}
              onClick={()=>planning.start("","retest",{thread:session?.thread,run:page.workflow?.retry})}>
              <ChevronRight size={15}/>{tr("预览完整复测")}
            </button>}
            {page.workflow.missing && <button disabled={busy||!page.workflow.ready} onClick={()=>planning.start("","missing")}>
              <ChevronRight size={15}/>{tr("定位首个缺项")}
            </button>}
            {page.workflow.run && <button disabled={busy||!page.workflow.ready} onClick={()=>planning.start("","evidence",{run:page.workflow?.run})}>
              <ScanSearch size={15}/>{tr("查看本次执行证据")}
            </button>}
            {page.workflow.node && <button disabled={busy || !page.workflow.ready} onClick={()=>planning.start("", "debug")}>
              <ChevronRight size={15}/>{tr("预览节点调试")} · {page.workflow.node}
            </button>}
          </div>
        )}
        <button
          className="agent-local"
          onClick={() => explain(!local)}
          aria-expanded={local}
        >
          <ScanSearch size={15} />
          {tr("本地摘要")} · {page.facts.length}
          <ChevronRight size={14} />
        </button>
        {local && (
          <div className="agent-data">
            {page.facts.map((v, i) => (
              <p key={i}>
                <b>F{i + 1}</b> {v}
              </p>
            ))}
          </div>
        )}
        {!pending && !turns.length && (
          <div className="agent-suggestions">
            {[
              "这份测试计划覆盖了什么？还缺什么？",
              "请解释当前结果，哪些结论还不能确定？",
              "下一步应该怎么验证？",
            ].map((q) => (
              <button disabled={busy} key={q} onClick={() => {write(tr(q));setIntent("ask");attach(true)}}>
                {tr(q)}
              </button>
            ))}
          </div>
        )}
        {turns.map((t, i) => (
          <article key={i}>
            <p className="agent-question">{t.payload.question}</p>
            <small>
              {t.model} · {tr("模型建议")}
            </small>
            <p>{t.answer}</p>
            {t.sources.length ? (
              <details>
                <summary>
                  {tr("引用依据")} · {t.sources.join(", ")}
                </summary>
                {t.sources.map((k) => (
                  <p key={k}>
                    {k} · {t.payload.facts[k]}
                    {planning && page.workflow?.run && t.localRun===page.workflow.run &&
                      /^#\d+ · /.test(t.payload.facts[k]) && !t.payload.facts[k].includes("NOT_RUN") &&
                      page.facts.some(f=>f.slice(0,240)===t.payload.facts[k]) &&
                      <button className="button button-secondary" disabled={busy||!!pending||!page.workflow.ready}
                        onClick={()=>planning.start("","evidence",{run:t.localRun,step:parseInt(t.payload.facts[k].slice(1),10)})}>
                        {tr("查看节点证据")}
                      </button>}
                  </p>
                ))}
              </details>
            ) : (
              <small>{tr("未引用当前证据")}</small>
            )}
            <strong>{tr("下一步验证")}</strong>
            <p>{t.next}</p>
            {planning&&t.suggestion==="draft"&&<button className="button button-secondary" disabled={busy||!!pending||session?.ready===false}
              onClick={()=>planning.start(t.payload.question,"draft",{profile})}>{tr("将问题带入工作流")}</button>}
            {planning&&page.workflow&&t.suggestion==="preflight"&&<button className="button button-secondary"
              disabled={busy||!!pending||session?.ready===false} onClick={()=>planning.start("","preflight")}>{tr("检查当前工作流")}</button>}
          </article>
        ))}
        {pending && (
          <section className="agent-preview">
            <strong>{tr("确认发送内容")}</strong>
            <p>
              {pending.model} · {pending.endpoint}
            </p>
            {excerpt(pending.payload)}
            <small>
              {tr("确认后调用一次模型，可能计费。请先移除敏感信息。")}
            </small>
          </section>
        )}
        {error && (
          <div role="alert">
            <p>{error}</p>
            {host.settings && (
              <button
                className="button button-secondary"
                onClick={() => {
                  close();
                  host.settings?.();
                }}
              >
                {tr("AI 设置")}
              </button>
            )}
          </div>
        )}
      </div>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        {!pending && (
          <>
            {intent==="ask"&&<><label>
              <input
                type="checkbox"
                checked={include}
                disabled={busy}
                onChange={(e) => attach(e.target.checked)}
              />
              {tr("附上页面摘要")}
            </label>
            {!!turns.length && (
              <label>
                <input
                  type="checkbox"
                  checked={follow}
                  disabled={busy}
                  onChange={(e) => remember(e.target.checked)}
                />
                {tr("附上最近两轮")}
              </label>
            )}
            </>}
            {available.length>0&&<button type="button" className="button button-secondary" onClick={()=>extensions.show()}>
              {tr("扩展模板")} · {extensions.choices.length}</button>}
            <textarea
              rows={3}
              maxLength={1200}
              value={query}
              disabled={busy}
              aria-label={tr("向助手提问")}
              placeholder={tr(intent==="ask"?"问我关于计划、结果或下一步的问题…":"描述希望创建或修改的测试…")}
              onKeyDown={e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();e.currentTarget.form?.requestSubmit()}}}
              onChange={(e) => write(e.target.value)}
            />
          </>
        )}
        {!pending&&<div className="agent-controls">
          {planning&&<select aria-label={tr("助手模式")} value={intent} disabled={busy} onChange={e=>setIntent(e.target.value)}>
            <option value="ask">{tr("询问助手")}</option>
            <option value="model">{tr("起草工作流")}</option>
            <option value="draft">{tr("补充需求")}</option>
          </select>}
          {intent!=="draft"&&<ModelPicker id={profile} close={close} disabled={busy} onChange={id=>session?planning?.selectModel?.(id):switchModel(id)}/>}
        </div>}
        <footer>
          {pending ? (
            <button
              type="button"
              className="button button-secondary"
              disabled={busy}
              onClick={() => stage(undefined)}
            >
              {tr("返回修改")}
            </button>
          ) : (
            <small>
              <ShieldCheck size={14} />
              {tr(intent==="draft"?"仅在本机编辑":intent==="model"?"发送需求，预览后采用":include||follow?"先预览，再发送":"只发送本次提问")}
            </small>
          )}
          <button
            className="button button-primary"
            disabled={busy || !query.trim() || (intent!=="ask"&&session?.ready===false)}
          >
            {busy ? tr("处理中") : pending ? tr("确认发送") : tr(intent==="draft"?"添加":intent==="ask"&&(include||follow)?"预览问题":"发送")}
            <ArrowUp size={15} />
          </button>
        </footer>
      </form>
    </aside>
  );
}
