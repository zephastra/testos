"use client";
import { translate as tr, useLocale } from "@/lib/i18n";
import Link from "next/link";
import { Gauge, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { Badge, EmptyState, ErrorState, Loading, PageHeader, StatusBadge, formatTime } from "@/components/ui";
import { useData } from "@/lib/use-data";
import type { Run } from "@/lib/types";
export default function RunsPage() {
    useLocale();
    const { data, loading, error, reload } = useData<Run[]>("/runs", [], 5000);
    const [query, setQuery] = useState("");
    const [status, setStatus] = useState("ALL");
    const filtered = useMemo(() => data.filter((run) => (status === "ALL" || run.execution_status === status) && `${run.id} ${run.scenario_id}`.toLowerCase().includes(query.toLowerCase())), [data, query, status]);
    return (<>
      <PageHeader eyebrow="Execution history" title={tr("运行记录")} description={tr("每次执行都保留状态、有效性、结论与发布决策，运行中每 5 秒自动刷新。")} actions={<Link href="/scenarios" className="button button-primary"><Gauge size={15}/>{tr("从场景发起")}</Link>}/>
      {error ? <ErrorState message={error} retry={reload}/> : null}
      <div className="toolbar"><label className="search-box"><Search size={15}/><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={tr("搜索运行 ID 或场景")}/></label><select className="filter-select" value={status} onChange={(event) => setStatus(event.target.value)}><option value="ALL">{tr("全部状态")}</option>{["PENDING", "RUNNING", "COMPLETED", "ERROR", "UNKNOWN", "CANCELLED"].map((item) => <option key={item}>{item}</option>)}</select><span className="filter-count">{filtered.length}{tr("条记录")}</span></div>
      {loading ? <Loading /> : filtered.length === 0 ? <div className="card"><EmptyState title={tr("暂无运行记录")} description={tr("提交一个已授权场景后，执行记录会出现在这里。")}/></div> : (<div className="card"><div className="table-wrap"><table><thead><tr><th>{tr("运行 ID")}</th><th>{tr("场景")}</th><th>{tr("执行状态")}</th><th>{tr("有效性")}</th><th>{tr("测试结论")}</th><th>{tr("发布决策")}</th><th>{tr("开始时间")}</th></tr></thead><tbody>
          {filtered.map((run) => <tr key={run.id}><td><Link href={`/runs/${run.id}`} className="run-link">{run.id}</Link><div className="cell-sub">{run.environment}</div></td><td className="cell-title">{run.scenario_id}</td><td><StatusBadge status={run.execution_status}/></td><td><StatusBadge status={run.validity}/></td><td><StatusBadge status={run.outcome}/></td><td><StatusBadge status={run.release_decision}/></td><td className="cell-muted">{formatTime(run.started_at)}</td></tr>)}
        </tbody></table></div></div>)}
      <div className="notice" style={{ marginTop: 18 }}><Badge tone="info">{tr("判定规则")}</Badge><span>{tr("FAIL 表示产品未达到验收标准；ERROR / UNKNOWN / INVALID 表示测试本身不可信，不会被视为产品失败，也不会放行。")}</span></div>
    </>);
}
