"use client";
import { translate as tr, useLocale } from "@/lib/i18n";
import { Activity, ArrowRight, KeyRound, ShieldCheck, Sparkles } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ThemeSwitch } from "@/components/theme-switch";
import { LanguageSwitch } from "@/components/language-switch";
import { useAuth } from "@/components/providers";
export default function LoginPage() {
    useLocale();
    const { session, signIn } = useAuth();
    const router = useRouter();
    const [email, setEmail] = useState("");
    const [password, setPassword] = useState("");
    const [tenantId, setTenantId] = useState("default");
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);
    useEffect(() => {
        if (session)
            router.replace("/console");
    }, [session, router]);
    async function submit(event: React.FormEvent<HTMLFormElement>) {
        event.preventDefault();
        setBusy(true);
        setError(null);
        try {
            await signIn(email, password, tenantId);
            router.replace("/console");
        }
        catch (cause) {
            setError(cause instanceof Error ? cause.message : tr("登录失败"));
        }
        finally {
            setBusy(false);
        }
    }
    return (<main className="login-page"><div className="login-language os-preferences"><ThemeSwitch/><LanguageSwitch/></div>
      <section className="login-visual">
        <a href="/" className="login-brand"><span className="brand-mark"><Activity size={22}/></span>TestOS</a>
        <div className="login-copy"><p className="eyebrow">AI-native test operating system</p><h1>{tr("让 AI 执行测试，")}<br />{tr("让系统守护秩序。")}</h1><p>{tr("从 Web 并发与性能测试开始，将场景、执行、证据与裁决纳入一个可信的控制面。")}</p><div className="login-principles"><span><ShieldCheck size={15}/>{tr("确定性判定")}</span><span><KeyRound size={15}/>{tr("默认拒绝")}</span><span><Sparkles size={15}/>{tr("人类最终裁决")}</span></div></div>
      </section>
      <section className="login-form-wrap"><form className="login-form" onSubmit={submit}><h2>{tr("登录 TestOS")}</h2><p>{tr("使用你的组织账号进入测试控制台。")}</p>{error ? <div className="error-state">{error}</div> : null}<div className="form-field"><label htmlFor="email">{tr("邮箱")}</label><input id="email" type="email" autoComplete="username" value={email} onChange={(event) => setEmail(event.target.value)} required/></div><div className="form-field"><label htmlFor="password">{tr("密码")}</label><input id="password" type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} required minLength={12} placeholder={tr("至少 12 个字符")}/></div><div className="form-field"><label htmlFor="tenant">{tr("租户 ID")}</label><input id="tenant" value={tenantId} onChange={(event) => setTenantId(event.target.value)} required/></div><button className="button button-primary" disabled={busy}>{busy ? tr("正在验证…") : tr("进入控制台")}<ArrowRight size={15}/></button><p className="login-footer">{tr("登录即表示你同意遵守测试授权与目标范围限制。")}</p></form></section>
    </main>);
}
