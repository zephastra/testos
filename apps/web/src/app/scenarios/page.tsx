"use client";
import { askConfirm } from "@testos/ui/decision";
import { translate as tr, useLocale } from "@/lib/i18n";
import Link from "next/link";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { hasRole, useAuth } from "@/components/providers";
import { PageHeader, ErrorState, Loading, EmptyState, Modal, formatTime } from "@/components/ui";
import { request } from "@/lib/api";
import { useData } from "@/lib/use-data";
import type { Scenario, Run, VersionRef, TestAsset, CaseData, DatasetData, DriverInfo } from "@/lib/types";
export default function ScenariosPage() {
    useLocale();
    const { session } = useAuth();
    const router = useRouter();
    const { data, loading, error, reload } = useData<Scenario[]>("/scenarios", []);
    const drivers = useData<DriverInfo[]>("/drivers", [], 5000);
    const [kind, setKind] = useState("performance");
    const ready = drivers.data.filter(d => d.manifest.kinds.includes(kind) && d.availability === "READY");
    const connected = ready.length > 0 && !drivers.error;
    const cases = useData<TestAsset<CaseData>[]>("/test-cases?latest=false", []);
    const datasets = useData<TestAsset<DatasetData>[]>("/datasets?latest=false", []);
    const [open, setOpen] = useState(false);
    const [operationCount, setOperationCount] = useState(0);
    const [busy, setBusy] = useState(false);
    const [actionError, setActionError] = useState<string | null>(null);
    const canCreate = hasRole(session?.roles ?? [], ["owner", "admin", "operator"]);
    async function create(event: React.FormEvent<HTMLFormElement>) {
        event.preventDefault();
        if (!connected) return;
        setBusy(true);
        setActionError(null);
        const f = new FormData(event.currentTarget);
        const duration = Number(f.get("duration"));
        const testCases = f.getAll("test_cases").map(value => { const [id, version] = String(value).split("@"); return { id, version: Number(version) }; });
        const spec = { test_cases: testCases, kind: "performance", id: String(f.get("id")), target: String(f.get("target")), environment: "local", authorization: String(f.get("authorization")), executor: String(f.get("executor")), target_url: String(f.get("url")), stages: [{ duration: "2s", target: Number(f.get("vus")) }, { duration: `${duration}s`, target: Number(f.get("vus")) }], measurement: { window: "steady_state", start_after_seconds: 2, steady_state_seconds: duration, min_samples: 10 }, slo: [{ metric: "http_req_duration", expression: `p(95)<${f.get("p95")}` }, { metric: "http_req_failed", expression: "rate<0.01" }] };
        const operations = Array.from({ length: kind === "performance" ? operationCount : 0 }, (_, index) => ({
            id: String(f.get(`operation-id-${index}`)),
            path: String(f.get(`operation-path-${index}`)),
            contains: String(f.get(`operation-contains-${index}`)),
        }));
        const sessionField = operationCount >= 2 ? String(f.get("session-field") ?? "").trim() : "";
        const performance = operations.length ? {
            ...spec,
            driver_options: { operations, ...(sessionField ? { session_field: sessionField } : {}) },
            measurement: { ...spec.measurement, min_samples: Number(f.get("min-samples")) },
            slo: [...spec.slo, { metric: "workflow_failed", expression: `rate<=${Number(f.get("workflow-failed")) / 100}` }],
        } : spec;
        const payload = kind === "browser" ? { kind: "browser", id: spec.id, target: spec.target, environment: spec.environment, authorization: spec.authorization, executor: spec.executor, target_url: spec.target_url, timeout_seconds: 60, steps: [{ type: "assert", assertion: { kind: "text_contains", locator: { strategy: "css", value: "body" }, text: String(f.get("expected")) } }, { type: "screenshot", name: "result" }] } : performance;
        try {
            await request("/scenarios", session?.access_token, { method: "POST", body: JSON.stringify(payload) });
            setOpen(false);
            setOperationCount(0);
            reload();
        }
        catch (e) {
            setActionError(e instanceof Error ? e.message : tr("创建失败"));
        }
        finally {
            setBusy(false);
        }
    }
    async function run(scenario: Scenario) {
        if (!scenario.spec)
            return;
        const refs = scenario.spec.test_cases ?? [];
        if (refs.length && (cases.error || datasets.error || cases.loading || datasets.loading)) {
            setActionError(tr("用例和数据尚未加载，请稍后重试。"));
            return;
        }
        const operations = scenario.spec.driver_options?.operations ?? [];
        if (operations.length) {
            const stageSummary = scenario.spec.stages?.map(stage => `${stage.duration} · ${stage.target} VU`).join("\n");
            const thresholds = scenario.spec.slo?.map(slo => `${slo.metric} ${slo.expression}`).join("\n");
            if (!await askConfirm([
                tr("确认操作、负载、验收阈值和数据影响"),
                scenario.spec.target_url,
                ...operations.map(operation => `${operation.id} · GET ${operation.path} · ${tr("成功时响应应包含")} ${operation.contains}`),
                scenario.spec.driver_options?.session_field && tr("会话一致性字段") + " · " + scenario.spec.driver_options.session_field,
                stageSummary,
                tr("最少请求样本") + " " + scenario.spec.measurement?.min_samples,
                thresholds, tr("确认这些 GET 操作适合重复执行"),
            ].filter(Boolean).join("\n"), tr("确认负载")))
                return;
        }
        const linked = cases.data.filter(c => refs.some(r => r.id === c.id && r.version === c.version));
        const preparation = linked.map(c => c.content.preconditions).filter(Boolean);
        const data = datasets.data.filter(d => linked.some(c => c.content.dataset?.id === d.id && c.content.dataset.version === d.version));
        preparation.push(...data.map(d => d.content.preparation).filter(Boolean));
        if (!await askConfirm(tr("运行场景 {0}？这会向 {1} 发送真实测试流量。{2}", [scenario.id, scenario.spec.target_url, preparation.length ? tr("\n请确认以下前置条件和数据准备已完成：\n") + preparation.join("\n") : ""]), tr("确认执行")))
            return;
        setBusy(true);
        setActionError(null);
        try {
            const run = await request<Run>("/runs?data_prepared=true", session?.access_token, { method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() }, body: JSON.stringify(scenario.spec) });
            router.push(`/runs/${run.id}`);
        }
        catch (e) {
            setActionError(e instanceof Error ? e.message : tr("启动失败"));
        }
        finally {
            setBusy(false);
        }
    }
    return <><PageHeader title={tr("测试场景")} description={tr("保存真实测试配置，并提交给执行器运行。")} actions={canCreate ? <button className="button button-primary" onClick={() => { setActionError(null); setOpen(true); }}>{tr("新建场景")}</button> : undefined}/>
  {error ? <ErrorState message={error} retry={reload}/> : null}{actionError ? <p className="error-state" role="alert">{actionError}</p> : null}
  {loading ? <Loading /> : data.length === 0 ? <div className="card"><EmptyState title={tr("暂无测试场景")} description={tr("点击新建场景，配置目标地址和验收阈值。")}/></div> : <div className="card table-wrap"><table><thead><tr><th>{tr("场景 ID")}</th><th>{tr("目标")}</th><th>{tr("创建时间")}</th><th>{tr("操作")}</th></tr></thead><tbody>{data.map(s => <tr key={s.id}><td>{s.id}</td><td>{s.spec?.target_url ?? "—"}<div className="cell-sub">{s.spec?.test_cases?.map(r => `${r.id}@${r.version}`).join("、") || tr("未关联用例")}</div></td><td>{formatTime(s.created_at)}</td><td><button className="button button-primary" disabled={busy || !s.spec} onClick={() => void run(s)}>{tr("运行测试")}</button></td></tr>)}</tbody></table></div>}
  <div className="notice" style={{ marginTop: 20 }}>{tr("当前已登记授权目标为本机参考应用。其他目标需要先登记授权，未授权的运行将被拒绝。")}</div>
  <Modal open={open} title={tr("新建测试场景")} onClose={() => setOpen(false)}><form onSubmit={create}><div className="modal-body">
  <div className="form-field"><label>{tr("测试类型")}</label><select value={kind} onChange={e => setKind(e.target.value)}><option value="performance">{tr("性能测试")}</option><option value="browser">{tr("浏览器功能测试")}</option></select></div>
  <div className="form-field"><label>{tr("执行驱动")}</label><select name="executor" key={kind} required disabled={!connected}>{ready.map(d => <option key={d.manifest.id} value={d.manifest.id} disabled={d.availability !== "READY"}>{d.manifest.name} · {d.availability}</option>)}</select>{drivers.error ? <p role="alert">{drivers.error}</p> : !connected && !drivers.loading ? <p role="alert">{tr("暂无可用驱动，请先连接执行节点，完成驱动自检并启用。")}</p> : null}
  <p className="form-hint"><Link href="/drivers">{tr("管理驱动")}</Link></p></div>
  <div className="form-field"><label>{tr("场景 ID")}</label><input name="id" required pattern="[a-z0-9][a-z0-9-]+" placeholder="my-first-test"/></div>
  <div className="form-field"><label>{tr("目标标识")}</label><input name="target" defaultValue="reference-target" required/></div>
  <div className="form-field"><label>{tr("目标 URL")}</label><input name="url" type="url" defaultValue="http://127.0.0.1:9001/work" required/></div>
  <div className="form-field"><label>{tr("授权引用")}</label><input name="authorization" defaultValue="local-reference-target" required/></div>
  {kind === "browser" ? <div className="form-field"><label>{tr("页面应包含的文本")}</label><input name="expected" defaultValue="processed" required/></div> : <>
  <div className="form-row"><div className="form-field"><label>{tr("测量时长（秒）")}</label><input name="duration" type="number" min="2" max="60" defaultValue="5" required/></div><div className="form-field"><label>{tr("虚拟用户数（VU）")}</label><input name="vus" type="number" min="1" max="10" defaultValue="1" required/></div></div>
  <div className="form-field"><label>{tr("关联用例版本（可多选）")}</label><select name="test_cases" multiple size={4}>{cases.data.map(c => <option key={`${c.id}@${c.version}`} value={`${c.id}@${c.version}`}>{c.content.title} · {c.id}@{c.version}</option>)}</select><p className="form-hint">{tr("关联检查会实际参与判定。同次运行的用例必须引用相同的数据版本。")}<Link href="/test-design">{tr("管理需求、用例与数据")}</Link></p></div>
  <div className="form-field"><label>{tr("p95 延迟上限（ms）")}</label><input name="p95" type="number" min="1" defaultValue="500" required/></div>
  <h3>{tr("只读业务操作")}</h3>
  {Array.from({ length: operationCount }, (_, index) => <div className="form-row" key={index}>
    <div className="form-field"><label htmlFor={`operation-id-${index}`}>{tr("操作名称")}</label><input id={`operation-id-${index}`} name={`operation-id-${index}`} pattern="[a-z][a-z0-9_\-]{0,31}" required/></div>
    <div className="form-field"><label htmlFor={`operation-path-${index}`}>{tr("目标内路径")}</label><input id={`operation-path-${index}`} name={`operation-path-${index}`} placeholder="/orders" maxLength={200} required/></div>
    <div className="form-field"><label htmlFor={`operation-contains-${index}`}>{tr("成功时响应应包含")}</label><input id={`operation-contains-${index}`} name={`operation-contains-${index}`} maxLength={120} required/></div>
  </div>)}
  {operationCount >= 2 && <div className="form-field">
    <label htmlFor="session-field">{tr("会话一致性字段")}</label>
    <input id="session-field" name="session-field" placeholder="customerId" pattern="[a-zA-Z][a-zA-Z0-9_]{0,63}" maxLength={64}/>
    <p className="form-hint">{tr("选填。每步 JSON 顶层字段必须与第一步一致，请勿使用密钥。")}</p>
  </div>}
  {operationCount > 0 ? <div className="form-row">
    <div className="form-field"><label htmlFor="min-samples">{tr("最少请求样本")}</label><input id="min-samples" name="min-samples" type="number" min="1" defaultValue="3" required/></div>
    <div className="form-field"><label htmlFor="workflow-failed">{tr("流程失败率上限（%）")}</label><input id="workflow-failed" name="workflow-failed" type="number" min="0" max="100" step="0.1" defaultValue="0" required/></div></div> : null}
  <button type="button" className="button button-secondary" disabled={operationCount === 8} onClick={() => setOperationCount(operationCount + 1)}>{tr("添加操作")}</button>
  {operationCount ? <button type="button" className="button button-secondary" onClick={() => setOperationCount(operationCount - 1)}>{tr("移除操作")}</button> : null}
  </>}
  {actionError ? <p role="alert">{actionError}</p> : null}</div><div className="modal-footer"><button type="button" className="button button-secondary" onClick={() => setOpen(false)}>{tr("取消")}</button><button className="button button-primary" disabled={busy || !connected}>{tr("保存场景")}</button></div></form></Modal></>;
}
