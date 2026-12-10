"use client";
import { translate as tr, useLocale } from "@/lib/i18n";
import { Bot, Check, Clock3, ShieldCheck, X } from "lucide-react";
import { useState } from "react";
import { hasRole, useAuth } from "@/components/providers";
import { Badge, EmptyState, ErrorState, Loading, Modal, PageHeader, StatusBadge, formatTime } from "@/components/ui";
import { request } from "@/lib/api";
import { useData } from "@/lib/use-data";
import type { Approval } from "@/lib/types";
export default function ApprovalsPage() {
    useLocale();
    const { session } = useAuth();
    const canDecide = hasRole(session?.roles ?? [], ["owner"]);
    const { data, loading, error, reload } = useData<Approval[]>("/approvals?include_finished=true", [], 10000);
    const [selected, setSelected] = useState<Approval | null>(null);
    const [approve, setApprove] = useState(true);
    const [reason, setReason] = useState("");
    const [saving, setSaving] = useState(false);
    const [actionError, setActionError] = useState<string | null>(null);
    const approvals = data;
    function openDecision(item: Approval, decision: boolean) {
        setSelected(item);
        setApprove(decision);
        setReason("");
        setActionError(null);
    }
    async function submitDecision() {
        if (!selected)
            return;
        setSaving(true);
        setActionError(null);
        try {
            await request(`/approvals/${selected.approval_id}/decision?approve=${approve}&reason=${encodeURIComponent(reason)}`, session?.access_token, { method: "POST" });
            reload();
            setSelected(null);
        }
        catch (cause) {
            setActionError(cause instanceof Error ? cause.message : tr("审批失败"));
        }
        finally {
            setSaving(false);
        }
    }
    const pending = approvals.filter((item) => item.status === "PENDING");
    const finished = approvals.filter((item) => item.status !== "PENDING");
    return (<>
      <PageHeader eyebrow="Human in the loop" title={tr("人工审批")} description={tr("Agent 可以提出操作请求，但高风险动作必须由其他人类主体一次性批准。")} actions={<Badge tone={pending.length ? "warning" : "success"}><Clock3 size={12}/>{pending.length}{tr("项待处理")}</Badge>}/>
      <div className="notice"><ShieldCheck size={17}/><div><strong>{tr("审批绑定规范化请求哈希")}</strong>{tr("审批只能使用一次；请求者不能自审批；参数、租户或发起人发生变化都会导致审批失效。")}</div></div>
      {error ? <ErrorState message={error} retry={reload}/> : null}
      {loading ? <Loading /> : approvals.length === 0 ? <div className="card"><EmptyState title={tr("审批队列为空")} description={tr("需要人工确认的 Agent 操作会出现在这里。")}/></div> : <>
        <h2 style={{ fontSize: 14, margin: "22px 0 12px" }}>{tr("待处理")}</h2>
        {pending.length === 0 ? <div className="card"><EmptyState title={tr("所有审批已处理")} description={tr("新的高风险请求会在这里等待你的裁决。")}/></div> : <div className="approval-grid">{pending.map((item) => <article className="card approval-card" key={item.approval_id}><div className="approval-top"><Badge tone="purple"><Bot size={12}/>{tr("Agent 请求")}</Badge><StatusBadge status={item.status}/></div><h3>{tr("操作审批请求")}</h3><p className="mono">{item.approval_id} · {item.request_hash.slice(0, 16)}…</p><div className="approval-meta"><div><span>{tr("请求主体")}</span><strong>{item.requester_principal_id}</strong></div><div><span>{tr("请求时间")}</span><strong>{formatTime(item.requested_at)}</strong></div><div><span>{tr("过期时间")}</span><strong>{formatTime(item.expires_at)}</strong></div></div>{canDecide ? <div className="approval-actions"><button className="button button-danger" onClick={() => openDecision(item, false)}><X size={14}/>{tr("拒绝")}</button><button className="button button-primary" onClick={() => openDecision(item, true)}><Check size={14}/>{tr("批准")}</button></div> : <Badge tone="neutral">{tr("仅 owner 可裁决")}</Badge>}</article>)}</div>}
        {finished.length ? <><h2 style={{ fontSize: 14, margin: "28px 0 12px" }}>{tr("已处理")}</h2><div className="card"><div className="table-wrap"><table><thead><tr><th>{tr("审批 ID")}</th><th>{tr("请求主体")}</th><th>{tr("状态")}</th><th>{tr("审批人")}</th><th>{tr("原因")}</th><th>{tr("处理时间")}</th></tr></thead><tbody>{finished.map((item) => <tr key={item.approval_id}><td className="mono">{item.approval_id}</td><td>{item.requester_principal_id}</td><td><StatusBadge status={item.status}/></td><td className="cell-muted">{item.approved_by ?? "—"}</td><td className="cell-muted">{item.reason || "—"}</td><td className="cell-muted">{formatTime(item.approved_at)}</td></tr>)}</tbody></table></div></div></> : null}
      </>}
      <Modal open={Boolean(selected)} title={approve ? tr("批准 Agent 操作") : tr("拒绝 Agent 操作")} onClose={() => setSelected(null)}>
        <div className="modal-body"><div className="notice notice-warning">{tr("此操作会写入审计哈希链。批准只授权这一次规范化请求，不能重复使用。")}</div><div className="form-field"><label>{tr("裁决原因")}</label><textarea rows={4} value={reason} onChange={(event) => setReason(event.target.value)} placeholder={tr("说明允许或拒绝的依据，例如环境、范围和有效期")} maxLength={2048}/></div>{actionError ? <div className="error-state">{actionError}</div> : null}</div>
        <div className="modal-footer"><button className="button button-secondary" onClick={() => setSelected(null)}>{tr("取消")}</button><button className={`button ${approve ? "button-primary" : "button-danger"}`} onClick={submitDecision} disabled={saving}>{saving ? tr("正在提交…") : approve ? tr("确认批准") : tr("确认拒绝")}</button></div>
      </Modal>
    </>);
}
