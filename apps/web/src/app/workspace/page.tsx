"use client";
import { askConfirm } from "@testos/ui/decision";
import {
  Workbench,

  Diagnosis,
  RunReport,
  Evidence,
  boundPane,
  defaultSizes,
  type Pane,
} from "@testos/features/workbench";
import { RunHeader } from "@testos/features/panels";
import {useProjects} from "@testos/features/project-space";
import { useAgentPage,planFacts } from "@testos/features/workspace-agent";
import { translate as tr, useLocale } from "@/lib/i18n";
import Link from "next/link";
import { Suspense, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Activity,
  ArrowRight,
  ChevronDown,
  Download,
  FileText,
  Focus,
  Image as ImageIcon,
  Layers,
  PanelLeft,
  PanelRight,
  Play,
  Sparkles,
  Terminal,
  TriangleAlert,
  X,
} from "lucide-react";
import { useAuth, hasRole } from "@/components/providers";
import { useData } from "@/lib/use-data";
import { request, API_URL } from "@/lib/api";
import { ErrorState, Loading, formatTime } from "@/components/ui";
import type { AITask, Run, RunReport as RunData, Scenario } from "@/lib/types";
import {displayValue, type CheckLine} from "@testos/platform/report";
type Artifact = {
  path: string;
  kind: string;
  sha256?: string;
};
type Step = {
  index: number;
  action: string;
  passed: boolean;
  message?: string;
  details?: Record<string, unknown>;
};
type Diagnosis = {
  model: string;
  evidence: Record<
    string,
    { name?: string; value?: number; step?: number; index?: number }
  >;
  diagnosis: {
    findings: {
      observation: string;
      hypothesis: string;
      evidence_ids: string[];
    }[];
    gaps: string[];
    next_checks: string[];
  };
};

type LocatorPreview = {
  digest: string;
  before: Record<string, unknown>;
  after: Record<string, unknown>;
  step: number;
  source_version: string;
};

function Workspace() {
  const projects=useProjects();
  const { locale } = useLocale();
  const params = useSearchParams();
  const router = useRouter();
  const { session } = useAuth();
  const token = session?.access_token;
  const taskId = params.get("task");
  const suppliedRun = params.get("run");
  const task = useData<AITask | null>(
    taskId ? `/ai/tasks/${encodeURIComponent(taskId)}` : null,
    null,
    3000,
    true,
  );
  const [runChoice, setRunChoice] = useState<string | null>(null);
  const runId = runChoice ?? suppliedRun ?? task.data?.data.runs.at(-1)?.id;
  const report = useData<RunData | null>(
    runId ? `/runs/${encodeURIComponent(runId)}/report` : null,
    null,
    2500,
    true,
  );
  const allTasks = useData<AITask[]>("/ai/tasks", [], 5000, true);
  const scenario = useData<Scenario | null>(
    report.data?.run.scenario_id
      ? `/scenarios/${encodeURIComponent(report.data.run.scenario_id)}`
      : null,
    null,
  );
  const canExecute = hasRole(session?.roles ?? [], [
    "owner",
    "admin",
    "operator",
  ]);
  const [tree, setTree] = useState(false);
  const [assistant, setAssistant] = useState(false);
  const [consoleOpen, setConsoleOpen] = useState(false);
  const [focus, setFocus] = useState(false);
  const [sizes, setSizes] = useState(defaultSizes);
  const [sizesLoaded, setSizesLoaded] = useState<string | null>(null);
  const sizesStorage = session
    ? `testos.pane-sizes:${session.tenant_id}:${session.principal_id}`
    : null;
  useEffect(() => {
    if (!sizesStorage) return;
    try {
      const saved = JSON.parse(localStorage.getItem(sizesStorage) ?? "{}");
      setSizes({
        tree: Number.isFinite(saved?.tree)
          ? boundPane("tree", saved.tree)
          : defaultSizes.tree,
        assistant: Number.isFinite(saved?.assistant)
          ? boundPane("assistant", saved.assistant)
          : defaultSizes.assistant,
        console: Number.isFinite(saved?.console)
          ? boundPane("console", saved.console)
          : defaultSizes.console,
      });
    } catch {
      setSizes(defaultSizes);
    }
    setSizesLoaded(sizesStorage);
  }, [sizesStorage]);
  useEffect(() => {
    if (!sizesStorage || sizesLoaded !== sizesStorage) return;
    try {
      localStorage.setItem(sizesStorage, JSON.stringify(sizes));
    } catch {}
  }, [sizesStorage, sizesLoaded, sizes]);
  function resizePane(pane: Pane, size: number) {
    setSizes((previous) => ({ ...previous, [pane]: boundPane(pane, size) }));
  }
  const [tab, setTab] = useState("plan");
  const [panelTab, setPanelTab] = useState("events");
  const [selectedStep, setSelectedStep] = useState<number | null>(null);
  const [imageIndex, setImageIndex] = useState<number | null>(null);
  const [imageUrl, setImageUrl] = useState("");
  const [imageError, setImageError] = useState("");
  const [liveUrl, setLiveUrl] = useState("");
  const [liveTime, setLiveTime] = useState("");
  const [natural, setNatural] = useState({ width: 1, height: 1 });
  const [accept, setAccept] = useState(false);
  const [dataAccept, setDataAccept] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [followup, setFollowup] = useState("");
  const [draft, setDraft] = useState("");
  const [diagnosis, setDiagnosis] = useState<{
    runId: string;
    result?: Diagnosis;
    error?: string;
  } | null>(null);
  const [diagnosing, setDiagnosing] = useState(false);
  const [locator, setLocator] = useState("");
  const [locatorPreview, setLocatorPreview] = useState<{
    runId: string;
    testId: string;
    diff: LocatorPreview;
  } | null>(null);
  const [repairing, setRepairing] = useState(false);
  const key = useRef<string | null>(null);
  const [panelsLoaded, setPanelsLoaded] = useState<string | null>(null);
  const panelsStorage = session
    ? `testos.panels:${session.tenant_id}:${session.principal_id}`
    : null;
  const plan = task.data?.data.plan;
  const run = report.data?.run;
  const artifacts = (report.data?.artifacts ?? []) as unknown as Artifact[];
  const shots = artifacts
    .map((a, i) => ({ ...a, index: i }))
    .filter((a) => a.kind === "screenshot");
  const steps = (report.data?.details?.steps ?? []) as Step[];
  const failed =
    run?.outcome === "FAIL" ||
    ["ERROR", "UNKNOWN"].includes(run?.execution_status ?? "") ||
    (run?.execution_status === "COMPLETED" && run.outcome === "NOT_ASSESSED");
  const firstFailure =
    steps.find((s) => !s.passed)?.index ??
    report.data?.checks?.find((c) => !c.passed)?.index ??
    null;
  useAgentPage(run||plan?{
    id:JSON.stringify([taskId,runId]),title:run?tr("运行报告"):tr("测试计划"),
    facts:[...(run?[["Run",run.execution_status,run.validity,run.outcome,run.release_decision].join(" · "),
      "First failed step · "+(firstFailure??"—"),"Artifacts · "+artifacts.length,
      ...steps.slice(0,6).map(s=>"#"+s.index+" · "+s.action+" · "+(s.passed===true?"PASS":s.passed===false?"FAIL":"—"))]:[]),
      ...(plan?planFacts(plan):[])],
    hint:run?tr("只引用运行状态与步骤摘要。截图和日志原文不会发送。"):tr("先核对需求、用例和待确认项。计划尚不能证明实际通过。")
  }:null);
  const byIndex=new Map<number,CheckLine>();
  for(const s of steps) byIndex.set(s.index,{id:s.index,label:s.action,status:s.passed===true?"PASS":s.passed===false?"FAIL":"NOT_ASSESSED",raw:s,note:s.message,
     expected:displayValue(s.details?.expected),observed:displayValue(s.details?.actual)});
  for(const c of report.data?.checks||[]){
    const s=byIndex.get(c.index);
    byIndex.set(c.index,{id:c.index,label:c.name,status:c.passed===false||s?.status==="FAIL"?"FAIL":c.passed===true?"PASS":"NOT_ASSESSED",
      raw:{step:s?.raw,check:c},note:s?.note||displayValue(c.details?.message),expected:displayValue(c.details?.expected)??s?.expected,
      observed:displayValue(c.details?.actual)??s?.observed});
  }
  const lines=Array.from(byIndex.values());
  for(const [i,test] of (report.data?.traceability?.results||[]).entries()){
    lines.push({id:-i-1,label:test.case_id+" · "+test.metric,source:test.requirement.id+" v"+test.requirement.version+" / "+test.requirement.criterion_id,
      status:test.validity==="VALID"?test.outcome:"INCONCLUSIVE",expected:test.expression,
      observed:displayValue(report.data?.observations?.metrics?.[test.metric]),note:test.reasons.join(" · "),raw:test});
  }
  const focused=selectedStep??firstFailure??lines.find(r=>r.status==="FAIL")?.id??lines[0]?.id;
  const selectedCheck = report.data?.checks?.find(
    (c) => c.index === focused,
  );
  const selectedRecord = steps.find(
    (s) => s.index === focused,
  );
  const details = {...selectedRecord?.details,...selectedCheck?.details};
  const region = details.region as
    | {
        x: number;
        y: number;
        width: number;
        height: number;
      }
    | null
    | undefined;
  const preferred = String(details.screenshot_path ?? "")
    .split(/[\\/]/)
    .at(-1);
  const shot =
    shots.find((a) => a.index === imageIndex) ??
    shots.find(
      (a) => preferred && a.path.split(/[\\/]/).at(-1) === preferred,
    ) ??
    (focused===undefined ? shots.at(-1) : undefined);
  const title =
    plan?.title ??
    run?.scenario_id ??
    task.data?.data.request.goal ??
    tr("测试工作区");
  useEffect(() => {
    if (!panelsStorage) return;
    let saved = null;
    try {
      saved = JSON.parse(localStorage.getItem(panelsStorage) ?? "null");
    } catch {}
    setTree(saved?.tree ?? innerWidth >= 1500);
    setAssistant(saved?.assistant ?? innerWidth >= 1280);
    setConsoleOpen(saved?.console ?? innerHeight >= 900);
    setPanelsLoaded(panelsStorage);
  }, [panelsStorage]);
  useEffect(() => {
    if (!panelsStorage || panelsLoaded !== panelsStorage) return;
    try {
      localStorage.setItem(
        panelsStorage,
        JSON.stringify({ tree, assistant, console: consoleOpen }),
      );
    } catch {}
  }, [tree, assistant, consoleOpen, panelsStorage, panelsLoaded]);
  useEffect(() => {
    setRunChoice(null);
    setSelectedStep(null);
    setImageIndex(null);
    setAccept(false);
    setDataAccept(false);
    key.current = null;
    setTab(suppliedRun ? "evidence" : "plan");
  }, [taskId, suppliedRun]);
  useEffect(() => {
    if (firstFailure !== null) {
      setSelectedStep(firstFailure);
      setTab("evidence");
    }
  }, [runId, firstFailure]);
  useEffect(() => {
    setImageUrl("");
    setImageError("");
    if (!shot || !runId || !token) return;
    const controller = new AbortController();
    let objectUrl = "";
    fetch(
      `${API_URL}/runs/${encodeURIComponent(runId)}/artifacts/${shot.index}`,
      {
        headers: { Authorization: `Bearer ${token}` },
        signal: controller.signal,
      },
    )
      .then(async (r) => {
        if (!r.ok) throw new Error(tr("证据读取失败（{0}）", [r.status]));
        return r.blob();
      })
      .then((blob) => {
        if(controller.signal.aborted)return;
        objectUrl = URL.createObjectURL(blob);
        setImageUrl(objectUrl);
      })
      .catch((e) => {
        if (e.name !== "AbortError") setImageError(String(e));
      });
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [runId, shot?.path, shot?.index, token]);
  useEffect(() => {
    setLiveUrl("");
    setLiveTime("");
    if (!runId || run?.execution_status !== "RUNNING" || !token) return;
    let active = true;
    let pending = false;
    let current = "";
    const controller = new AbortController();
    async function capture() {
      if (pending) return;
      pending = true;
      try {
        const response = await fetch(
          `${API_URL}/runs/${encodeURIComponent(runId!)}/preview`,
          {
            headers: { Authorization: `Bearer ${token}` },
            signal: controller.signal,
          },
        );
        if (response.ok) {
          const blob = await response.blob();
          if (active) {
            const next = URL.createObjectURL(blob);
            const old = current;
            current = next;
            setLiveUrl(next);
            setLiveTime(response.headers.get("Last-Modified") ?? "");
            if (old) URL.revokeObjectURL(old);
          }
        }
      } catch {
      } finally {
        pending = false;
      }
    }
    void capture();
    const timer = setInterval(() => void capture(), 1500);
    return () => {
      active = false;
      controller.abort();
      clearInterval(timer);
      if (current) URL.revokeObjectURL(current);
    };
  }, [runId, run?.execution_status, token]);
  useEffect(() => {
    const listener = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (el.closest("input,textarea,select")) return;
      if (e.key === "Escape") setFocus(false);
      if (e.shiftKey && e.key === "F") {
        e.preventDefault();
        setFocus((v) => !v);
      }
    };
    window.addEventListener("keydown", listener);
    return () => window.removeEventListener("keydown", listener);
  }, []);
  function download(name: string, content: string, type = "text/markdown") {
    const url = URL.createObjectURL(new Blob([content], { type }));
    const a = document.createElement("a");
    a.href = url;
    a.download = name;
    a.click();
    URL.revokeObjectURL(url);
  }
  async function execute() {
    setBusy(true);
    setMessage("");
    key.current ??= crypto.randomUUID();
    try {
      const source=task.data?projects.ownerOf("ai",task.data.id):runId?projects.ownerOf("run",runId):"";
      const owner=source||projects.id;
      if(!projects.projects.some(p=>!p.archived&&p.id===owner)||projects.id&&owner!==projects.id)
        throw Error(tr("请选择所属项目"));
      let result: Run;
      if (task.data) {
        result = await request<Run>(
          `/ai/tasks/${task.data.id}/execute`,
          token,
          {
            method: "POST",
            body: JSON.stringify({
              plan_hash: task.data.data.plan_hash,
              confirm_acceptance: accept,
              confirm_data_effects: dataAccept,
              idempotency_key: key.current,
            }),
          },
        );
      } else {
        if (!scenario.data?.spec) throw new Error(tr("尚未读取到固定测试配置"));
        if (
          !await askConfirm(
            tr(
              "使用当前场景配置重新执行真实测试？请确认前置条件和数据策略已满足。",
            ),
            tr("确认执行"),
          )
        )
          return;
        result = await request<Run>("/runs?data_prepared=true", token, {
          method: "POST",
          headers: { "Idempotency-Key": key.current },
          body: JSON.stringify(scenario.data.spec),
        });
      }
      key.current = null;
      projects.bind("run",result.id,owner);
      setRunChoice(result.id);
      setImageIndex(null);
      setSelectedStep(null);
      setTab("evidence");
      task.reload();
      setMessage(tr("已提交实际执行；本次固定回放不调用模型。"));
    } catch (e) {
      setMessage(String(e));
    } finally {
      setBusy(false);
    }
  }
  function inspect(index: number) {
    setSelectedStep(index);
    setImageIndex(null);
    setTab("evidence");
    setConsoleOpen(true);
    setPanelTab("logs");
    setTimeout(
      () =>
        document
          .getElementById(`workspace-step-${index}`)
          ?.scrollIntoView({ block: "nearest", behavior: "smooth" }),
      100,
    );
  }
  function defect() {
    const content = tr(
      "# 缺陷草稿：{0}\n\n状态：待人工复核，尚未发送到外部系统\n\n## 运行证据\n运行：{1}\n场景：{2}\n执行状态：{3}\n有效性：{4}\n结果：{5}\n\n## 观察到的问题\n{6}\n\n## 失败检查\n{7}\n\n## 固定步骤\n{8}\n\n## 截图证据与哈希\n{9}\n\n## 待确认\n业务缺陷、页面变化、环境或数据问题仍需复核；此草稿不代表已确认根因。",
      [
        title,
        runId,
        run?.scenario_id,
        run?.execution_status,
        run?.validity,
        run?.outcome,
        run?.reasons.join("\n") ?? "",
        JSON.stringify(
          report.data?.checks?.filter((c) => !c.passed),
          null,
          2,
        ),
        JSON.stringify(scenario.data?.spec?.steps ?? plan?.cases, null, 2),
        shots.map((a) => `${a.path} · SHA256 ${a.sha256}`).join("\n"),
      ],
    );
    setDraft(content);
    download(`defect-${runId}.md`, content);
  }
  function repair() {
    setDraft(
      tr(
        "排查建议草稿（基于规则与执行证据，非模型归因）\n\n观察：{0}\n定位：步骤 {1}\n证据：{2}\n\n建议：核对目标版本、元素定位、加载状态及测试数据；确认业务预期是否仍符合来源需求。\n修复边界：只提出定位或等待策略修改，不自动修改断言或验收标准；修改后作为新版本确认与执行。",
        [
          run?.reasons.join("；") ?? tr("尚无判定"),
          firstFailure ?? tr("未知"),
          JSON.stringify(details, null, 2),
        ],
      ),
    );
  }
  async function diagnose() {
    if (!runId || diagnosing) return;
    setDiagnosing(true);
    setDiagnosis(null);
    try {
      const result = await request<Diagnosis>(
        `/ai/runs/${encodeURIComponent(runId)}/diagnose`,
        token,
        {
          method: "POST",
          body: JSON.stringify({ language: locale === "en-US" ? "en" : "zh" }),
        },
      );
      setDiagnosis({ runId, result });
    } catch (error) {
      setDiagnosis({
        runId,
        error: error instanceof Error ? error.message : String(error),
      });
    } finally {
      setDiagnosing(false);
    }
  }
  const currentDiagnosis = diagnosis?.runId === runId ? diagnosis : null;
  const failedWait =
    run?.execution_status === "ERROR"
      ? steps.find((step) => !step.passed && step.action === "wait_for")
      : undefined;
  const repairPreview =
    locatorPreview?.runId === runId && locatorPreview?.testId === locator
      ? locatorPreview.diff
      : null;
  async function reviseLocator(approve: boolean) {
    if (!runId || !failedWait || repairing || (approve && !repairPreview))
      return;
    setRepairing(true);
    setMessage("");
    try {
      const path = "/ai/runs/" + encodeURIComponent(runId) + "/locator-repair/";
      const input = { step: failedWait.index, test_id: locator };
      if (approve && repairPreview) {
        const candidate = await request<Run>(path + "approve", token, {
          method: "POST",
          body: JSON.stringify({ ...input, digest: repairPreview.digest }),
        });
        setLocatorPreview(null);
        setLocator("");
        router.push("/workspace?run=" + encodeURIComponent(candidate.id));
        setMessage(tr("已提交新版本验证，请查看候选运行结果。"));
      } else {
        const diff = await request<LocatorPreview>(path + "preview", token, {
          method: "POST",
          body: JSON.stringify(input),
        });
        setLocatorPreview({ runId, testId: locator, diff });
      }
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error));
    } finally {
      setRepairing(false);
    }
  }
  function continueTask() {
    sessionStorage.setItem(
      `testos.intent:${session?.tenant_id}:${session?.principal_id}`,
      JSON.stringify({
        goal: followup || tr("分析运行 {0} 的失败原因", [runId]),
        requirements: tr(
          "原始目标：{0}\n原始需求：{1}\n已有运行记录：{2}。请先核对原始验收标准，不得为了通过降低断言。",
          [
            task.data?.data.request.goal ?? title,
            task.data?.data.request.requirements ?? tr("请补充验收依据"),
            runId ?? tr("无"),
          ],
        ),
      }),
    );
    router.push("/ai-tests");
  }
  const regressionLink =
    run?.execution_status === "COMPLETED" &&
    run.outcome === "FAIL" &&
    run.validity === "VALID" &&
    canExecute
      ? `/regressions?source_run=${encodeURIComponent(run.id)}&step=${selectedCheck?.passed === false ? selectedCheck.index : (report.data?.checks.find((check) => !check.passed)?.index ?? "")}#save-regression`
      : null;
  const actualStatus = run
    ? `${run.execution_status} · ${run.outcome}`
    : (task.data?.status ?? tr("等待任务"));
  return (
    <Workbench
      sizes={sizes}
      resize={resizePane}
      tree={!focus && tree}
      assistant={!focus && assistant}
      events={!focus && consoleOpen}
      failed={!!failed}
      close={() => setAssistant(false)}
      header={
        <RunHeader
          title={title}
          task={!!taskId}
          meta={
            <>
              {task.data?.data.plan_hash
                ? tr("固定计划 {0}", [task.data.data.plan_hash.slice(0, 10)])
                : run?.config_hash
                  ? tr("配置 {0}", [run.config_hash.slice(0, 10)])
                  : tr("尚未确认执行")}{" "}
              ·{" "}
              <span
                className={`os-pill ${failed ? "danger" : run?.outcome === "PASS" ? "success" : ""}`}
              >
                {actualStatus}
              </span>
            </>
          }
          actions={
            <div className="ws-tools">
              <button
                title={tr("任务目录")}
                aria-label={tr("切换任务目录")}
                aria-pressed={tree && !focus}
                onClick={() => {
                  setFocus(false);
                  setTree((v) => !v);
                }}
              >
                <PanelLeft size={17} />
              </button>
              <button
                title={tr("上下文助手")}
                aria-label={tr("切换上下文助手")}
                aria-pressed={assistant && !focus}
                onClick={() => {
                  setFocus(false);
                  setAssistant((v) => !v);
                }}
              >
                <PanelRight size={17} />
              </button>
              {failed && (!assistant || focus) ? (
                <button
                  type="button"
                  className="button button-secondary"
                  onClick={() => {
                    setFocus(false);
                    setAssistant(true);
                  }}
                >
                  <Sparkles size={16} />
                  {tr("AI 诊断")}
                </button>
              ) : null}
              <button
                title={tr("运行事件")}
                aria-label={tr("切换运行事件")}
                aria-pressed={consoleOpen && !focus}
                onClick={() => {
                  setFocus(false);
                  setConsoleOpen((v) => !v);
                }}
              >
                <Terminal size={17} />
              </button>
              <button
                title={tr("专注模式 Shift F")}
                aria-label={tr("切换专注模式")}
                aria-pressed={focus}
                onClick={() => setFocus((v) => !v)}
              >
                <Focus size={17} />
              </button>
              {canExecute ? (
                <button
                  className="button button-primary"
                  disabled={
                    busy ||
                    (taskId
                      ? task.data?.status !== "READY" || !accept || !dataAccept
                      : !scenario.data?.spec)
                  }
                  onClick={() => void execute()}
                >
                  <Play size={14} />
                  {runId ? tr("再次回放") : tr("确认并执行")}
                </button>
              ) : null}
            </div>
          }
        />
      }
      message={
        <>
          {" "}
          {message ? (
            <div className="ws-message" role="status">
              {message}
              <button
                aria-label={tr("关闭消息")}
                onClick={() => setMessage("")}
              >
                <X size={14} />
              </button>
            </div>
          ) : null}
        </>
      }
      sidebar={
        <aside className="ws-tree">
          <div className="ws-panel-heading">
            <Layers size={16} />
            {tr("工作空间")}
            <button
              aria-label={tr("收起任务目录")}
              onClick={() => setTree(false)}
            >
              <X size={14} />
            </button>
          </div>
          <Link className="ws-tree-new" href="/ai-tests">
            {tr("＋ 新建 AI 任务")}
          </Link>
          <p className="os-eyebrow">{tr("测试任务")}</p>
          {allTasks.data.slice(0, 15).map((t) => (
            <Link
              className={t.id === taskId ? "selected" : ""}
              key={t.id}
              href={`/workspace?task=${t.id}`}
            >
              <FileText size={14} />
              <span>{t.data.plan?.title ?? t.data.request.goal}</span>
            </Link>
          ))}
          <p className="os-eyebrow">{tr("测试资产")}</p>
          <Link href="/test-design">{tr("需求、用例与数据")}</Link>
          <Link href="/runs">{tr("证据与运行记录")}</Link>
          <Link href="/drivers">{tr("测试工具")}</Link>
          {task.data?.data.runs.length ? (
            <>
              <p className="os-eyebrow">{tr("本任务的执行")}</p>
              {[...task.data.data.runs].reverse().map((r, i) => (
                <button
                  className={runId === r.id ? "selected" : ""}
                  key={r.id}
                  onClick={() => {
                    setRunChoice(r.id);
                    setImageIndex(null);
                    setSelectedStep(null);
                  }}
                >
                  {i === 0 ? tr("最近执行") : tr("历史执行")} ·{" "}
                  {r.id.slice(0, 8)}
                </button>
              ))}
            </>
          ) : null}
        </aside>
      }
      tab={tab}
      change={setTab}
      shortcut={
        <Link href="/ai-tests" title={tr("新建测试任务")}>
          ＋
        </Link>
      }
      advice={
        <>
          <p>
            {failed
              ? tr("以下为执行记录与规则提示，尚未经过模型归因。")
              : tr(
                  "这里聚焦待确认事项和下一步操作；完整检查结果位于主工作区。",
                )}
          </p>
          {failed ? (
            <>
              <div className="ws-assistant-card">
                <strong>{tr("已观察到")}</strong>
                <p>{run?.reasons.join("；")}</p>
                {firstFailure !== null ? (
                  <button onClick={() => inspect(firstFailure)}>
                    {tr("查看步骤")}
                    {firstFailure}
                    {tr("的现场")}
                  </button>
                ) : null}
              </div>
              <div className="ws-assistant-card">
                <strong>{tr("尚待验证")}</strong>
                <p>
                  {tr(
                    "可能与业务行为、定位或加载变化、环境和数据有关。当前证据不足以自动确认根因。",
                  )}
                </p>
              </div>
              <button
                className="button button-secondary"
                onClick={() => void diagnose()}
                disabled={diagnosing}
              >
                {tr(diagnosing ? "正在诊断" : "AI 诊断")}
              </button>
              {currentDiagnosis?.error ? (
                <p role="alert">{currentDiagnosis.error}</p>
              ) : null}
              {currentDiagnosis?.result ? (
                <Diagnosis
                  model={currentDiagnosis.result.model}
                  gaps={currentDiagnosis.result.diagnosis.gaps}
                  next={currentDiagnosis.result.diagnosis.next_checks}
                  findings={currentDiagnosis.result.diagnosis.findings.map(
                    (finding) => ({
                      ...finding,
                      evidence: finding.evidence_ids.map((id) => {
                        const item = currentDiagnosis.result!.evidence[id];
                        const step = item?.index ?? item?.step;
                        if (id.startsWith("artifact-") && step !== undefined) {
                          const shotIndex = Number(
                            id.slice("artifact-".length),
                          );
                          return (
                            <button
                              key={id}
                              onClick={() => {
                                setSelectedStep(step);
                                setImageIndex(shotIndex);
                                setTab("evidence");
                              }}
                            >
                              {tr("步骤 {0} 截图", [step])}
                            </button>
                          );
                        }
                        return step !== undefined ? (
                          <button key={id} onClick={() => inspect(step)}>
                            {id}
                          </button>
                        ) : (
                          <small key={id}>
                            {item?.name
                              ? `${item.name} = ${item.value}`
                              : id}{" "}
                          </small>
                        );
                      }),
                    }),
                  )}
                />
              ) : null}{" "}
              {canExecute && failedWait ? (
                <div className="ws-assistant-card">
                  <strong>{tr("等待步骤定位修订")}</strong>
                  <form
                    onSubmit={(event) => {
                      event.preventDefault();
                      void reviseLocator(false);
                    }}
                  >
                    <div className="form-field">
                      <label htmlFor="repair-test-id">data-testid</label>
                      <input
                        id="repair-test-id"
                        value={locator}
                        onChange={(event) => setLocator(event.target.value)}
                        pattern="[A-Za-z0-9_\-]{1,100}"
                        required
                      />
                    </div>
                    <button
                      className="button button-secondary"
                      disabled={repairing}
                    >
                      {tr("预览修订差异")}
                    </button>
                  </form>
                  {repairPreview ? (
                    <>
                      <small>
                        {tr("步骤")} {repairPreview.step} ·{" "}
                        {repairPreview.source_version.slice(0, 10)}
                      </small>
                      <pre>
                        {JSON.stringify(
                          {
                            before: repairPreview.before,
                            after: repairPreview.after,
                          },
                          null,
                          2,
                        )}
                      </pre>
                      <button
                        className="button button-primary"
                        disabled={repairing}
                        onClick={() => void reviseLocator(true)}
                      >
                        {tr("批准并验证新版本")}
                      </button>
                    </>
                  ) : null}
                </div>
              ) : null}
              <button className="button button-secondary" onClick={repair}>
                {tr("起草排查 / 修复建议")}
              </button>
              <button className="button button-primary" onClick={defect}>
                {tr("生成缺陷草稿")}
              </button>
              <small>
                {tr("草稿保存在本地，不自动改断言或向外部系统提单。")}
              </small>
            </>
          ) : plan?.questions.length ? (
            <div className="ws-assistant-card">
              <strong>{tr("先补齐关键事实")}</strong>
              <p>
                {tr("计划有")}
                {plan.questions.length}
                {tr("个待补充问题。")}
              </p>
              <button onClick={continueTask}>{tr("补充需求")}</button>
            </div>
          ) : (
            <div className="ws-assistant-card">
              <strong>
                {runId ? tr("继续复盘与回放") : tr("审查计划后执行")}
              </strong>
              <p>
                {runId
                  ? tr(
                      "查看未覆盖内容，必要时提交新的规划目标。固定回放不会再次调用模型。",
                    )
                  : tr(
                      "核对验收来源、数据影响与执行时限；系统会保留确认记录。",
                    )}
              </p>
              <button onClick={() => setTab("plan")}>
                {tr("查看计划与范围")}
              </button>
            </div>
          )}
          {draft ? (
            <details className="ws-case" open>
              <summary>{tr("本地草稿")}</summary>
              <pre>{draft}</pre>
              <button
                className="button button-secondary"
                onClick={() => download(`triage-${runId ?? "task"}.md`, draft)}
              >
                {tr("下载草稿")}
              </button>
            </details>
          ) : null}
        </>
      }
      followup={
        <form
          className="ws-followup"
          onSubmit={(e) => {
            e.preventDefault();
            continueTask();
          }}
        >
          <textarea
            aria-label={tr("继续描述测试目标")}
            value={followup}
            onChange={(e) => setFollowup(e.target.value)}
            placeholder={tr("继续描述目标，转到新计划审查…")}
            maxLength={4000}
          />
          <button
            aria-label={tr("创建后续测试目标")}
            disabled={!followup.trim()}
          >
            <ArrowRight size={17} />
          </button>
        </form>
      }
      log={
        <section className="ws-console">
          <div className="ws-console-tabs">
            {[
              { id: "events", label: tr("运行事件") },
              { id: "logs", label: tr("步骤记录") },
              { id: "data", label: tr("数据租约") },
              { id: "resources", label: tr("执行资源") },
            ].map((t) => (
              <button
                className={panelTab === t.id ? "active" : ""}
                key={t.id}
                onClick={() => setPanelTab(t.id)}
              >
                {t.label}
              </button>
            ))}
            <button
              aria-label={tr("收起运行事件")}
              onClick={() => setConsoleOpen(false)}
            >
              <ChevronDown size={16} />
            </button>
          </div>
          <div className="ws-console-content">
            {panelTab === "events" ? (
              <>
                {task.data?.data.events.map((e, i) => (
                  <div className="ws-event" key={i}>
                    <time>{formatTime(e.at)}</time>
                    <span>{e.message}</span>
                  </div>
                ))}
                {run ? (
                  <div className="ws-event">
                    <time>{formatTime(run.finished_at ?? run.started_at)}</time>
                    <span>
                      {tr("执行状态：")}
                      {run.execution_status} · {run.outcome}
                    </span>
                  </div>
                ) : (
                  <p>{tr("尚未开始执行。")}</p>
                )}
              </>
            ) : panelTab === "logs" ? (
              steps.length ? (
                steps.map((s) => (
                  <button
                    id={`workspace-step-${s.index}`}
                    key={s.index}
                    className={`ws-step-log ${s.passed ? "" : "failed"} ${selectedStep === s.index ? "selected" : ""}`}
                    onClick={() => {
                      setSelectedStep(s.index);
                      setImageIndex(null);
                      setTab("evidence");
                    }}
                  >
                    <span>
                      {tr("步骤")}
                      {s.index}
                    </span>
                    <strong>{s.action}</strong>
                    <span>
                      {s.message ||
                        (s.passed ? tr("执行完成") : tr("检查未通过"))}
                    </span>
                    <small>{s.passed ? tr("完成") : tr("失败")}</small>
                  </button>
                ))
              ) : (
                <p>{tr("尚无步骤记录；不生成模拟日志。")}</p>
              )
            ) : panelTab === "data" ? (
              <pre>
                {JSON.stringify(
                  report.data?.data_lease ?? tr("无隔离数据租约"),
                  null,
                  2,
                )}
              </pre>
            ) : (
              <pre>
                {JSON.stringify(
                  run?.execution_binding ?? tr("提交运行后冻结实际执行资源"),
                  null,
                  2,
                )}
              </pre>
            )}
          </div>
        </section>
      }
    >
      {task.error ? (
        <ErrorState message={task.error} retry={task.reload} />
      ) : null}
      {report.error ? (
        <ErrorState message={report.error} retry={report.reload} />
      ) : null}{" "}
      {tab === "plan" ? (
        <>
          {task.loading ? (
            <Loading />
          ) : plan ? (
            <>
              <div className="ws-section-head">
                <h2>{plan.title}</h2>
                <span>{tr("人工确认后执行")}</span>
              </div>
              <p>{plan.summary}</p>
              {plan.questions.length ? (
                <div className="ws-warning">
                  <TriangleAlert size={18} />
                  <div>
                    <strong>{tr("需要补充信息，不能执行")}</strong>
                    <ul>
                      {plan.questions.map((q) => (
                        <li key={q}>{q}</li>
                      ))}
                    </ul>
                    <button
                      className="button button-secondary"
                      onClick={continueTask}
                    >
                      {tr("补充需求并重新规划")}
                    </button>
                  </div>
                </div>
              ) : null}
              <h3>{tr("验收来源")}</h3>
              {plan.requirements.map((r) => (
                <div className="ws-source" key={r.id}>
                  <strong>{r.title}</strong>
                  <blockquote>{r.source_quote}</blockquote>
                  <p>
                    {tr("验收：")}
                    {r.expected_result}
                  </p>
                </div>
              ))}
              <h3>{tr("固定步骤")}</h3>
              {plan.cases.map((c) => (
                <details className="ws-case" key={c.id}>
                  <summary>
                    {c.title}
                    <span>
                      {c.steps.length}
                      {tr("步 ·")}
                      {c.requirement_id}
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
              <div className="ws-source">
                <strong>{tr("数据与执行范围")}</strong>
                <p>
                  {task.data?.data.request.data_mode === "isolated_reference"
                    ? tr("本次运行独立准备数据，结束后清理并验证。")
                    : tr("仅页面访问与断言，不执行输入、点击或提交。")}
                </p>
                <p>{plan.data_effects}</p>
                <small>
                  {tr("时限")}
                  {task.data?.data.request.timeout_seconds}
                  {tr("秒 · 固定回放模型调用 0 次")}
                </small>
              </div>
              {plan.limitations.length ? (
                <details className="ws-case">
                  <summary>{tr("未覆盖与限制")}</summary>
                  <ul>
                    {plan.limitations.map((l) => (
                      <li key={l}>{l}</li>
                    ))}
                  </ul>
                </details>
              ) : null}
              {task.data?.status === "READY" && canExecute ? (
                <div className="ws-approval">
                  <label>
                    <input
                      type="checkbox"
                      checked={accept}
                      onChange={(e) => setAccept(e.target.checked)}
                    />
                    {tr("已核对来源、验收标准和固定步骤")}
                  </label>
                  <label>
                    <input
                      type="checkbox"
                      checked={dataAccept}
                      onChange={(e) => setDataAccept(e.target.checked)}
                    />
                    {tr("确认执行范围、时限和数据处理方案")}
                  </label>
                  <button
                    className="button button-primary"
                    disabled={busy || !accept || !dataAccept}
                    onClick={() => void execute()}
                  >
                    <Play size={14} />
                    {runId ? tr("再次执行固定测试") : tr("确认计划并执行")}
                  </button>
                </div>
              ) : null}
            </>
          ) : task.data?.status === "ERROR" ? (
            <div className="ws-warning">
              <TriangleAlert size={20} />
              <div>
                <h2>{tr("规划失败")}</h2>
                <p>{task.data.data.error}</p>
                <button
                  className="button button-secondary"
                  onClick={continueTask}
                >
                  {tr("补充信息后新建计划")}
                </button>
              </div>
            </div>
          ) : task.data ? (
            <Loading label={tr("等待真实规划结果，尚未执行测试")} />
          ) : scenario.data?.spec ? (
            <>
              <h2>{tr("固定场景配置")}</h2>
              <pre>{JSON.stringify(scenario.data.spec, null, 2)}</pre>
            </>
          ) : (
            <div className="ws-empty">
              <FileText size={30} />
              <h2>{tr("选择一个测试任务")}</h2>
              <Link href="/ai-tests">{tr("创建新任务")}</Link>
            </div>
          )}
        </>
      ) : null}
      {tab === "evidence" ? (
        <>
          <Evidence key={runId||"idle"}
            description={tr(
              "运行时随步骤采集执行画面，完成后切换为证据截图；此处不会操作被测网站。",
            )}
            focus={focus}
            failure={
              failed
                ? {
                    title:
                      run?.execution_status === "ERROR"
                        ? tr("执行异常，结果无法作为通过依据")
                        : tr("发现失败检查"),
                    reason: run?.reasons.join("；"),
                    action: (
                      <>
                        <button
                          onClick={() =>
                            firstFailure !== null && inspect(firstFailure)
                          }
                          disabled={firstFailure === null}
                        >
                          {tr("定位失败步骤")}
                          <ArrowRight size={14} />
                        </button>
                        {regressionLink && (
                          <Link
                            className="button button-secondary"
                            href={regressionLink}
                          >
                            {tr("保存为缺陷回归")}
                          </Link>
                        )}
                      </>
                    ),
                  }
                : undefined
            }
            rows={lines} active={focused} onPick={index=>{setSelectedStep(index);setImageIndex(null)}}
            tools={<button className="button button-secondary" onClick={()=>setAssistant(true)}>{tr("打开诊断助手")}</button>}
            viewer={focused!==undefined&&focused<0?<div className="ev-code"><pre>{JSON.stringify(lines.find(r=>r.id===focused)?.raw,null,2)}</pre></div>:
            !shots.length && !liveUrl && report.data?.observations &&
              Object.keys(report.data.observations.metrics ?? {}).length > 0 ?
             <div className="ev-code">{Object.entries(report.data.observations.metrics??{}).map(([key,value])=><p key={key}>{key} · {value}</p>)}</div>:<>
            <div className="ws-browser-chrome">
              <span>● ● ●</span>
              <span>
                {task.data?.data.request.target_url ??
                  scenario.data?.spec?.target_url ??
                  tr("等待执行目标")}
              </span>
              <span>
                {liveUrl
                  ? tr("采集更新中")
                  : shot
                    ? tr("证据截图")
                    : tr("等待采集")}
              </span>
            </div>
            <div className="ws-browser-stage">
              {liveUrl ? (
                <div className="ws-evidence-image">
                  <img src={liveUrl} alt={tr("当前运行的步骤采集画面")} />
                </div>
              ) : imageError ? (
                <ErrorState message={imageError} />
              ) : imageUrl ? (
                <div className="ws-evidence-image">
                  <img
                    src={imageUrl}
                    alt={tr("实际执行截图 {0}", [
                      shot?.path.split(/[\\/]/).at(-1),
                    ])}
                    onLoad={(e) =>
                      setNatural({
                        width: e.currentTarget.naturalWidth,
                        height: e.currentTarget.naturalHeight,
                      })
                    }
                  />
                  {region && preferred && imageIndex === null ? (
                    <div
                      className="ws-error-region"
                      aria-label={tr("失败元素位置")}
                      style={{
                        left: `${(region.x / natural.width) * 100}%`,
                        top: `${(region.y / natural.height) * 100}%`,
                        width: `${(region.width / natural.width) * 100}%`,
                        height: `${(region.height / natural.height) * 100}%`,
                      }}
                    />
                  ) : null}
                </div>
              ) : (
                <div className="ws-empty">
                  <ImageIcon size={32} />
                  <h3>
                    {run?.execution_status === "RUNNING"
                      ? tr("测试正在实际执行")
                      : tr("尚未采集到截图")}
                  </h3>
                  <p>
                    {run?.execution_status === "RUNNING"
                      ? tr("正在等待第一帧实际画面；可在下方查看执行状态。")
                      : tr("这里会展示真实证据，不使用示例画面。")}
                  </p>
                </div>
              )}
            </div>
            {liveUrl ? (
              <p className="ws-muted">
                {tr("最近采集：")}
                {liveTime ? formatTime(liveTime) : tr("刚刚")}
                {tr("· 步骤截图，非视频流")}
              </p>
            ) : null}
            {shots.length ? (
              <div className="ws-shot-picker">
                {shots.map((s, i) => (
                  <button
                    key={s.index}
                    className={s.index === shot?.index ? "selected" : ""}
                    onClick={() => setImageIndex(s.index)}
                  >
                    <ImageIcon size={14} />
                    {s.path.includes("failure-")
                      ? tr("失败现场")
                      : tr("画面 {0}", [i + 1])}
                    <small>{s.path.split(/[\\/]/).at(-1)}</small>
                  </button>
                ))}
              </div>
            ) : null}
            </>}
          />
        </>
      ) : null}
      {tab === "report" ? (
        <>
          {report.loading ? (
            <Loading />
          ) : run ? (
            <>
              <RunReport
                action={
                  <Link href={`/runs/${run.id}`}>
                    {tr("完整报告")}
                    <ArrowRight size={14} />
                  </Link>
                }
                states={[
                  run.execution_status,
                  run.validity,
                  run.outcome,
                  run.release_decision,
                ]}
                id={run.id} title={title} rows={lines} inspect={index=>{if(index>=0)inspect(index);else {setSelectedStep(index);setImageIndex(null);setTab("evidence")}}}
                gaps={report.data?.traceability?report.data.traceability.results.filter(r=>r.validity!=="VALID"||r.outcome==="NOT_ASSESSED").map(r=>r.case_id+" · "+r.validity+" · "+r.outcome):[tr("本次未关联需求用例，不能据此宣称需求覆盖。")]}
                analysis={currentDiagnosis?.result?.diagnosis.findings.map(f=>[f.observation,f.hypothesis?tr("可能原因")+" · "+f.hypothesis:"",f.evidence_ids.join(", ")].filter(Boolean).join(" · "))}
                advice={<button className="button button-secondary" onClick={()=>setAssistant(true)}>{tr("打开诊断助手")}</button>}
                fields={[
                  [tr("场景"),run.scenario_id||"—"],
                  [
                    tr("开始 / 结束"),
                    formatTime(run.started_at) +
                      " / " +
                      formatTime(run.finished_at),
                  ],
                  [
                    tr("驱动与执行节点"),
                    run.execution_binding
                      ? `${run.execution_binding.driver_id}@${run.execution_binding.driver_version} · ${run.execution_binding.node_id}`
                      : tr("历史记录未冻结执行绑定"),
                  ],
                  [
                    tr("判定原因"),
                    run.reasons.join("；") || tr("尚未产生最终判定"),
                  ],
                ]}
                observations={report.data?.observations}
              >
<details><summary>{tr("数据生命周期")}</summary><pre>
                  {JSON.stringify(
                    report.data?.data_lease ??
                      report.data?.details?.data_lifecycle ??
                      tr("此运行未使用隔离数据提供者"),
                    null,
                    2,
                  )}
                </pre></details>
                <Link
                  className="button button-secondary"
                  href={
                    regressionLink ??
                    `/regressions?source_run=${run.id}#save-regression`
                  }
                >
                  {tr("保存为固定回归 / 缺陷回归")}
                </Link>
                <h3>{tr("需求追溯")}</h3>
                {report.data?.traceability ? (
                  <>
                    <p>
                      {report.data.traceability.snapshot.requirements.length}
                      {tr("项冻结需求 ·")}
                      {report.data.traceability.snapshot.cases.length}
                      {tr("个用例")}
                    </p>
                    <Link href="/test-design">{tr("查看需求覆盖")}</Link>
                  </>
                ) : (
                  <p>{tr("本次未关联需求用例，不能据此宣称需求覆盖。")}</p>
                )}
                <div className="ws-downloads">
                  <button
                    className="button button-secondary"
                    onClick={() =>
                      download(
                        `report-${run.id}.json`,
                        JSON.stringify(report.data, null, 2),
                        "application/json",
                      )
                    }
                  >
                    <Download size={14} />
                    {tr("导出报告")}
                  </button>
                  {scenario.data?.spec ? (
                    <button
                      className="button button-secondary"
                      onClick={() =>
                        download(
                          `replay-${run.id}.json`,
                          JSON.stringify(scenario.data?.spec, null, 2),
                          "application/json",
                        )
                      }
                    >
                      {tr("下载固定回放配置")}
                    </button>
                  ) : null}
                </div>
              </RunReport>
            </>
          ) : (
            <div className="ws-empty">
              <Activity size={30} />
              <p>{tr("确认计划并执行后，这里会展示真实运行报告。")}</p>
            </div>
          )}
        </>
      ) : null}
    </Workbench>
  );
}
export default function WorkspacePage() {
  useLocale();
  return (
    <Suspense fallback={<Loading />}>
      <Workspace />
    </Suspense>
  );
}
