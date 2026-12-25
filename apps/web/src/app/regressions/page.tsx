"use client";
import { PerformanceSeries } from "@testos/features/performance-series";
import {Records,SectionHeader} from "@testos/features/panels";
import { translate as tr, useLocale } from "@/lib/i18n";
import { ChangeImpact } from "./change-impact";
import Link from "next/link";
import { Suspense, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { GitCompareArrows, Play, ShieldCheck, Plus } from "lucide-react";
import { useAuth, hasRole } from "@/components/providers";
import { Badge, ErrorState, Loading, PageHeader } from "@/components/ui";
import { useData } from "@/lib/use-data";
import { API_URL, request } from "@/lib/api";
import type { RequirementData, Run, RunReport, Scenario, TestAsset } from "@/lib/types";
type Execution = {
    run_id: string;
    build_ref: string;
    commit_sha: string;
    baseline_run_id: string | null;
};
type Regression = {
    id: string;
    baseline_run_id: string | null;
    content: {
        title: string;
        description: string;
        kind: string;
        source_run_id: string;
        scenario: Record<string, unknown>;
        trace_snapshot: {
            requirements: TestAsset<RequirementData>[];
        };
    };
    executions?: Execution[];
};
type Comparison = {
    gate: string;
    comparable: boolean;
    warnings: string[];
    checks: {
        index: number;
        name: string;
        before: boolean | null;
        after: boolean | null;
        status: string;
        rules?: string[];
    }[];
    metrics: {
        name: string;
        before: number | null;
        after: number | null;
        delta: number | null;
        relative_change: number | null;
    }[];
    limitations: string[];
};
type ReleaseResult = { report: RunReport; comparison: Comparison };
function FailureScreenshot({ runId, index, token }: { runId: string; index: number; token?: string }) {
    const [url, setUrl] = useState("");
    const [unavailable, setUnavailable] = useState(false);
    useEffect(() => {
        if (!token) return;
        const controller = new AbortController();
        let imageUrl = "";
        fetch(`${API_URL}/runs/${encodeURIComponent(runId)}/artifacts/${index}`, {
            headers: { Authorization: `Bearer ${token}` }, signal: controller.signal
        }).then(response => {
            if (!response.ok) throw new Error();
            return response.blob();
        }).then(blob => {
            if (controller.signal.aborted) return;
            imageUrl = URL.createObjectURL(blob);
            setUrl(imageUrl);
        }).catch(() => { if (!controller.signal.aborted) setUnavailable(true); });
        return () => { controller.abort(); if (imageUrl) URL.revokeObjectURL(imageUrl); };
    }, [runId, index, token]);
    if (unavailable) return <p>{tr("截图无法读取，请打开原始证据。")}</p>;
    return url ? <img className="regression-screenshot" src={url} alt={tr("失败现场")} /> : <Loading />;
}

function RegressionPage() {
    useLocale();
    const { session } = useAuth();
    const params = useSearchParams();
    const canEdit = hasRole(session?.roles ?? [], ["owner", "admin", "operator"]);
    const runs = useData<Run[]>("/runs", [], 4000, true);
    const records = useData<Regression[]>("/regressions", [], 4000, true);
    const requirements = useData<TestAsset<RequirementData>[]>("/requirements", []);
    const [selected, setSelected] = useState("");
    const detail = useData<Regression | null>(selected ? `/regressions/${selected}` : null, null, 4000, true);
    const [source, setSource] = useState(params.get("source_run") ?? "");
    const report = useData<RunReport | null>(source ? `/runs/${source}/report` : null, null);
    const sourceScenario = useData<Scenario | null>(report.data?.run.scenario_id ? `/scenarios/${report.data.run.scenario_id}` : null, null);
    const [title, setTitle] = useState("");
    const [rule, setRule] = useState("");
    const [step, setStep] = useState("");
    const [kind, setKind] = useState("regression");
    const [sha, setSha] = useState("");
    const [build, setBuild] = useState("");
    const [confirm, setConfirm] = useState(false);
    const [baseline, setBaseline] = useState("");
    const [candidate, setCandidate] = useState("");
    const [releaseRun, setReleaseRun] = useState("");
    const release = useData<ReleaseResult | null>(selected && releaseRun
        ? `/regressions/${selected}/runs/${releaseRun}/result` : null, null, 3000, true);
    const releaseResult = release.data?.report.run.id === releaseRun ? release.data : null;
    const sourceReport = report.data?.run.id === source ? report.data : null;
    const failure = sourceReport?.checks.find(check => !check.passed && check.index === Number(params.get("step"))) ??
        sourceReport?.checks.find(check => !check.passed);
    const screenshot = sourceReport?.artifacts.findIndex(artifact => {
        const path = String(artifact.path ?? "").split(/[\\/]/).pop();
        const captured = String(failure?.details.screenshot_path ?? "").split(/[\\/]/).pop();
        return artifact.kind === "screenshot" && path === captured;
    }) ?? -1;

    const [comparison, setComparison] = useState<Comparison | null>(null);
    const [busy, setBusy] = useState(false);
    const [message, setMessage] = useState("");
    const createKey = useRef<string | null>(null);
    const executionKey = useRef<{
        signature: string;
        id: string;
    } | null>(null);
    useEffect(() => { if (!selected && records.data[0])
        setSelected(records.data[0].id); }, [records.data, selected]);
    useEffect(() => { setTitle(report.data?.run.scenario_id ?? ""); setKind(report.data?.run.outcome === "FAIL" ? "defect" : "regression"); setStep(String(Math.max(0, (failure?.index ?? 1) - 1))); createKey.current = null; }, [report.data?.run.id, failure?.index]);
    useEffect(() => { setBaseline(detail.data?.baseline_run_id ?? ""); setComparison(null); setConfirm(false); executionKey.current = null; }, [selected, detail.data?.baseline_run_id]);
    useEffect(() => { setReleaseRun(""); }, [selected]);
    const hasLinkedCases = Boolean(sourceReport?.traceability?.snapshot.cases.length);
    const isBrowser = sourceScenario.data?.spec?.kind === "browser";
    const criteria = requirements.data.filter(r => r.content.confirmed).flatMap(r => r.content.criteria.map(c => ({ key: JSON.stringify({ id: r.id, version: r.version, criterion_id: c.id }), label: `${r.content.title} · ${c.description}` })));
    async function create(e: React.FormEvent) { e.preventDefault(); setBusy(true); setMessage(""); createKey.current ??= crypto.randomUUID(); try {
        const result = await request<Regression>("/regressions", session?.access_token, { method: "POST", body: JSON.stringify({ request_id: createKey.current, source_run_id: source, title, kind, ...(rule ? { rule: JSON.parse(rule), step_index: Number(step) } : {}) }) });
        createKey.current = null;
        setSelected(result.id);
        records.reload();
        setMessage(tr("已保存固定回归，原始断言保留，业务规则已冻结。"));
    }
    catch (e) {
        setMessage(String(e));
    }
    finally {
        setBusy(false);
    } }
    async function execute() { setBusy(true); setMessage(""); const signature = JSON.stringify([selected,build,sha]); if (executionKey.current?.signature !== signature)
        executionKey.current = { signature, id: crypto.randomUUID() }; try {
        const result = await request<{
            run: Run;
        }>(`/regressions/${selected}/execute`, session?.access_token, { method: "POST", body: JSON.stringify({ request_id: executionKey.current.id, build_ref: build, commit_sha: sha, confirm_data_effects: confirm }) });
        executionKey.current = null;
        detail.reload();
        runs.reload();
        setCandidate(result.run.id);
        setReleaseRun(result.run.id);
        setMessage(tr("已提交真实回归执行；固定回放不调用模型。"));
    }
    catch (e) {
        setMessage(String(e));
    }
    finally {
        setBusy(false);
    } }
    async function setAsBaseline(runId = baseline) { setBusy(true); setMessage(""); try {
        await request(`/regressions/${selected}/baseline`, session?.access_token, { method: "PUT", body: JSON.stringify({ run_id: runId }) });
        detail.reload();
        records.reload();
        setMessage(tr("基线已更新，后续提交使用此基线，已有运行保持原基线。"));
    }
    catch (e) {
        setMessage(String(e));
    }
    finally {
        setBusy(false);
    } }
    async function compare() { setBusy(true); setMessage(""); try {
        setComparison(await request<Comparison>(`/comparisons?baseline_run_id=${encodeURIComponent(baseline)}&candidate_run_id=${encodeURIComponent(candidate)}`, session?.access_token));
    }
    catch (e) {
        setMessage(String(e));
    }
    finally {
        setBusy(false);
    } }
    return <><SectionHeader area="regression" title={tr("回归与版本对比")} description={tr("把已观察的缺陷沉淀为固定回归，关联业务规则，对比版本证据。")} actions={<Link className="button button-secondary" href="/integrations">{tr("CI 与 Agent 接入")}</Link>}/>{detail.data?.content.scenario.kind==="performance" && detail.data.baseline_run_id && detail.data.id===selected ?
    <PerformanceSeries key={selected+":"+detail.data.baseline_run_id}
      load={repository=>request("/regressions/"+encodeURIComponent(selected)+"/performance-comparison",session?.access_token,{method:"POST",body:JSON.stringify({repository,baseline_run_id:detail.data?.baseline_run_id})})}
      diagnose={(repository,language)=>request("/regressions/"+encodeURIComponent(selected)+"/diagnose-performance",session?.access_token,{method:"POST",body:JSON.stringify({repository,language,baseline_run_id:detail.data?.baseline_run_id})})}/>
    :<PerformanceSeries key="offline"/>}<ChangeImpact key={JSON.stringify([session?.tenant_id,session?.principal_id])} select={(id, head) => { setSelected(id); setSha(head); setBuild(""); setConfirm(false); setReleaseRun(""); document.getElementById("reg-selection")?.focus(); }}/>{message ? <p className="notice" role="status">{message}</p> : null}{records.error ? <ErrorState message={records.error}/> : null}<div className="quality-grid"><section className="card"><div className="card-header"><h2><ShieldCheck size={18}/>{tr("固定回归")}</h2></div><div className="card-body">{records.loading ? <Loading /> : records.data.length ? <><label htmlFor="reg-selection">{tr("选择回归")}</label><select id="reg-selection" value={selected} onChange={e => {setSelected(e.target.value);setConfirm(false);setSha("");setReleaseRun("");}}>{records.data.map(r => <option key={r.id} value={r.id}>{r.content.title}</option>)}</select>{detail.data ? <><p>{detail.data.content.description}</p><p><Badge>{detail.data.content.kind}</Badge> · <Link href={`/workspace?run=${detail.data.content.source_run_id}`}>{tr("原始运行证据")}</Link></p><h3>{tr("关联业务规则")}</h3>{detail.data.content.trace_snapshot.requirements.map(r => <p key={`${r.id}@${r.version}`}><strong>{r.content.title}</strong> · {r.id}@{r.version}</p>)}<details><summary>{tr("固定配置与数据影响")}</summary><pre>{JSON.stringify(detail.data.content.scenario, null, 2)}</pre></details><div className="form-field"><label htmlFor="reg-build">{tr("待验证版本标识")}</label><input id="reg-build" value={build} maxLength={256} onChange={e => {setBuild(e.target.value);setConfirm(false);}} placeholder={tr("例如：staging-2026.12.10")}/></div><div className="form-field"><label htmlFor="reg-sha">{tr("部署提交 SHA（可选）")}</label><input id="reg-sha" value={sha} maxLength={40} onChange={e => {setSha(e.target.value.trim().toLowerCase()); setConfirm(false);}}/></div><label className="quality-confirm"><input type="checkbox" checked={confirm} onChange={e => setConfirm(e.target.checked)}/>{tr("我已核对固定测试范围、前置条件与数据影响")}</label><button className="button button-primary" disabled={busy || !canEdit || !confirm || !build.trim() || (!!sha && !/^[0-9a-f]{40}$/.test(sha))} onClick={() => void execute()}><Play size={15}/>{tr("执行固定回归")}</button><section className="regression-release">
        <h3>{tr("发布检查")}</h3>
        <p>{detail.data.baseline_run_id
            ? <Link href={`/workspace?run=${detail.data.baseline_run_id}`}>{tr("查看当前基线")}</Link>
            : tr("修复后执行一次回归，再将通过的运行设为基线。")}</p>
        {release.error && <ErrorState message={release.error}/>}
        {releaseResult && <div>
            <p><Badge>{releaseResult.comparison.gate}</Badge> <Link href={`/workspace?run=${releaseRun}`}>{tr("查看候选运行证据")}</Link></p>
            {canEdit && releaseResult.report.run.execution_status === "COMPLETED"
                && releaseResult.report.run.validity === "VALID" && releaseResult.report.run.outcome === "PASS"
                && releaseResult.report.run.release_decision === "RELEASE" && releaseRun !== detail.data.baseline_run_id
                && <button className="button button-secondary" disabled={busy} onClick={() => void setAsBaseline(releaseRun)}>{tr("将本次通过的运行设为基线")}</button>}
            {releaseResult.comparison.checks.map(check => <p key={check.index}>
                {tr("步骤")} {check.index} · {check.name} · {check.status === "NOT_RUN" ? tr("未执行") : check.status}
                {check.rules?.map(rule => <span key={rule}> · {rule}</span>)}
            </p>)}
            {releaseResult.comparison.warnings.length > 0 && <pre>{releaseResult.comparison.warnings.join("\n")}</pre>}
        </div>}
        {detail.data.baseline_run_id && <Link className="button button-secondary" href={`/integrations?regression=${detail.data.id}`}>{tr("接入此回归的 CI")}</Link>}
    </section><h3>{tr("回归执行历史")}</h3>{detail.data.executions?.length ? detail.data.executions.map(e => <div className="quality-execution" key={e.run_id}><Link href={`/workspace?run=${e.run_id}`}>{e.build_ref} {e.commit_sha && <code title={e.commit_sha}>{e.commit_sha.slice(0,8)}</code>}</Link><span>{runs.data.find(r => r.id === e.run_id)?.outcome ?? tr("读取中")}</span><button className="button button-secondary" onClick={() => { setCandidate(e.run_id); setReleaseRun(e.run_id); }}>{tr("作为候选")}</button></div>) : <p>{tr("尚未执行。首次有效通过后，人工选定基线，再执行候选版本。")}</p>}</> : detail.error ? <ErrorState message={detail.error}/> : <Loading />}</> : <p>{tr("尚无固定回归。可从已完成的运行创建，保留实际断言并关联业务规则。")}</p>}</div></section><section className="card" id="save-regression"><div className="card-header"><h2><Plus size={18}/>{tr("从运行保存回归")}</h2></div><form className="card-body" onSubmit={e => void create(e)}><div className="form-field"><label htmlFor="reg-source">{tr("来源运行")}</label><select id="reg-source" value={source} required onChange={e => { setSource(e.target.value); createKey.current = null; }}><option value="">{tr("选择已完成的运行")}</option>{runs.data.filter(r => r.execution_status === "COMPLETED").map(r => <option key={r.id} value={r.id}>{r.scenario_id} · {r.outcome} · {r.id.slice(0, 8)}</option>)}</select></div><div className="form-field">{failure && <details className="regression-source" open>
        <summary>{tr("来源失败步骤 {0}", [failure.index])} · {failure.name}</summary>
        <pre>{JSON.stringify(sourceScenario.data?.spec && isBrowser
            ? (sourceScenario.data.spec.steps as { assertion?: unknown }[])?.[failure.index - 1]?.assertion ?? failure.details
            : failure.details, null, 2)}</pre>
        {screenshot >= 0 && <FailureScreenshot key={`${source}:${screenshot}`} runId={source} index={screenshot} token={session?.access_token}/>}
        <Link href={`/workspace?run=${source}`}>{tr("原始运行证据")}</Link>
    </details>}<label htmlFor="reg-title">{tr("回归名称")}</label><input id="reg-title" required value={title} maxLength={256} onChange={e => { setTitle(e.target.value); createKey.current = null; }}/></div><div className="form-field"><label htmlFor="reg-kind">{tr("来源类型")}</label><select id="reg-kind" value={kind} onChange={e => { setKind(e.target.value); createKey.current = null; }}><option value="regression">{tr("固定回归")}</option><option value="defect">{tr("历史缺陷回归")}</option></select></div><div className="form-field"><label htmlFor="reg-rule">{tr("关联已确认业务规则")}</label><select id="reg-rule" value={rule} onChange={e => { setRule(e.target.value); createKey.current = null; }}><option value="">{hasLinkedCases ? tr("保留原运行已关联的用例") : tr("请选择")}</option>{isBrowser && criteria.map(c => <option key={c.key} value={c.key}>{c.label}</option>)}</select></div>{rule ? <div className="form-field"><label htmlFor="reg-step">{tr("绑定原有断言")}</label><select id="reg-step" value={step} onChange={e => { setStep(e.target.value); createKey.current = null; }}>{((sourceScenario.data?.spec?.steps ?? []) as Record<string, unknown>[]).map((s, i) => s.type === "assert" ? <option key={i} value={i}>{i + 1} · {JSON.stringify(s.assertion)}</option> : null)}</select></div> : null}<p className="form-hint">{tr("缺陷必须来自实际失败记录；没有已确认规则时，请先在测试资产中补齐。保存不会执行测试，也不会修改原断言。")}</p><Link href="/test-design">{tr("管理业务规则")}</Link><button className="button button-primary" disabled={busy || !canEdit || !sourceReport || (!hasLinkedCases && (!rule || !isBrowser))}>{tr("保存固定回归")}</button></form></section></div><section className="card" style={{ marginTop: 24 }}><div className="card-header"><h2><GitCompareArrows size={18}/>{tr("版本证据对比")}</h2></div><div className="card-body"><div className="quality-compare-controls"><div className="form-field"><label htmlFor="comparison-baseline">{tr("基线运行")}</label><select id="comparison-baseline" value={baseline} onChange={e => setBaseline(e.target.value)}><option value="">{tr("选择基线")}</option>{runs.data.map(r => <option key={r.id} value={r.id}>{r.scenario_id} · {r.outcome} · {r.id.slice(0, 8)}</option>)}</select></div><div className="form-field"><label htmlFor="comparison-candidate">{tr("候选运行")}</label><select id="comparison-candidate" value={candidate} onChange={e => setCandidate(e.target.value)}><option value="">{tr("选择候选")}</option>{runs.data.map(r => <option key={r.id} value={r.id}>{r.scenario_id} · {r.outcome} · {r.id.slice(0, 8)}</option>)}</select></div><button className="button button-primary" disabled={busy || !baseline || !candidate || baseline === candidate} onClick={() => void compare()}>{tr("对比证据")}</button>{selected && canEdit ? <button className="button button-secondary" disabled={busy || !baseline} onClick={() => void setAsBaseline()}>{tr("设为此回归的基线")}</button> : null}</div>{comparison ? <><p><Badge tone={comparison.gate === "PASS" ? "success" : comparison.gate === "BLOCK" ? "danger" : "warning"}>{comparison.gate}</Badge> · {comparison.comparable ? tr("测试条件可比较") : tr("条件变化或证据不足，请复核")}</p>{comparison.warnings.length ? <pre>{comparison.warnings.join("\n")}</pre> : null}{comparison.checks.length ? <div><Records columns={[tr("检查"),tr("基线"),tr("候选"),tr("变化")]}>{comparison.checks.map(c => <tr key={c.index}><td>{c.index} · {c.name}</td><td>{c.before === null ? tr("未执行") : c.before ? tr("通过") : tr("失败")}</td><td>{c.after === null ? tr("未执行") : c.after ? tr("通过") : tr("失败")}</td><td>{c.status}</td></tr>)}</Records></div> : null}{comparison.metrics.length ? <div><Records columns={[tr("指标"),tr("基线"),tr("候选"),tr("差值")]}>{comparison.metrics.map(m => <tr key={m.name}><td>{m.name}</td><td>{m.before ?? "—"}</td><td>{m.after ?? "—"}</td><td>{m.delta === null ? "—" : m.delta.toFixed(3)}</td></tr>)}</Records></div> : null}<p className="form-hint">{tr("单次指标差值只作描述，不代表统计显著性。通过仅限本次关联且执行的检查，不代表整个产品无风险。")}</p></> : <p>{tr("选择同一固定测试的两个版本运行，比较检查变化与测量指标。")}</p>}</div></section></>;
}
export default function Page() { useLocale(); return <Suspense fallback={<Loading />}><RegressionPage /></Suspense>; }
