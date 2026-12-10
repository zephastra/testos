"use client";
import { translate as tr, useLocale } from "@/lib/i18n";
import { Anchor, FileClock, Search, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { hasRole, useAuth } from "@/components/providers";
import { Badge, ErrorState, Loading, PageHeader, StatusBadge, formatTime } from "@/components/ui";
import { request } from "@/lib/api";
import { useData } from "@/lib/use-data";
import type { AuditEvent } from "@/lib/types";
export default function AuditPage() {
    useLocale();
    const { session } = useAuth();
    const canVerify = hasRole(session?.roles ?? [], ["owner"]);
    const { data, loading, error, reload } = useData<AuditEvent[]>("/audit-events?limit=100", [], 15000);
    const [query, setQuery] = useState("");
    const [busy, setBusy] = useState(false);
    const [result, setResult] = useState<string | null>(null);
    const filtered = data.filter((event) => `${event.action} ${event.actor_principal_id} ${event.resource.id}`.toLowerCase().includes(query.toLowerCase()));
    async function runAuditAction(action: "verify" | "anchor") {
        setBusy(true);
        setResult(null);
        try {
            const response = await request<Record<string, unknown>>(`/audit-events/${action}`, session?.access_token, { method: "POST" });
            setResult(JSON.stringify(response, null, 2));
            reload();
        }
        catch (cause) {
            setResult(cause instanceof Error ? cause.message : tr("操作失败"));
        }
        finally {
            setBusy(false);
        }
    }
    return (<>
      <PageHeader eyebrow="Immutable evidence" title={tr("审计证据")} description={tr("每个事件包含前序哈希与自身哈希，按租户串行追加，校验失败即视为证据链损坏。")} actions={canVerify ? <><button className="button button-secondary" disabled={busy} onClick={() => runAuditAction("verify")}><ShieldCheck size={15}/>{tr("校验完整链")}</button><button className="button button-primary" disabled={busy} onClick={() => runAuditAction("anchor")}><Anchor size={15}/>{tr("创建锚点")}</button></> : <Badge tone="neutral">{tr("仅 owner 可校验")}</Badge>}/>
      {result ? <div className="notice"><ShieldCheck size={17}/><pre style={{ margin: 0, whiteSpace: "pre-wrap", fontSize: 10 }}>{result}</pre></div> : null}
      {error ? <ErrorState message={error} retry={reload}/> : null}
      <div className="metrics" style={{ gridTemplateColumns: "repeat(3, 1fr)" }}><div className="metric-card"><div className="metric-top"><span>{tr("已记录事件")}</span><FileClock size={16}/></div><div className="metric-value">{data.length}</div><div className="metric-foot">{tr("按数据库序列排序")}</div></div><div className="metric-card"><div className="metric-top"><span>{tr("链状态")}</span><ShieldCheck size={16}/></div><div className="metric-value" style={{ fontSize: 22, color: "var(--success)" }}>{tr("需手动校验")}</div><div className="metric-foot">previous_hash → event_hash</div></div><div className="metric-card"><div className="metric-top"><span>{tr("外部锚定")}</span><Anchor size={16}/></div><div className="metric-value" style={{ fontSize: 22 }}>{tr("待配置")}</div><div className="metric-foot">{tr("本地锚点不等于外部不可变存储")}</div></div></div>
      <div className="toolbar"><label className="search-box"><Search size={15}/><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={tr("搜索动作、主体或资源")}/></label><span className="filter-count">{filtered.length}{tr("条事件")}</span></div>
      {loading ? <Loading /> : <div className="card"><div className="table-wrap"><table><thead><tr><th>{tr("时间")}</th><th>{tr("动作")}</th><th>{tr("主体")}</th><th>{tr("资源")}</th><th>{tr("决策")}</th><th>{tr("事件哈希")}</th></tr></thead><tbody>{filtered.map((event) => <tr key={event.event_id}><td className="cell-muted">{formatTime(event.occurred_at)}</td><td><div className="cell-title">{event.action}</div><div className="cell-sub">{event.reason || "—"}</div></td><td><Badge tone={event.actor_kind === "HUMAN" ? "info" : "purple"}>{event.actor_kind}</Badge><div className="cell-sub">{event.actor_principal_id}</div></td><td>{event.resource.kind}<div className="cell-sub">{event.resource.id}</div></td><td><StatusBadge status={event.decision}/></td><td><span className="hash" title={event.event_hash}>{event.event_hash.slice(0, 16)}…</span><div className="cell-sub">prev: {event.previous_hash?.slice(0, 8) ?? "genesis"}</div></td></tr>)}</tbody></table></div></div>}
    </>);
}
