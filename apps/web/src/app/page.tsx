"use client";
import { translate as tr, useLocale } from "@/lib/i18n";
import Link from "next/link";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowRight, Sparkles, Play, ScanSearch, FileCheck2, Clock3, Server, Plug, Plus } from "lucide-react";
import { useAuth, hasRole } from "@/components/providers";
import { useData } from "@/lib/use-data";
import { osApps } from "@/lib/os-apps";
import { ErrorState, Loading, formatTime } from "@/components/ui";
import type { AITask, Run, ExecutionNode, DriverInfo } from "@/lib/types";
export default function SystemHome() {
    useLocale();
    const { session } = useAuth();
    const router = useRouter();
    const [goal, setGoal] = useState("");
    const tasks = useData<AITask[]>("/ai/tasks", [], 5000, true);
    const runs = useData<Run[]>("/runs", [], 5000, true);
    const admin = hasRole(session?.roles ?? [], ["owner", "admin"]);
    const nodes = useData<ExecutionNode[]>(admin ? "/execution-nodes" : null, [], 5000);
    const drivers = useData<DriverInfo[]>(admin ? "/drivers" : null, [], 5000);
    const apps = osApps.filter(a => a.id !== "home" && (!("admin" in a) || !a.admin || admin));
    function start(value = goal) { if (value.trim())
        sessionStorage.setItem(`testos.intent:${session?.tenant_id}:${session?.principal_id}`, JSON.stringify({ goal: value })); router.push("/ai-tests"); }
    const ready = tasks.data.filter(t => t.status === "READY" && t.data.runs.length === 0);
    const failed = runs.data.filter(r => ["ERROR", "UNKNOWN"].includes(r.execution_status) || r.outcome === "FAIL");
    const needs = drivers.data.filter(d => d.availability !== "READY" && d.availability !== "DISABLED");
    return <div className="os-home"><section className="os-home-hero"><span className="os-eyebrow">TESTING WORKSPACE</span><h1>{tr("今天，你想验证什么？")}</h1><p>{tr("从业务目标开始，让 AI 规划，让测试留下证据。")}</p><form className="os-intent-composer" onSubmit={e => { e.preventDefault(); start(); }}><textarea aria-label={tr("测试目标")} value={goal} onChange={e => setGoal(e.target.value)} placeholder={tr("例如：检查本次更新是否影响优惠券下单…")} maxLength={4000}/><div><span><FileCheck2 size={15}/>{tr("下一步可补充需求与测试环境")}</span><button className="button button-primary"><ArrowRight size={16}/>{tr("创建测试任务")}</button></div></form><div className="os-quick-actions"><button onClick={() => start(tr("验证核心业务流程"))}><Sparkles size={15}/>{tr("验证核心流程")}</button><Link href="/ai-tests"><Play size={15}/>{tr("回放已有测试")}</Link><Link href="/runs"><ScanSearch size={15}/>{tr("分析失败证据")}</Link></div></section>
 <div className="os-home-grid"><section className="os-panel"><div className="os-panel-heading"><h2><Clock3 size={18}/>{tr("继续工作")}</h2><Link href="/ai-tests">{tr("全部任务")}<ArrowRight size={14}/></Link></div>{tasks.error ? <ErrorState message={tasks.error} retry={tasks.reload}/> : tasks.loading ? <Loading /> : tasks.data.length ? tasks.data.slice(0, 4).map(t => <Link key={t.id} className="os-recent-task" href={`/workspace?task=${t.id}`}><div className="os-app-icon"><FileCheck2 size={22}/></div><div><strong>{t.data.plan?.title ?? t.data.request.goal}</strong><p>{formatTime(t.created_at)} · {t.data.runs.length}{tr("次执行")}</p></div><span className={`os-pill ${t.status === "ERROR" ? "danger" : t.status === "READY" ? "success" : "warning"}`}>{({ READY: tr("计划就绪"), PLANNING: tr("规划中"), QUEUED: tr("排队中"), NEEDS_INPUT: tr("待补充"), ERROR: tr("规划失败") } as Record<string, string>)[t.status] ?? t.status}</span><ArrowRight size={17}/></Link>) : <div className="os-home-empty"><Sparkles size={25}/><h3>{tr("你的第一个测试任务，从这里开始")}</h3><p>{tr("描述目标后，系统会先给出可审查的计划。")}</p><button className="button button-secondary" onClick={() => start()}>{tr("创建 AI 测试任务")}</button></div>}{!tasks.data.length && runs.data.length ? <div className="os-existing-runs"><h3>{tr("已有运行记录")}</h3>{runs.data.slice(0, 3).map(r => <Link key={r.id} href={`/workspace?run=${r.id}`}>{r.scenario_id}<span>{r.execution_status} · {r.outcome}</span><ArrowRight size={14}/></Link>)}</div> : null}</section>
 <section className="os-panel"><div className="os-panel-heading"><h2>{tr("需要你关注")}</h2></div><Link className="os-attention" href="/ai-tests"><FileCheck2 size={20}/><div><strong>{tasks.error ? tr("任务状态读取失败") : tr("{0} 份计划待首次执行", [ready.length])}</strong><p>{tr("审查验收标准与数据影响")}</p></div></Link><Link className="os-attention" href="/runs"><ScanSearch size={20}/><div><strong>{runs.error ? tr("运行状态读取失败") : tr("{0} 项失败或不明运行", [failed.length])}</strong><p>{tr("根据真实证据定位问题")}</p></div></Link>{admin ? <Link className="os-attention" href="/drivers"><Plug size={20}/><div><strong>{drivers.error ? tr("驱动状态读取失败") : tr("{0} 个驱动待处理", [needs.length])}</strong><p>{tr("配置与自检后可用于新任务")}</p></div></Link> : null}<div className="os-resource-summary"><Server size={17}/><span>{admin ? (nodes.error ? tr("节点状态不可用") : tr("{0} 个已启用节点在线", [nodes.data.filter(n => n.online && n.attached && n.enabled).length])) : tr("资源由管理员维护")}</span><small>{tr("实际状态 · 自动刷新")}</small></div></section></div>
 <section className="os-applications"><div className="os-panel-heading"><h2>{tr("应用与能力")}</h2><span>{tr("模块化工作空间")}</span></div><div className="os-app-tiles">{apps.filter(a => ["ai","regressions","integrations","assets","evidence","drivers"].includes(a.id)).map(a => <Link key={a.id} href={a.href}><div className="os-app-icon"><a.Icon size={24}/></div><div><strong>{a.title}</strong><p>{a.description}</p></div></Link>)}{admin ? <Link href="/drivers"><div className="os-app-icon"><Plus size={24}/></div><div><strong>{tr("添加能力")}</strong><p>{tr("接入已部署的测试适配器")}</p></div></Link> : null}</div></section></div>;
}
