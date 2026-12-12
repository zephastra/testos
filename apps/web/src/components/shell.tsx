"use client";
import { translate as tr, useLocale } from "@/lib/i18n";
import Link from "next/link";
import { ThemeSwitch } from "./theme-switch";
import { LanguageSwitch } from "./language-switch";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Command, Search, Plus, Layers, UserRound, LogOut, X } from "lucide-react";
import { useAuth, hasRole } from "./providers";
import { Modal } from "./ui";
import { osApps } from "@/lib/os-apps";
import { useData } from "@/lib/use-data";
import type { AITask } from "@/lib/types";
export function Shell({ children }: {
    children: React.ReactNode;
}) {
    useLocale();
    const { session, loading, signOut } = useAuth();
    const path = usePathname();
    const router = useRouter();
    const [launcher, setLauncher] = useState(false);
    const [search, setSearch] = useState("");
    const [user, setUser] = useState(false);
    const [error, setError] = useState("");
    const input = useRef<HTMLInputElement>(null);
    const tasks = useData<AITask[]>(session && path !== "/" ? "/ai/tasks" : null, []);
    const apps = osApps.filter(a => !("admin" in a) || !a.admin || hasRole(session?.roles ?? [], ["owner", "admin"]));
    useEffect(() => { if (!loading && !session && path !== "/" && path !== "/login")
        router.replace("/login"); }, [loading, session, path, router]);
    useEffect(() => { const key = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setLauncher(v => !v);
    } if (e.key === "Escape")
        setUser(false); }; window.addEventListener("keydown", key); return () => window.removeEventListener("keydown", key); }, []);
    useEffect(() => { if (launcher)
        input.current?.focus(); }, [launcher]);
    useEffect(() => { setUser(false); setLauncher(false); }, [path]);
    if (path === "/" || path === "/login")
        return <>{children}</>;
    if (loading || !session)
        return <p>{tr("正在验证登录状态…")}</p>;
    function intent() { sessionStorage.setItem(`testos.intent:${session!.tenant_id}:${session!.principal_id}`, JSON.stringify({ goal: search })); setLauncher(false); router.push("/ai-tests"); }
    return <div className="os-shell"><header className="os-topbar"><Link href="/console" className="os-brand"><Layers size={25}/><strong>TestOS</strong></Link><span className="os-space">{session.tenant_id}<small>{tr("测试工作空间")}</small></span><button className="os-command" onClick={() => { setSearch(""); setLauncher(true); }}><Search size={16}/><span>{tr("搜索任务、应用，或描述测试目标…")}</span><kbd>Ctrl K</kbd></button><div className="os-preferences"><ThemeSwitch/><LanguageSwitch/></div><div className="os-account"><button onClick={() => setUser(v => !v)} aria-label={tr("个人菜单")} aria-expanded={user}><span>{session.display_name.slice(0, 1)}</span><strong>{session.display_name}</strong></button>{user ? <div className="os-user-menu"><Link href="/account"><UserRound size={16}/>{tr("个人中心")}</Link><button onClick={() => void signOut().catch(e => setError(String(e)))}><LogOut size={16}/>{tr("退出登录")}</button>{error ? <p role="alert">{error}</p> : null}</div> : null}</div></header>
 <nav className="os-rail" aria-label={tr("应用栏")}>{apps.filter(a => ["home","ai","regressions","assets","evidence","drivers","settings"].includes(a.id)).map(a => <Link key={a.id} href={a.href} title={a.title} className={(a.href === "/console" ? path === "/console" : path.startsWith(a.href)) || a.id === "ai" && path === "/workspace" ? "active" : ""}><a.Icon size={21}/><span>{a.short}</span></Link>)}<button title={tr("全部应用")} aria-label={tr("全部应用")} onClick={() => { setSearch(""); setLauncher(true); }}><Plus size={22}/><span>{tr("应用")}</span></button></nav>
 <main className={`os-main ${path === "/workspace" ? "os-main-workspace" : ""}`}>{children}</main><footer className="os-statusbar"><span><span className="os-dot"/>{tr("已登录")}</span><span>{session.tenant_id}</span><span>{tr("证据优先 · 人类裁决")}</span><button onClick={() => { setSearch(""); setLauncher(true); }}><Command size={13}/>{tr("命令与应用")}</button></footer>
 <Modal open={launcher} title={tr("命令与应用")} className="os-launcher" onClose={() => setLauncher(false)}><div className="modal-body"><div className="os-launch-search"><Search size={20}/><input ref={input} value={search} onChange={e => setSearch(e.target.value)} placeholder={tr("搜索应用或测试任务")} aria-label={tr("搜索应用或测试任务")} onKeyDown={e => { if (e.key === "Enter" && search.trim())
        intent(); }}/></div><div className="os-launch-grid">{apps.filter(a => `${a.title}${a.description}`.includes(search)).map(a => <Link key={a.id} href={a.href} onClick={() => setLauncher(false)}><a.Icon size={23}/><strong>{a.title}</strong><span>{a.description}</span></Link>)}</div>{search ? tasks.data.filter(t => (t.data.plan?.title ?? t.data.request.goal).includes(search)).slice(0, 5).map(t => <Link className="os-search-task" key={t.id} href={`/workspace?task=${t.id}`} onClick={() => setLauncher(false)}>{t.data.plan?.title ?? t.data.request.goal}</Link>) : null}{search.trim() ? <button className="button button-primary" onClick={intent}>{tr("以“")}{search}{tr("”创建测试目标")}</button> : null}</div></Modal></div>;
}
