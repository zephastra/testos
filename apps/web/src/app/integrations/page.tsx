"use client";
import { AgentCenter } from "@testos/features/centers";
import { localPort } from "../regressions/ui-port";
import { translate as tr, useLocale } from "@/lib/i18n";
import Link from "next/link";
import { useEffect, useState } from "react";
import { useAuth, hasRole } from "@/components/providers";
import { ErrorState, PageHeader, Badge } from "@/components/ui";
import { useData } from "@/lib/use-data";
import { request } from "@/lib/api";
type Token = {
    id: string;
    name: string;
    regression_ids: string[];
    allow_execute: boolean;
    expires_at: string;
    revoked_at: string | null;
};
type Regression = {
    id: string;
    content: {
        title: string;
    };
};
export default function Integrations() {
    useLocale();
    const { session } = useAuth();
    const admin = hasRole(session?.roles ?? [], ["owner", "admin"]);
    const tokens = useData<Token[]>(admin ? "/integration-tokens" : null, []);
    const regressions = useData<Regression[]>("/regressions", []);
    const [ids, setIds] = useState<string[]>([]);
    const [name, setName] = useState("");
    const [days, setDays] = useState(30);
    const [execute, setExecute] = useState(false);
    const [secret, setSecret] = useState("");
    const [busy, setBusy] = useState(false);
    const [message, setMessage] = useState("");
    async function create(e: React.FormEvent) { e.preventDefault(); setBusy(true); setSecret(""); try {
        const token = await request<Token & {
            token: string;
        }>("/integration-tokens", session?.access_token, { method: "POST", body: JSON.stringify({ name, regression_ids: ids, allow_execute: execute, expires_in_days: days }) });
        setSecret(token.token);
        tokens.reload();
        setMessage(tr("专用凭据已创建。请立即保存，仅显示这一次。"));
    }
    catch (e) {
        setMessage(String(e));
    }
    finally {
        setBusy(false);
    } }
    async function revoke(id: string) { setBusy(true); try {
        await request(`/integration-tokens/${id}`, session?.access_token, { method: "DELETE" });
        tokens.reload();
        setSecret("");
        setMessage(tr("凭据已撤销。"));
    }
    catch (e) {
        setMessage(String(e));
    }
    finally {
        setBusy(false);
    } }
    const [requested, setRequested] = useState("");
    useEffect(() => {
        setRequested(new URLSearchParams(window.location.search).get("regression") ?? "");
    }, []);
    const scopedRegression = regressions.data.find(item => item.id === requested);
    useEffect(() => {
        if (scopedRegression) setIds(current => current.length ? current : [scopedRegression.id]);
    }, [scopedRegression]);
    const ci = `testos ci ${scopedRegression?.id ?? "<regression-id>"} --request-id <stable-request-id> --build-ref <version> --commit-sha <commit> --confirm-data-effects --output-dir testos-results`;
    const mcp = JSON.stringify({ mcpServers: { testos: { command: "testos", args: ["mcp"], env: { TESTOS_API_URL: "https://your-testos.example", TESTOS_INTEGRATION_TOKEN: "<scoped-token>" } } } }, null, 2);
    return <><AgentCenter paired key={JSON.stringify([session?.tenant_id,session?.principal_id])} port={hasRole(session?.roles??[],["operator","owner","admin"])?localPort:undefined}/><PageHeader title={tr("CI 与 Agent 接入")} description={tr("让流水线和外部 Agent 执行已批准的固定回归，读取真实证据。")} actions={<Link className="button button-secondary" href="/regressions">{tr("回归与版本对比")}</Link>}/>{message ? <p className="notice" role="status">{message}</p> : null}{secret ? <section className="card"><div className="card-body"><h2>{tr("仅显示一次的专用凭据")}</h2><p>{tr("请保存在 CI 或 Agent 的秘密配置中，不要提交到代码仓库。")}</p><textarea aria-label={tr("新建专用凭据")} readOnly value={secret} rows={3}/><button className="button button-secondary" onClick={() => setSecret("")}>{tr("我已保存，隐藏凭据")}</button></div></section> : null}<div className="quality-grid"><section className="card"><div className="card-header"><h2>{tr("流水线运行")}</h2></div><div className="card-body"><p>{tr("设置 TESTOS_API_URL 和 TESTOS_INTEGRATION_TOKEN，再运行：")}</p><pre>{ci}</pre><p>{tr("退出码：0 通过；1 阻断；2 无法判定、超时或请求失败。")}</p><p>{tr("输出 submission.json、result.json 和 junit.xml。首次运行需要人工选定有效基线；未设置基线不能通过发布检查。")}</p><p>{tr("相同请求重试应复用 request-id；新构建或重新测试应使用新的标识。等待超时不会取消服务端运行。")}</p><p>{tr("版本标识是执行元数据，不会替你部署版本；请由流水线先完成测试环境部署。")}</p></div></section><section className="card"><div className="card-header"><h2>{tr("外部 Agent / MCP")}</h2></div><div className="card-body"><p>{tr("安装 testos-cli[mcp]，使用官方 MCP SDK 的标准输入输出连接。")}</p><pre>{mcp}</pre><p>{tr("工具：列出回归、读取范围、提交执行、读取结果。")}</p><p>{tr("Agent 无权通过此接口修改规则、选定基线或访问范围外的回归。执行前必须明确确认数据影响。")}</p><p>{tr("服务地址要求 HTTPS，本机开发允许 HTTP。这里提供接入配置，不会自动连接你的 Agent。")}</p></div></section></div>{admin ? <section className="card" style={{ marginTop: 24 }}><div className="card-header"><h2>{tr("专用凭据管理")}</h2></div><form className="card-body" onSubmit={e => void create(e)}><div className="quality-compare-controls"><div className="form-field"><label htmlFor="integration-name">{tr("凭据名称")}</label><input id="integration-name" value={name} onChange={e => setName(e.target.value)} maxLength={128} required placeholder={tr("例如：团队 CI")}/></div><div className="form-field"><label htmlFor="integration-days">{tr("有效天数")}</label><input id="integration-days" type="number" min={1} max={90} value={days} onChange={e => setDays(Number(e.target.value))}/></div></div><p>{tr("允许访问的回归")}</p>{regressions.data.length ? regressions.data.map(r => <label className="quality-confirm" key={r.id}><input type="checkbox" checked={ids.includes(r.id)} onChange={e => setIds(e.target.checked ? [...ids, r.id] : ids.filter(id => id !== r.id))}/>{r.content.title}</label>) : <p>{tr("先保存至少一项已关联业务规则的固定回归。")}</p>}<label className="quality-confirm"><input type="checkbox" checked={execute} onChange={e => setExecute(e.target.checked)}/>{tr("允许实际执行所选回归")}</label><button className="button button-primary" disabled={busy || !ids.length}>{tr("创建专用凭据")}</button></form>{tokens.error ? <ErrorState message={tokens.error}/> : null}<div className="table-wrap"><table><thead><tr><th>{tr("名称")}</th><th>{tr("范围")}</th><th>{tr("到期")}</th><th>{tr("状态")}</th><th>{tr("操作")}</th></tr></thead><tbody>{tokens.data.map(token => <tr key={token.id}><td>{token.name}</td><td>{token.regression_ids.length} · {token.allow_execute ? tr("可执行") : tr("只读")}</td><td>{new Date(token.expires_at).toLocaleString()}</td><td><Badge>{token.revoked_at ? tr("已撤销") : new Date(token.expires_at) < new Date() ? tr("已到期") : tr("有效")}</Badge></td><td><button className="button button-secondary" disabled={busy || !!token.revoked_at} onClick={() => void revoke(token.id)}>{tr("撤销凭据")}</button></td></tr>)}</tbody></table></div></section> : <p>{tr("专用凭据由空间管理员创建和撤销。")}</p>}</>;
}
