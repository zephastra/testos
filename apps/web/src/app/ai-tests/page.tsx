"use client";
import {LinkRecord,useProjects} from "@testos/features/project-space";
import { Tasks } from "@testos/features/tasks";
import { useAgentPage,planFacts } from "@testos/features/workspace-agent";
import { translate as tr, useLocale } from "@/lib/i18n";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState, useEffect } from "react";
import {
  BrainCircuit,
  CheckCircle2,
  FileText,
  Play,
  RefreshCw,
  Sparkles,
  ShieldCheck,
  Download,
  Clock3,
} from "lucide-react";
import { hasRole, useAuth } from "@/components/providers";
import { ErrorState, Loading, Badge, formatTime } from "@/components/ui";
import { useData } from "@/lib/use-data";
import { request } from "@/lib/api";
import type { AITask, AITarget, Run, Scenario } from "@/lib/types";
const states: Record<string, string> = {
  get QUEUED() {
    return tr("等待规划");
  },
  get PLANNING() {
    return tr("正在规划");
  },
  get READY() {
    return tr("等待确认 / 可回放");
  },
  get NEEDS_INPUT() {
    return tr("需要补充信息");
  },
  get ERROR() {
    return tr("规划失败");
  },
};
function targetURL(t: AITarget) {
  return `${t.schemes[0]}://${t.host.includes(":") ? `[${t.host}]` : t.host}:${t.ports[0]}${t.path_prefixes[0]}`;
}
export default function AITests() {
  useLocale();
  const router = useRouter();
  const { session } = useAuth();
  const token = session?.access_token;
  const canCreate = hasRole(session?.roles ?? [], [
    "owner",
    "admin",
    "operator",
  ]);
  const project=useProjects();
  const available=project.projects.filter(p=>!p.archived);
  const selectedProject=project.id?available.find(p=>p.id===project.id):available.length===1?available[0]:undefined;
  const tasks = useData<AITask[]>("/ai/tasks", [], 3000, true);
  const targets = useData<AITarget[]>("/ai/targets", []);
  const capabilities = useData<{
    model_configured: boolean;
    model?: string;
  } | null>("/ai/capabilities", null);
  const runs = useData<Run[]>("/runs", [], 3000, true);
  const [selected, setSelected] = useState<AITask | null>(null);
  const active = tasks.data.find((t) => t.id === selected?.id) ?? selected;
  const [goal, setGoal] = useState("");
  const [requirements, setRequirements] = useState("");
  const [targetId, setTargetId] = useState("local-reference-target");
  const [url, setUrl] = useState("http://127.0.0.1:9001/work");
  const [mode, setMode] = useState("page_checks");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [accept, setAccept] = useState(false);
  const [dataAccept, setDataAccept] = useState(false);
  const executionKey = useRef<string | null>(null);
  const planningKey = useRef<{
    signature: string;
    key: string;
  } | null>(null);
  const target = targets.data.find((t) => t.id === targetId);
  const plan = active?.data.plan;
  useAgentPage(plan?{id:active!.id,title:tr("测试计划"),facts:planFacts(plan),hint:tr("先核对需求、用例和待确认项。计划尚不能证明实际通过。")}:null);
  const latestRun = active?.data.runs.at(-1);
  const generated = active?.data.model_call;
  useEffect(() => {
    if (!session) return;
    const key = `testos.intent:${session.tenant_id}:${session.principal_id}`;
    try {
      const raw = sessionStorage.getItem(key);
      if (raw) {
        const draft = JSON.parse(raw);
        if (typeof draft.goal === "string") setGoal(draft.goal);
        if (typeof draft.requirements === "string")
          setRequirements(draft.requirements);
        sessionStorage.removeItem(key);
      }
    } catch {}
  }, [session]);
  function choose(t: AITask) {
    router.push(`/workspace?task=${t.id}`);
    setSelected(t);
    setAccept(false);
    setDataAccept(false);
    executionKey.current = null;
    setMessage("");
  }
  function dataMode(value: string) {
    setMode(value);
    if (target) {
      const base = new URL(targetURL(target));
      setUrl(
        value === "isolated_reference"
          ? base.origin + "/sandbox/__TESTOS_RUN__/shop"
          : targetURL(target),
      );
    }
  }
  async function generate(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!target) return;
    setBusy(true);
    setMessage("");
    const f = new FormData(e.currentTarget);
    try {
      if(!selectedProject)throw Error(tr("请选择所属项目"));
      const result = await request<AITask>("/ai/tasks", token, {
        method: "POST",
        body: (() => {
          const body = {
            goal,
            requirements: requirements.trim() || goal,
            target_url: url,
            target: target.target,
            authorization: target.id,
            environment: "test",
            data_mode: mode,
            timeout_seconds: Number(f.get("timeout") || 60),
          };
          const signature = JSON.stringify([selectedProject.id,body]);
          if (planningKey.current?.signature !== signature)
            planningKey.current = { signature, key: crypto.randomUUID() };
          return JSON.stringify({
            ...body,
            request_id: planningKey.current.key,
          });
        })(),
      });
      project.bind("ai",result.id,selectedProject.id);
      choose(result);
      planningKey.current = null;
      tasks.reload();
    } catch (e) {
      setMessage(String(e));
    } finally {
      setBusy(false);
    }
  }
  async function execute() {
    if (!active) return;
    setBusy(true);
    setMessage("");
    executionKey.current ??= crypto.randomUUID();
    try {
      const id=project.ownerOf("ai",active.id);
      if(!available.some(p=>p.id===id)||project.id&&project.id!==id)throw Error(tr("请先核对历史记录的项目归属"));
      const result = await request<Run>(
        `/ai/tasks/${active.id}/execute`,
        token,
        {
          method: "POST",
          body: JSON.stringify({
            plan_hash: active.data.plan_hash,
            confirm_acceptance: accept,
            confirm_data_effects: dataAccept,
            idempotency_key: executionKey.current,
          }),
        },
      );
      project.bind("run",result.id,id);
      executionKey.current = null;
      tasks.reload();
      runs.reload();
      setMessage(tr("已提交固定测试：{0}。本次执行不调用模型。", [result.id]));
    } catch (e) {
      setMessage(String(e));
    } finally {
      setBusy(false);
    }
  }
  async function download() {
    if (!latestRun) return;
    try {
      const run = await request<Run>(`/runs/${latestRun.id}`, token);
      const scenario = await request<Scenario>(
        `/scenarios/${run.scenario_id}`,
        token,
      );
      const href = URL.createObjectURL(
        new Blob([JSON.stringify(scenario.spec, null, 2)], {
          type: "application/json",
        }),
      );
      const a = document.createElement("a");
      a.href = href;
      a.download = `${run.scenario_id}.json`;
      a.click();
      URL.revokeObjectURL(href);
    } catch (e) {
      setMessage(String(e));
    }
  }
  async function importText(file?: File) {
    if (!file) return;
    if (file.size > 16000) {
      setMessage(tr("首版文本需求不超过 16 KB，请拆分测试范围。"));
      return;
    }
    setRequirements(await file.text());
  }
  return (
    <Tasks
      description={tr(
        "描述业务目标，审查测试计划，让系统执行并留下可复用的证据。",
      )}
      actions={
        hasRole(session?.roles ?? [], ["owner", "admin"]) ? (
          <Link className="button button-secondary" href="/ai-settings">
            {tr("模型与目标设置")}
          </Link>
        ) : undefined
      }
      notice={
        <>
          <p>{selectedProject ? tr("所属项目")+" · "+selectedProject.name : tr("请选择所属项目")}</p>
          {message ? (
            <p className="notice" role="status">
              {message}
            </p>
          ) : null}
          {!capabilities.data?.model_configured && !capabilities.loading ? (
            <div className="notice notice-warning">
              <BrainCircuit size={18} />
              <div>
                <strong>{tr("尚未连接真实模型服务")}</strong>
                <p>
                  {tr(
                    "请由管理员在 AI 设置中配置兼容 OpenAI 的地址、模型和密钥。配置完成后即可生成计划。",
                  )}
                </p>
              </div>
            </div>
          ) : null}
          {capabilities.error ? (
            <ErrorState
              message={capabilities.error}
              retry={capabilities.reload}
            />
          ) : null}
        </>
      }
      goal={goal}
      change={setGoal}
      limit={4000}
      required
      submit={generate}
      loading={tasks.loading}
      history={tasks.data.filter(t=>!project.id||project.ownerOf("ai",t.id)===project.id).map((t) => ({
        association:<LinkRecord type="ai" record={t.id} related={t.data.runs.map(r=>r.id)}/>,
        id: t.id,
        title: t.data.plan?.title ?? t.data.request.goal,
        detail: formatTime(t.created_at) + " · " + t.data.model,
        state: states[t.status] ?? t.status,
        selected: active?.id === t.id,
        open: () => choose(t),
      }))}
      review={
        <>
          {tasks.error ? (
            <ErrorState message={tasks.error} retry={tasks.reload} />
          ) : null}
          {active ? (
            <>
              <section className="card">
                <div className="card-header">
                  <h2>
                    <FileText size={18} />
                    {plan?.title ?? tr("测试规划")}
                  </h2>
                  <Badge
                    tone={
                      active.status === "ERROR"
                        ? "danger"
                        : active.status === "READY"
                          ? "success"
                          : "info"
                    }
                  >
                    {states[active.status] ?? active.status}
                  </Badge>
                </div>
                <div className="card-body">
                  <p className="cell-muted">{active.data.request.goal}</p>
                  <div className="ai-event-list">
                    {active.data.events.map((event, i) => (
                      <div key={i}>
                        <Clock3 size={14} />
                        <span>{event.message}</span>
                        <time>{formatTime(event.at)}</time>
                      </div>
                    ))}
                  </div>
                  {active.data.error ? (
                    <p role="alert" className="error-state">
                      {active.data.error}
                    </p>
                  ) : null}
                  {["QUEUED", "PLANNING"].includes(active.status) ? (
                    <Loading label={tr("正在生成真实计划，尚未执行测试")} />
                  ) : null}
                  {plan ? (
                    <>
                      <p>{plan.summary}</p>
                      {plan.questions.length ? (
                        <div
                          className="notice notice-warning"
                          style={{ marginTop: 16, display: "block" }}
                        >
                          <strong>{tr("需要补充的信息")}</strong>
                          <ul>
                            {plan.questions.map((q) => (
                              <li key={q}>{q}</li>
                            ))}
                          </ul>
                          <button
                            className="button button-secondary"
                            onClick={() => {
                              setGoal(active.data.request.goal);
                              setRequirements(
                                active.data.request.requirements +
                                  tr("\n\n待补充：\n") +
                                  plan.questions.join("\n"),
                              );
                              setSelected(null);
                            }}
                          >
                            {tr("补充需求并创建新计划")}
                          </button>
                        </div>
                      ) : null}
                      <h3 className="ai-section-title">
                        {tr("需求与验收来源")}
                      </h3>
                      {plan.requirements.map((r) => (
                        <div className="ai-criterion" key={r.id}>
                          <strong>{r.title}</strong>
                          <blockquote>{r.source_quote}</blockquote>
                          <p>
                            {tr("验收：")}
                            {r.expected_result}
                          </p>
                        </div>
                      ))}
                      <h3 className="ai-section-title">
                        {tr("固定测试步骤 ·")}
                        {plan.cases.length}
                        {tr("个用例")}
                      </h3>
                      {plan.cases.map((c) => (
                        <details className="ai-case" key={c.id}>
                          <summary>
                            {c.title}
                            <span>
                              {tr("关联")}
                              {c.requirement_id} · {c.steps.length}
                              {tr("步")}
                            </span>
                          </summary>
                          <ol>
                            {c.steps.map((s, i) => (
                              <li key={i}>
                                <code>{JSON.stringify(s)}</code>
                              </li>
                            ))}
                          </ol>
                        </details>
                      ))}
                      <h3 className="ai-section-title">
                        {tr("执行范围与数据处理")}
                      </h3>
                      <div className="ai-data-summary">
                        <ShieldCheck size={18} />
                        <div>
                          <strong>
                            {active.data.request.data_mode ===
                            "isolated_reference"
                              ? tr(
                                  "每次运行创建独立库存、优惠券与订单，结束后删除并验证",
                                )
                              : tr("独立浏览器上下文，仅访问页面与执行断言")}
                          </strong>
                          <p>{plan.data_effects}</p>
                          <p>
                            {tr("执行时限")}
                            {active.data.request.timeout_seconds}
                            {tr("秒；回放模型调用 0 次。")}
                            {generated
                              ? tr("本次规划调用 {0} 次，Token：{1}。", [
                                  generated.calls,
                                  generated.usage?.total_tokens ??
                                    tr("供应商未提供"),
                                ])
                              : ""}
                          </p>
                        </div>
                      </div>
                      {plan.limitations.length ? (
                        <details className="ai-case">
                          <summary>{tr("未覆盖内容与限制")}</summary>
                          <ul>
                            {plan.limitations.map((l) => (
                              <li key={l}>{l}</li>
                            ))}
                          </ul>
                        </details>
                      ) : null}
                      <p className="form-hint">
                        {tr("计划版本：")}
                        <code>{active.data.plan_hash?.slice(0, 16)}</code>
                        {tr("· 人工确认后生成版本化需求、用例与数据策略。")}
                      </p>
                      {active.status === "READY" && canCreate ? (
                        <div className="ai-approval">
                          <label className="ai-checkbox">
                            <input
                              type="checkbox"
                              checked={accept}
                              onChange={(e) => setAccept(e.target.checked)}
                            />
                            {tr("我已核对来源、验收标准与固定测试步骤")}
                          </label>
                          <label className="ai-checkbox">
                            <input
                              type="checkbox"
                              checked={dataAccept}
                              onChange={(e) => setDataAccept(e.target.checked)}
                            />
                            {tr("我确认测试范围、时限和上述数据处理方案")}
                          </label>
                          <div className="ai-form-actions">
                            <button
                              className="button button-primary"
                              disabled={busy || !accept || !dataAccept}
                              onClick={() => void execute()}
                            >
                              {active.data.runs.length ? (
                                <RefreshCw size={15} />
                              ) : (
                                <Play size={15} />
                              )}{" "}
                              {active.data.runs.length
                                ? tr("再次执行固定测试")
                                : tr("确认计划并执行")}
                            </button>
                            {latestRun ? (
                              <button
                                className="button button-secondary"
                                onClick={() => void download()}
                              >
                                <Download size={15} />
                                {tr("下载回放配置")}
                              </button>
                            ) : null}
                          </div>
                        </div>
                      ) : null}
                    </>
                  ) : null}
                </div>
              </section>
              {active.data.runs.length ? (
                <section className="card" style={{ marginTop: 20 }}>
                  <div className="card-header">
                    <h2>
                      <CheckCircle2 size={17} />
                      {tr("实际执行与证据")}
                    </h2>
                    <Link href="/test-design">{tr("查看需求覆盖")}</Link>
                  </div>
                  <div className="card-body">
                    {[...active.data.runs].reverse().map((r) => {
                      const actual = runs.data.find((run) => run.id === r.id);
                      return (
                        <div className="account-session" key={r.id}>
                          <div>
                            <Link href={`/runs/${r.id}`}>{r.id}</Link>
                            <p>
                              {formatTime(r.approved_at)}
                              {tr("· 由")}
                              {r.approved_by}
                              {tr("确认 · 固定计划回放")}
                            </p>
                          </div>
                          <Badge
                            tone={
                              actual?.outcome === "PASS"
                                ? "success"
                                : actual?.outcome === "FAIL"
                                  ? "danger"
                                  : "neutral"
                            }
                          >
                            {actual
                              ? [actual.execution_status, actual.outcome].join(
                                  " · ",
                                )
                              : tr("读取运行记录")}
                          </Badge>
                        </div>
                      );
                    })}
                  </div>
                </section>
              ) : null}
            </>
          ) : (
            <section className="card ai-task-empty">
              <div className="ai-empty-icon">
                <BrainCircuit size={32} />
              </div>
              <h2>{tr("从业务目标开始")}</h2>
              <p>
                {tr(
                  "AI 将提出可审查的计划，系统负责固定步骤执行、证据与判定。",
                )}
              </p>
              <div>
                <span>{tr("提供目标与需求")}</span>
                <span>{tr("确认计划")}</span>
                <span>{tr("执行与回放")}</span>
              </div>
            </section>
          )}
        </>
      }
    >
      <div className="form-field">
        <div className="ai-label-row">
          <label htmlFor="ai-requirements">
            {tr("需求与验收标准（可选）")}
          </label>
          <label className="ai-import">
            {tr("导入文本")}
            <input
              type="file"
              accept=".txt,.md,.json,.yaml,.yml"
              onChange={(e) => void importText(e.target.files?.[0])}
            />
          </label>
        </div>
        <textarea
          id="ai-requirements"
          value={requirements}
          onChange={(e) => setRequirements(e.target.value)}
          maxLength={16000}
          rows={4}
          placeholder={tr(
            "可粘贴已有验收标准；没有明确依据时，AI 会集中询问。请勿粘贴密码或密钥。",
          )}
        />
      </div>
      <div className="form-field">
        <label htmlFor="ai-target">{tr("已授权目标")}</label>
        <select
          id="ai-target"
          value={targetId}
          onChange={(e) => {
            setTargetId(e.target.value);
            const t = targets.data.find((t) => t.id === e.target.value);
            if (t) {
              setMode("page_checks");
              setUrl(targetURL(t));
            }
          }}
        >
          {targets.data.map((t) => (
            <option key={t.id} value={t.id}>
              {t.id} · {t.host}
            </option>
          ))}
        </select>
      </div>
      <div className="form-field">
        <label htmlFor="ai-url">{tr("目标页面")}</label>
        <input
          id="ai-url"
          type="url"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          readOnly={mode === "isolated_reference"}
          required
        />
      </div>
      <details className="ai-options">
        <summary>{tr("数据策略与执行时限")}</summary>
        <div className="form-field">
          <label htmlFor="ai-data">{tr("数据策略")}</label>
          <select
            id="ai-data"
            value={mode}
            onChange={(e) => dataMode(e.target.value)}
          >
            <option value="page_checks">{tr("仅页面访问与断言")}</option>
            <option
              value="isolated_reference"
              disabled={
                ![
                  "local-reference-target",
                  "compose-reference-target",
                ].includes(targetId)
              }
            >
              {tr("参考目标隔离数据（优惠券 / 库存）")}
            </option>
          </select>
          <p className="form-hint">
            {tr(
              "页面模式不执行输入、点击或提交。写入测试必须具备受支持的数据隔离与清理方案。",
            )}
          </p>
        </div>
        <div className="form-field">
          <label htmlFor="ai-timeout">{tr("单次执行时限（秒）")}</label>
          <input
            id="ai-timeout"
            name="timeout"
            type="number"
            min="10"
            max="180"
            defaultValue="60"
          />
        </div>
      </details>
      <p className="form-hint">
        {tr(
          "生成时会读取授权页面摘要，并将需求发送给已配置的模型。每份计划最多调用一次；不会自动启动测试。",
        )}
      </p>
      <button
        className="button button-primary ai-generate"
        disabled={
          busy || !canCreate || !capabilities.data?.model_configured || !target
        }
      >
        <Sparkles size={16} />
        {tr("生成真实测试计划")}
      </button>
    </Tasks>
  );
}
