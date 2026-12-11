"use client";

import { translate as tr, useLocale } from "@/lib/i18n";
import Link from "next/link";
import { useState } from "react";
import { BrainCircuit, Globe, PlugZap, Plus, Trash2 } from "lucide-react";
import { hasRole, useAuth } from "@/components/providers";
import { PageHeader, ErrorState, Loading, Badge, formatTime } from "@/components/ui";
import { useData } from "@/lib/use-data";
import { ApiError, request } from "@/lib/api";
import type { AIConnections, AITarget } from "@/lib/types";

export default function AISettings() {
    useLocale();
    const { session } = useAuth();
    const allowed = hasRole(session?.roles ?? [], ["owner", "admin"]);
    const providers = useData<AIConnections | null>(allowed ? "/ai/providers" : null, null);
    const targets = useData<AITarget[]>(allowed ? "/ai/targets" : null, []);
    const [selected, setSelected] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);
    const [notice, setNotice] = useState("");
    const [results, setResults] = useState<Record<string, { kind: string; message: string; details?: string }>>({});
    const [confirmRemoval, setConfirmRemoval] = useState(false);
    const [formRevision, setFormRevision] = useState(0);
    const catalog = providers.data;
    const profiles = catalog?.connections ?? [];
    const active = profiles.find(item => item.is_default);
    const profile = selected === "new" ? undefined : profiles.find(item => item.id === selected) ?? active;
    const result = results[profile?.id ?? "new"];

    function select(id: string) {
        setSelected(id);
        setFormRevision(value => value + 1);
        setConfirmRemoval(false);
    }

    async function save(event: React.FormEvent<HTMLFormElement>) {
        event.preventDefault();
        const form = event.currentTarget;
        const input = new FormData(form);
        const id = profile?.id ?? crypto.randomUUID().replaceAll("-", "");
        setBusy(true);
        try {
            await request(`/ai/providers/${id}`, session?.access_token, {
                method: "PUT",
                body: JSON.stringify({
                    name: String(input.get("name") ?? "").trim() || null,
                    model: String(input.get("model") ?? "").trim(),
                    base_url: String(input.get("base_url") ?? "").trim(),
                    api_key: String(input.get("api_key") ?? "") || null,
                    clear_key: input.get("clear_key") === "on",
                    max_output_tokens: Number(input.get("max_output_tokens")),
                    max_daily_plans: Number(input.get("max_daily_plans")),
                }),
            });
            form.reset();
            setSelected(id);
            setFormRevision(value => value + 1);
            setResults(previous => ({ ...previous, [id]: { kind: "success", message: tr("已保存，可以测试连接。") } }));
            providers.reload();
        } catch (error) {
            setResults(previous => ({
                ...previous, [profile?.id ?? "new"]: { kind: "error", message: error instanceof Error ? error.message : String(error) },
            }));
        } finally {
            setBusy(false);
        }
    }

    async function manage(action: "test" | "default" | "remove") {
        if (!profile) return;
        const id = profile.id;
        setBusy(true);
        setResults(previous => ({ ...previous, [id]: { kind: "pending", message: tr(action === "test" ? "正在请求模型服务" : "正在更新连接") } }));
        try {
            const removing = action === "remove";
            const result = await request<{ model?: string }>(
                `/ai/providers/${id}${removing ? "" : "/" + action}`,
                session?.access_token,
                { method: removing ? "DELETE" : "POST" },
            );
            if (removing) {
                setSelected(null);
                setConfirmRemoval(false);
                providers.reload();
            } else {
                setResults(previous => ({
                    ...previous, [id]: {
                        kind: "success",
                        message: action === "test" ? tr("真实模型连接成功：{0}", [result.model]) : tr("已设为默认连接。"),
                    },
                }));
                if (action === "default") providers.reload();
            }
        } catch (error) {
            const detail = error instanceof ApiError ? error.detail : null;
            const diagnostics = detail && typeof detail === "object" && "code" in detail
                ? [
                    "upstream_status" in detail && detail.upstream_status ? `HTTP ${detail.upstream_status}` : null,
                    detail.code,
                ].filter(Boolean).join(" · ")
                : undefined;
            setResults(previous => ({
                ...previous, [id]: { kind: "error", message: error instanceof Error ? error.message : String(error), details: diagnostics },
            }));
        } finally {
            setBusy(false);
        }
    }

    async function target(event: React.FormEvent<HTMLFormElement>) {
        event.preventDefault();
        const form = event.currentTarget;
        const input = new FormData(form);
        setBusy(true);
        try {
            await request("/ai/targets", session?.access_token, {
                method: "POST",
                body: JSON.stringify({ id: input.get("id"), url: input.get("url"), authorized: input.get("authorized") === "on" }),
            });
            form.reset();
            targets.reload();
            setNotice(tr("目标已登记；该授权有效期为 30 天，首版限制为单并发、小规模浏览器测试。"));
        } catch (error) {
            setNotice(error instanceof Error ? error.message : String(error));
        } finally {
            setBusy(false);
        }
    }

    if (!allowed) return <p>{tr("只有空间管理员可以配置模型服务和测试授权。")}</p>;

    return <>
        <PageHeader title={tr("AI 设置")} description={tr("管理模型连接、默认模型和授权测试目标。")}
            actions={<Link href="/ai-tests" className="button button-secondary">{tr("前往 AI 测试")}</Link>} />
        {providers.error ? <ErrorState message={providers.error} retry={providers.reload} /> : providers.loading ? <Loading /> :
        <section className="model-console" aria-label={tr("模型连接")}>
            <aside className="model-rail">
                <div className="model-head">
                    <h2>{tr("模型连接")}</h2>
                    <button type="button" className="button button-secondary" onClick={() => select("new")} disabled={busy}>
                        <Plus size={16} />{tr("添加连接")}
                    </button>
                </div>
                <div className="model-items">
                    {profiles.map(item => <button type="button" key={item.id} className="model-item" aria-pressed={profile?.id === item.id}
                        onClick={() => select(item.id)} disabled={busy}>
                        <BrainCircuit size={19} className="model-icon" />
                        <span><strong>{item.name}</strong><small>{item.model}{item.is_default ? " · " + tr("默认") : ""}</small></span>
                    </button>)}
                    {!profiles.length ? <p className="model-muted">{tr("还没有模型连接。")}</p> : null}
                </div>
            </aside>
            <section className="model-detail">
                <div className="model-head">
                    <div>
                        <h2>{profile?.name ?? tr("添加模型连接")}</h2>
                        <p>{profile?.base_url ?? tr("兼容 OpenAI 的模型服务")}</p>
                    </div>
                    {profile ? <Badge tone={profile.has_key ? "success" : "neutral"}>{tr(profile.has_key ? "密钥已保存" : "无密钥")}</Badge> : null}
                </div>
                <form key={(profile?.revision ?? "new") + ":" + formRevision} className="model-panel" onSubmit={save}>
                    <div className="form-row">
                        <div className="form-field"><label htmlFor="connection-name">{tr("连接名称")}</label><input id="connection-name" name="name" maxLength={80} defaultValue={profile?.name} placeholder="DeepSeek Flash" /></div>
                        <div className="form-field"><label htmlFor="model-name">{tr("模型名称")}</label><input id="model-name" name="model" maxLength={128} defaultValue={profile?.model} placeholder="deepseek-flash" required /></div>
                    </div>
                    <div className="form-field"><label htmlFor="model-url">{tr("API 基础地址")}</label><input id="model-url" name="base_url" type="url" defaultValue={profile?.base_url} placeholder="https://api.example.com/v1" required /></div>
                    <div className="form-field">
                        <label htmlFor="model-key">{tr("API 密钥")}</label>
                        <input id="model-key" name="api_key" type="password" autoComplete="new-password" maxLength={4096} placeholder={tr(profile?.has_key ? "已加密保存；留空保留现有密钥" : "填写供应商密钥")} />
                        {profile?.has_key ? <label className="ai-checkbox"><input type="checkbox" name="clear_key" />{tr("清除已保存的密钥")}</label> : null}
                    </div>
                    <details>
                        <summary>{tr("调用限额")}</summary>
                        <div className="form-row">
                            <div className="form-field"><label htmlFor="max-output-tokens">{tr("每次模型调用输出 Token 上限")}</label><input id="max-output-tokens" name="max_output_tokens" type="number" min={500} max={8000} defaultValue={profile?.max_output_tokens ?? 4000} required /></div>
                            <div className="form-field"><label htmlFor="max-daily-plans">{tr("滚动 24 小时规划和诊断上限")}</label><input id="max-daily-plans" name="max_daily_plans" type="number" min={1} max={1000} defaultValue={catalog?.max_daily_plans ?? 20} required /></div>
                        </div>
                        <p className="form-hint">{tr("整个空间共享。已发起的规划和诊断均计入限额。")}</p>
                    </details>
                    {!catalog?.encryption_ready ? <p role="alert">{tr("服务器尚未设置加密密钥 TESTOS_SECRET_KEY，无法保存模型配置。")}</p> : null}
                    <div className="model-actions">
                        <button className="button button-primary" disabled={busy || !catalog?.encryption_ready}>{tr("保存配置")}</button>
                        {profile ? <button type="button" className="button button-secondary" disabled={busy} onClick={() => void manage("test")}><PlugZap size={16} />{tr("测试真实连接")}</button> : null}
                        {profile && !profile.is_default ? <button type="button" className="button button-secondary" disabled={busy} onClick={() => void manage("default")}>{tr("设为默认")}</button> : null}
                        {profile ? <button type="button" className="button button-ghost" disabled={busy} onClick={() => setConfirmRemoval(true)}><Trash2 size={16} />{tr("删除连接")}</button> : null}
                    </div>
                    {confirmRemoval && profile ? <div className="model-result" data-kind="error">
                        <p>{tr("删除「{0}」及其保存的密钥？", [profile.name])}</p>
                        <div className="model-actions">
                            <button type="button" className="button button-secondary" onClick={() => setConfirmRemoval(false)}>{tr("取消")}</button>
                            <button type="button" className="button button-primary" disabled={busy} onClick={() => void manage("remove")}>{tr("确认删除")}</button>
                        </div>
                    </div> : null}
                    {result ? <div className="model-result" data-kind={result.kind} role={result.kind === "error" ? "alert" : "status"}>
                        <p>{result.message}</p>{result.details ? <code>{result.details}</code> : null}
                    </div> : null}
                </form>
            </section>
        </section>}
        {notice ? <p className="notice" role="status">{notice}</p> : null}
 <section className="card" style={{ marginTop: 20 }}><div className="card-header"><h2><Globe size={18}/>{tr("授权测试目标")}</h2></div><div className="card-body">{targets.error ? <ErrorState message={targets.error} retry={targets.reload}/> : targets.data.map(t => <div className="account-session" key={t.id}><div><strong>{t.id}</strong><p>{t.schemes.join("/")}://{t.host}:{t.ports.join(",")}{tr("· 路径")}{t.path_prefixes.join(",")}{tr("· 到期")}{formatTime(t.expires_at)}</p></div></div>)}<form onSubmit={target} style={{ marginTop: 24 }}><div className="form-row"><div className="form-field"><label htmlFor="target-name">{tr("目标标识")}</label><input id="target-name" name="id" pattern="[a-z][a-z0-9-]{1,60}" placeholder="my-staging-app" required/></div><div className="form-field"><label htmlFor="target-url">{tr("测试环境地址与路径范围")}</label><input id="target-url" name="url" type="url" placeholder="https://staging.example.com/" required/><p className="form-hint">{tr("路径也限定了可测试范围；需要整站测试时填写站点根地址。")}</p></div></div><label className="ai-checkbox"><input name="authorized" type="checkbox" required/>{tr("我确认有权测试此目标，登记的是测试环境。")}</label><button className="button button-secondary" disabled={busy} style={{ marginTop: 16 }}>{tr("登记授权目标")}</button></form></div></section></>;
}
