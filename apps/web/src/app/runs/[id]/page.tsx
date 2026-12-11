"use client";
import { translate as tr, useLocale } from "@/lib/i18n";
import Link from "next/link";
import { useState } from "react";
import { useAuth } from "@/components/providers";
import { request } from "@/lib/api";
import { useParams } from "next/navigation";
import { PageHeader, ErrorState, Loading, StatusBadge, formatTime } from "@/components/ui";
import { useData } from "@/lib/use-data";
import type { RunReport } from "@/lib/types";
export default function RunDetailPage() {
    useLocale();
    const { session } = useAuth();
    const [cleanupMessage, setCleanupMessage] = useState("");
    async function retryCleanup() { try {
        await request(`/ai/runs/${id}/retry-cleanup`, session?.access_token, { method: "POST" });
        setCleanupMessage(tr("已请求后台重试清理。历史测试结果保持原判定。"));
    }
    catch (e) {
        setCleanupMessage(String(e));
    } }
    const { id } = useParams<{
        id: string;
    }>();
    const { data: report, loading, error, reload } = useData<RunReport | null>(`/runs/${encodeURIComponent(id)}/report`, null, 3000);
    function exportReport() { if (!report)
        return; const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], { type: "application/json" })); const a = document.createElement("a"); a.href = url; a.download = `${id}-report.json`; a.click(); URL.revokeObjectURL(url); }
    if (loading)
        return <Loading />;
    if (error)
        return <ErrorState message={error} retry={reload}/>;
    if (!report)
        return <p>{tr("暂无报告。")}</p>;
    const trace = report.traceability;
    const run = report.run;
    const obs = report.observations;
    const metrics = obs?.metrics;
    const operations = Object.keys(metrics ?? {}).flatMap(key => {
        const id = /^operation_([a-z][a-z0-9_-]*)\.count$/.exec(key)?.[1];
        return id ? [id] : [];
    });
    const values = [[tr("p50 延迟"), metrics?.["http_req_duration.med"], "ms"], [tr("p95 延迟"), metrics?.["http_req_duration.p95"], "ms"], [tr("p99 延迟"), metrics?.["http_req_duration.p99"], "ms"], [tr("错误率"), metrics?.["http_req_failed.rate"] === undefined ? undefined : metrics["http_req_failed.rate"] * 100, "%"], [tr("吞吐"), obs?.achieved_rps, tr("次/秒")], [tr("请求数"), obs?.request_count, tr("次")]] as const;
    return <><Link href="/runs">{tr("返回运行记录")}</Link><PageHeader title={run.id} description={tr("场景 {0} · {1}", [run.scenario_id, run.environment])} actions={<><Link className="button button-secondary" href={`/workspace?run=${encodeURIComponent(run.id)}`}>{tr("打开工作区")}</Link><button className="button button-secondary" onClick={exportReport}>{tr("导出报告 JSON")}</button></>}/>
  <div className="notice">{[run.execution_status, run.validity, run.outcome, run.release_decision].map(s => <StatusBadge key={s} status={s}/>)}</div>
  {run.execution_binding ? <p className="notice">{tr("驱动")}{run.execution_binding.driver_id}@{run.execution_binding.driver_version}{tr("· 引擎")}{run.execution_binding.engine_version}{tr("· 节点")}{run.execution_binding.node_id}</p> : null}
  {report.checks?.length ? <section className="card"><div className="card-header"><h2>{tr("浏览器实际检查")}</h2></div><div className="card-body">{report.checks.map(c => <details key={c.index}><summary>{tr("步骤")}{c.index} · {c.name} · {c.passed ? tr("通过") : tr("失败")}</summary><pre>{JSON.stringify(c.details, null, 2)}</pre></details>)}</div></section> : null}
  {obs ? <section className="card"><div className="card-header"><h2>{tr("实际测量指标")}</h2></div>{obs ? <div className="card-body metrics">{values.map(([name, value, unit]) => <div key={name}><p>{name}</p><strong>{value == null ? "—" : Number(value).toFixed(2)} {unit}</strong></div>)}</div> : <p className="card-body">{tr("尚无测量数据。测试可能正在等待执行、执行中或已异常结束。")}</p>}</section> : null}

  {operations.length ? <section className="card">
    <div className="card-header"><h2>{tr("只读业务操作")}</h2></div>
    <div className="table-wrap"><table>
        <thead><tr>{["操作名称", "操作样本", "p95 延迟", "请求失败", "业务断言失败"].map(label => <th key={label}>{tr(label)}</th>)}</tr></thead>
        <tbody>{operations.map(id => {
            const prefix = `operation_${id}`;
            const latency = metrics?.[`${prefix}.p95`];
            return <tr key={id}><td>{id}</td><td>{metrics?.[`${prefix}.count`]}</td>
                <td>{latency === undefined ? "—" : `${latency.toFixed(2)} ms`}</td>
                <td>{metrics?.[`${prefix}.http_failed`] ?? "—"}</td>
                <td>{metrics?.[`${prefix}.assertion_failed`] ?? "—"}</td>
            </tr>;
        })}</tbody>
    </table></div>
  </section> : null}
  {report.details?.data_lifecycle ? <section className="card" style={{ marginTop: 20 }}><div className="card-header"><h2>{tr("测试数据隔离与清理")}</h2></div><div className="card-body"><pre style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{JSON.stringify(report.details.data_lifecycle, null, 2)}</pre><p className="form-hint">{tr("VERIFIED 表示清理后已实际验证命名空间不存在；清理失败会使本次运行无效。")}</p>{report.data_lease ? <p>{tr("当前维护状态：")}{report.data_lease.status}{tr("· 更新于")}{formatTime(report.data_lease.updated_at)}</p> : null}{report.data_lease && ["FAILED", "MANUAL_REQUIRED"].includes(report.data_lease.status) ? <button className="button button-secondary" onClick={() => void retryCleanup()}>{tr("请求重试清理")}</button> : null}{cleanupMessage ? <p role="status">{cleanupMessage}</p> : null}</div></section> : null}
  <section className="card" style={{ marginTop: 20 }}><div className="card-header"><h2>{tr("判定原因")}</h2></div><div className="card-body">{run.reasons.length ? <ul>{run.reasons.map(r => <li key={r}>{r}</li>)}</ul> : <p>{tr("尚无判定原因。")}</p>}<p>{tr("开始：")}{formatTime(run.started_at)}{tr("结束：")}{formatTime(run.finished_at)}</p></div></section>
  <section className="card" style={{ marginTop: 20 }}><div className="card-header"><h2>{tr("证据路径")}</h2></div><div className="card-body">{run.evidence_refs.length ? <ul>{run.evidence_refs.map(r => <li key={r}><code>{r}</code></li>)}</ul> : <p>{tr("尚无证据文件。")}</p>}</div></section>
  <section className="card" style={{ marginTop: 20 }}><div className="card-header"><h2>{tr("需求、用例与数据追溯")}</h2><Link href="/test-design">{tr("查看当前需求状态")}</Link></div><div className="card-body">{trace ? <>
    <p>{tr("以下为本次提交时冻结的版本，不随后续修订改变。")}</p>
    {trace.snapshot.requirements.map(r => <p key={`${r.id}@${r.version}`}>{r.content.title} · {r.id}@{r.version}{tr("· 来源")}{r.content.source_ref} / {r.content.source_version} · {r.content.confirmed ? tr("人工已确认") : tr("尚未确认")}</p>)}
    {trace.snapshot.cases.map(c => <details key={`${c.id}@${c.version}`}><summary>{c.content.title} · {c.id}@{c.version}</summary><p>{tr("前置条件：")}{c.content.preconditions || tr("未填写")}</p><ol>{c.content.steps.map((step, i) => <li key={i}>{step}</li>)}</ol><p>{tr("预期结果：")}{c.content.expected_result}</p><p>{tr("本次执行绑定的版本化检查；未执行的断言不会计为通过。")}</p></details>)}
    <h3>{tr("实际检查结果")}</h3>{trace.results.length ? <ul>{trace.results.map((r, i) => <li key={i}>{r.case_id}@{r.case_version} → {r.requirement.id}@{r.requirement.version}/{r.requirement.criterion_id}：{r.metric} {r.expression} · {r.outcome} / {r.validity}</li>)}</ul> : <p>{tr("尚未产生检查结果。")}</p>}
    {trace.snapshot.dataset ? <><h3>{tr("数据")}{trace.snapshot.dataset.id}@{trace.snapshot.dataset.version}</h3><pre>{JSON.stringify(trace.snapshot.dataset.content.parameters, null, 2)}</pre><p>{tr("准备说明：")}{trace.snapshot.dataset.content.preparation || tr("无")}</p><p>{tr("清理说明：")}{trace.snapshot.dataset.content.cleanup || tr("无")}</p></> : <p>{tr("未使用固定数据集。")}</p>}
    <p>{tr("前置与数据准备确认人：")}{trace.snapshot.preparation_confirmed_by ?? tr("无记录")}。{report.details?.data_lifecycle ? tr("隔离数据的实际清理结果见上方执行记录。") : tr("清理说明尚未自动执行，需单独记录完成情况。")}</p>
  </> : <p>{tr("此运行未关联需求和用例，不能据此回填需求验证状态。")}</p>}</div></section></>;
}
