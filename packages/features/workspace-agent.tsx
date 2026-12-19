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

type PlanAction = "model" | "draft" | "preflight" | "debug";
export type PlanRequest = { goal: string; scope: string; action: PlanAction };
export const PlanContext = createContext<{
  request?: PlanRequest;
  consume: () => void;
  open: () => void;
  start: (goal: string, action?: PlanAction) => void;
} | null>(null);

export type AgentPage = {
  workflow?: { ready: boolean; node?: string };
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
type Reply = { answer: string; sources: string[]; next: string };
export type AssistantHost = {
  scope: string;
  page: string;
  fallback?: AgentPage;
  ask: (payload: Payload, digest?: string) => Promise<Preview | Reply>;
  settings?: () => void;
  newTest: () => void;
};
type Turn = Reply & { payload: Payload; model: string };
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
  const [turns, save] = useState<Turn[]>([]);
  const [pending, stage] = useState<Preview & { payload: Payload }>();
  const [busy, wait] = useState(false),
    [error, warn] = useState("");
  const [include, attach] = useState(false),
    [follow, remember] = useState(false);
  const [local, explain] = useState(false);
  const transcript = useRef<HTMLDivElement>(null);
  const seq = useRef(0);
  const context = JSON.stringify(page.facts);
  useEffect(() => {
    seq.current++;
    wait(false);
    stage(undefined);
    warn("");
    remember(false);
    attach(false);
    save([]);
    write("");
    explain(false);
    return () => {
      seq.current++;
    };
  }, [context, locale]);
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
      let response = await host.ask(payload, pending?.digest);
      let model=pending?.model;
      if (id !== seq.current) return;
      if (!pending && "digest" in response) {
        if (include || follow){
          stage({ ...response, payload });
          return;
        }
        model=response.model;
        response=await host.ask(payload,response.digest);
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
        { ...response, payload, model: model! },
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
        <p>{page.hint}</p>
        {page.workflow && planning && !pending && (
          <div className="agent-suggestions">
            <button disabled={busy || !page.workflow.ready} onClick={()=>planning.start("", "preflight")}>
              <ScanSearch size={15}/>{tr("检查当前工作流")}
            </button>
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
              <button disabled={busy} key={q} onClick={() => write(tr(q))}>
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
                  </p>
                ))}
              </details>
            ) : (
              <small>{tr("未引用当前证据")}</small>
            )}
            <strong>{tr("下一步验证")}</strong>
            <p>{t.next}</p>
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
            <label>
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
            {available.length>0&&<button type="button" className="button button-secondary" onClick={()=>extensions.show()}>
              {tr("扩展模板")} · {extensions.choices.length}</button>}
            <textarea
              rows={3}
              maxLength={1200}
              value={query}
              disabled={busy}
              aria-label={tr("向助手提问")}
              placeholder={tr("问我关于计划、结果或下一步的问题…")}
              onChange={(e) => write(e.target.value)}
            />
          </>
        )}
        {!pending && planning && (
          <div className="agent-choices">
          <button type="button" className="agent-plan" disabled={busy || !query.trim() || page.workflow?.ready === false}
            title={tr("将需求带入测试会话，不执行")}
            onClick={() => planning.start(query.trim())}>
            <Bot size={16}/>{tr("继续测试会话")}
          </button>
          <button type="button" aria-description={tr("使用默认模型 · 需求文字与能力摘要 · 最多 3 次调用")} title={tr("使用默认模型 · 需求文字与能力摘要 · 最多 3 次调用")} className="agent-model" disabled={busy || !query.trim() || page.workflow?.ready === false}
            onClick={()=>planning.start(query.trim(),"model")}>{tr("AI 规划")}</button>
          </div>
        )}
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
              {tr(include||follow?"先预览，再发送":"只发送本次提问")}
            </small>
          )}
          <button
            className="button button-primary"
            disabled={busy || !query.trim()}
          >
            {busy ? tr("处理中") : pending ? tr("确认发送") : tr(include||follow?"预览问题":"发送")}
            <ArrowUp size={15} />
          </button>
        </footer>
      </form>
    </aside>
  );
}
