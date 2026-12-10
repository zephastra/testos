"use client";
import { translate as tr, useLocale } from "@/lib/i18n";
import Link from "next/link";
import { useState } from "react";
import { BrainCircuit, ShieldCheck, Globe, PlugZap } from "lucide-react";
import { hasRole, useAuth } from "@/components/providers";
import { PageHeader, ErrorState, Loading, Badge, formatTime } from "@/components/ui";
import { useData } from "@/lib/use-data";
import { request } from "@/lib/api";
import type { AIProvider, AITarget } from "@/lib/types";
export default function AISettings() {
    useLocale();
    const { session } = useAuth();
    const allowed = hasRole(session?.roles ?? [], ["owner", "admin"]);
    const provider = useData<AIProvider | null>("/ai/provider", null);
    const targets = useData<AITarget[]>("/ai/targets", []);
    const [message, setMessage] = useState("");
    const [busy, setBusy] = useState(false);
    async function save(e: React.FormEvent<HTMLFormElement>) { e.preventDefault(); const form = e.currentTarget; const f = new FormData(form); setBusy(true); setMessage(""); try {
        await request("/ai/provider", session?.access_token, { method: "PUT", body: JSON.stringify({ base_url: f.get("base_url"), model: f.get("model"), api_key: String(f.get("api_key") || "") || null, clear_key: f.get("clear_key") === "on", max_daily_plans: Number(f.get("max_daily_plans")), max_output_tokens: Number(f.get("max_output_tokens")) }) });
        (form.elements.namedItem("api_key") as HTMLInputElement).value = "";
        provider.reload();
        setMessage(tr("模型配置已保存，密钥不会返回到浏览器。可运行连接测试。"));
    }
    catch (e) {
        setMessage(String(e));
    }
    finally {
        setBusy(false);
    } }
    async function test() { setBusy(true); setMessage(tr("正在请求真实模型服务，这会产生一次小额模型调用。")); try {
        const result = await request<{
            model: string;
            usage: unknown;
        }>("/ai/provider/test", session?.access_token, { method: "POST" });
        setMessage(tr("真实模型连接成功：{0}", [result.model]));
    }
    catch (e) {
        setMessage(String(e));
    }
    finally {
        setBusy(false);
    } }
    async function target(e: React.FormEvent<HTMLFormElement>) { e.preventDefault(); const form = e.currentTarget; const f = new FormData(form); setBusy(true); try {
        await request("/ai/targets", session?.access_token, { method: "POST", body: JSON.stringify({ id: f.get("id"), url: f.get("url"), authorized: f.get("authorized") === "on" }) });
        form.reset();
        targets.reload();
        setMessage(tr("目标已登记；该授权有效期为 30 天，首版限制为单并发、小规模浏览器测试。"));
    }
    catch (e) {
        setMessage(String(e));
    }
    finally {
        setBusy(false);
    } }
    if (!allowed)
        return <p>{tr("只有空间管理员可以配置模型服务和测试授权。")}</p>;
    return <><PageHeader title={tr("AI 设置")} description={tr("接入真实模型服务，配置当前空间可测试的目标。")} actions={<Link href="/ai-tests" className="button button-primary">{tr("前往 AI 测试")}</Link>}/>{message ? <p className="notice" role="status">{message}</p> : null}{provider.error ? <ErrorState message={provider.error} retry={provider.reload}/> : provider.loading ? <Loading /> : <section className="card"><div className="card-header"><h2><BrainCircuit size={18}/>{tr("兼容 OpenAI 的模型服务")}</h2><Badge tone={provider.data?.configured ? "success" : "neutral"}>{provider.data?.configured ? tr("已配置") : tr("尚未配置")}</Badge></div><form key={JSON.stringify(provider.data)} className="card-body" onSubmit={save}><div className="form-row"><div className="form-field"><label htmlFor="model-url">{tr("API 基础地址")}</label><input id="model-url" name="base_url" type="url" defaultValue={provider.data?.base_url ?? ""} placeholder="https://your-model-service.example/v1" required/><p className="form-hint">{tr("包含 /v1 等服务前缀，系统将请求 /chat/completions。远程服务要求 HTTPS。")}</p></div><div className="form-field"><label htmlFor="model-name">{tr("模型名称")}</label><input id="model-name" name="model" defaultValue={provider.data?.model ?? ""} placeholder={tr("填写服务实际提供的模型 ID")} maxLength={128} required/></div></div><div className="form-row"><div className="form-field"><label htmlFor="model-key">{tr("API 密钥")}</label><input id="model-key" name="api_key" type="password" autoComplete="new-password" maxLength={4096} placeholder={provider.data?.has_key ? tr("已加密保存；留空保留现有密钥") : tr("本地无鉴权模型可留空")}/><label className="ai-checkbox"><input name="clear_key" type="checkbox"/>{tr("清除已保存的密钥")}</label></div><div className="form-field"><label htmlFor="max-output-tokens">{tr("每次规划输出 Token 上限")}</label><input id="max-output-tokens" name="max_output_tokens" type="number" min="500" max="8000" defaultValue={provider.data?.max_output_tokens ?? 4000} required/><p className="form-hint">{tr("每份计划最多调用模型一次；固定回放不调用模型。费用以供应商实际计费为准。")}</p></div></div><div className="form-field"><label htmlFor="max-daily-plans">{tr("滚动 24 小时规划任务上限")}</label><input id="max-daily-plans" name="max_daily_plans" type="number" min="1" max="1000" defaultValue={provider.data?.max_daily_plans ?? 20} required/><p className="form-hint">{tr("整个空间共享。失败或状态未知的规划也占用名额，系统不自动重复计费。")}</p></div>{!provider.data?.encryption_ready ? <p role="alert">{tr("服务器尚未设置加密密钥 TESTOS_SECRET_KEY，无法保存模型配置。")}</p> : null}<div className="ai-form-actions"><button className="button button-primary" disabled={busy || !provider.data?.encryption_ready}>{tr("保存配置")}</button><button type="button" className="button button-secondary" disabled={busy || !provider.data?.configured} onClick={() => void test()}><PlugZap size={15}/>{tr("测试真实连接")}</button></div><p className="form-hint" style={{ marginTop: 16 }}><ShieldCheck size={13}/>{tr("密钥在服务端加密保存，不进入任务、提示词、报告或浏览器存储。规划时会将你提交的需求和授权页面摘要发送到此模型服务。")}</p></form></section>}
 <section className="card" style={{ marginTop: 20 }}><div className="card-header"><h2><Globe size={18}/>{tr("授权测试目标")}</h2></div><div className="card-body">{targets.error ? <ErrorState message={targets.error} retry={targets.reload}/> : targets.data.map(t => <div className="account-session" key={t.id}><div><strong>{t.id}</strong><p>{t.schemes.join("/")}://{t.host}:{t.ports.join(",")}{tr("· 路径")}{t.path_prefixes.join(",")}{tr("· 到期")}{formatTime(t.expires_at)}</p></div></div>)}<form onSubmit={target} style={{ marginTop: 24 }}><div className="form-row"><div className="form-field"><label htmlFor="target-name">{tr("目标标识")}</label><input id="target-name" name="id" pattern="[a-z][a-z0-9-]{1,60}" placeholder="my-staging-app" required/></div><div className="form-field"><label htmlFor="target-url">{tr("测试环境地址与路径范围")}</label><input id="target-url" name="url" type="url" placeholder="https://staging.example.com/" required/><p className="form-hint">{tr("路径也限定了可测试范围；需要整站测试时填写站点根地址。")}</p></div></div><label className="ai-checkbox"><input name="authorized" type="checkbox" required/>{tr("我确认有权测试此目标，登记的是测试环境。")}</label><button className="button button-secondary" disabled={busy} style={{ marginTop: 16 }}>{tr("登记授权目标")}</button></form></div></section></>;
}
