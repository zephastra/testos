"use client";
import { translate as tr, useLocale } from "@/lib/i18n";
import { useState } from "react";
import { CircleUserRound, ShieldCheck, KeyRound, Monitor } from "lucide-react";
import { useAuth } from "@/components/providers";
import { PageHeader, ErrorState, Loading, Badge, formatTime } from "@/components/ui";
import { useData } from "@/lib/use-data";
import { request } from "@/lib/api";
type Profile = {
    email: string;
    display_name: string;
    provider: string;
    created_at: string;
    tenant_id: string;
    roles: string[];
    sessions: {
        id: string;
        current: boolean;
        created_at: string;
        expires_at: string;
    }[];
};
export default function AccountPage() {
    useLocale();
    const { session, refreshIdentity, signOut } = useAuth();
    const { data, loading, error, reload } = useData<Profile | null>("/account", null);
    const [busy, setBusy] = useState(false);
    const [message, setMessage] = useState("");
    async function save(e: React.FormEvent<HTMLFormElement>) { e.preventDefault(); const f = new FormData(e.currentTarget); setBusy(true); setMessage(""); try {
        await request("/account", session?.access_token, { method: "PATCH", body: JSON.stringify({ display_name: f.get("display_name") }) });
        await refreshIdentity();
        reload();
        setMessage(tr("个人资料已更新"));
    }
    catch (e) {
        setMessage(String(e));
    }
    finally {
        setBusy(false);
    } }
    async function password(e: React.FormEvent<HTMLFormElement>) { e.preventDefault(); const f = new FormData(e.currentTarget); if (f.get("new_password") !== f.get("confirm_password")) {
        setMessage(tr("两次输入的新密码不一致"));
        return;
    } setBusy(true); setMessage(""); try {
        await request("/account/password", session?.access_token, { method: "POST", body: JSON.stringify({ current_password: f.get("current_password"), new_password: f.get("new_password") }) });
        await signOut();
    }
    catch (e) {
        setMessage(String(e));
    }
    finally {
        setBusy(false);
    } }
    async function revoke() { setBusy(true); try {
        await request("/account/sessions/revoke-others", session?.access_token, { method: "POST" });
        reload();
        setMessage(tr("当前空间的其他登录会话已退出"));
    }
    catch (e) {
        setMessage(String(e));
    }
    finally {
        setBusy(false);
    } }
    return <><PageHeader title={tr("个人中心")} description={tr("管理你的资料、账号安全和登录会话。")}/>{message ? <p className="notice" role="status">{message}</p> : null}{error ? <ErrorState message={error} retry={reload}/> : loading ? <Loading /> : data ? <><section className="account-hero card"><div className="account-avatar">{data.display_name.slice(0, 1)}</div><div><h2>{data.display_name}</h2><p>{data.email}</p><div>{data.roles.map(r => <Badge key={r}>{r}</Badge>)}</div></div><Badge tone="success">{tr("已登录")}</Badge></section><div className="account-columns"><section className="card"><div className="card-header"><h2><CircleUserRound size={17}/>{tr("个人资料")}</h2></div><form className="card-body" onSubmit={save}><div className="form-field"><label htmlFor="display-name">{tr("显示名称")}</label><input id="display-name" name="display_name" defaultValue={data.display_name} maxLength={256} required/></div><div className="form-field"><label>{tr("邮箱")}</label><p>{data.email}</p></div><dl className="field-grid"><dt>{tr("当前空间")}</dt><dd>{data.tenant_id}</dd><dt>{tr("登录方式")}</dt><dd>{data.provider === "local" ? tr("本地账号") : tr("外部身份服务")}</dd><dt>{tr("注册时间")}</dt><dd>{formatTime(data.created_at)}</dd></dl><button className="button button-primary" disabled={busy} style={{ marginTop: 24 }}>{tr("保存资料")}</button></form></section><section className="card"><div className="card-header"><h2><KeyRound size={17}/>{tr("账号安全")}</h2></div>{data.provider === "local" ? <form className="card-body" onSubmit={password}><div className="form-field"><label htmlFor="current-password">{tr("当前密码")}</label><input id="current-password" name="current_password" type="password" autoComplete="current-password" required/></div><div className="form-field"><label htmlFor="new-password">{tr("新密码")}</label><input id="new-password" name="new_password" type="password" minLength={12} maxLength={1024} autoComplete="new-password" required/></div><div className="form-field"><label htmlFor="confirm-password">{tr("确认新密码")}</label><input id="confirm-password" name="confirm_password" type="password" minLength={12} autoComplete="new-password" required/></div><p className="form-hint">{tr("至少 12 个字符。修改后所有登录会话失效，需要重新登录。")}</p><button className="button button-secondary" disabled={busy} style={{ marginTop: 16 }}>{tr("更新密码并重新登录")}</button></form> : <p className="card-body">{tr("密码由外部身份服务管理。")}</p>}</section></div><section className="card" style={{ marginTop: 20 }}><div className="card-header"><h2><Monitor size={17}/>{tr("登录会话")}</h2><button className="button button-secondary" disabled={busy || !data.sessions.some(s => !s.current)} onClick={() => void revoke()}>{tr("退出其他会话")}</button></div><div className="card-body">{data.sessions.map(s => <div className="account-session" key={s.id}><div><strong>{s.current ? tr("当前会话") : tr("其他登录会话")}</strong><p>{tr("登录于")}{formatTime(s.created_at)}{tr("· 到期")}{formatTime(s.expires_at)}</p></div>{s.current ? <Badge tone="success">{tr("正在使用")}</Badge> : <ShieldCheck size={18}/>}</div>)}</div></section></> : null}</>;
}
