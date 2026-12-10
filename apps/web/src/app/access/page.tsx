"use client";
import { translate as tr, useLocale } from "@/lib/i18n";
import { Crown, KeyRound, Plus, ShieldCheck, UserCog, Users } from "lucide-react";
import { useState } from "react";
import { hasRole, useAuth } from "@/components/providers";
import { Badge, ErrorState, Loading, Modal, PageHeader, StatusBadge } from "@/components/ui";
import { request } from "@/lib/api";
import { useData } from "@/lib/use-data";
import type { Member, OIDCStatus, Role } from "@/lib/types";
const roles: {
    name: Role;
    description: string;
}[] = [
    { name: "owner", get description() {
            return tr("完整控制权，包括成员、租户、审批和审计管理");
        } },
    { name: "admin", get description() {
            return tr("管理测试资源与对象授权，不可审批或管理成员");
        } },
    { name: "operator", get description() {
            return tr("创建场景、提交运行并读取报告");
        } },
    { name: "viewer", get description() {
            return tr("只读访问被授权的场景、运行和报告");
        } },
    { name: "agent", get description() {
            return tr("独立机器主体，只能执行策略明确允许的动作");
        } },
];
export default function AccessPage() {
    useLocale();
    const { session } = useAuth();
    const canManage = hasRole(session?.roles ?? [], ["owner"]);
    const members = useData<Member[]>("/admin/members", []);
    const oidc = useData<OIDCStatus | null>("/auth/oidc", null);
    const [modalOpen, setModalOpen] = useState(false);
    const [saving, setSaving] = useState(false);
    const [formError, setFormError] = useState<string | null>(null);
    const allMembers = members.data;
    async function invite(event: React.FormEvent<HTMLFormElement>) {
        event.preventDefault();
        setSaving(true);
        setFormError(null);
        const form = new FormData(event.currentTarget);
        const payload = { email: String(form.get("email")), display_name: String(form.get("name")), roles: [String(form.get("role"))] };
        try {
            await request("/admin/members", session?.access_token, { method: "POST", body: JSON.stringify(payload) });
            members.reload();
            setModalOpen(false);
        }
        catch (cause) {
            setFormError(cause instanceof Error ? cause.message : tr("邀请失败"));
        }
        finally {
            setSaving(false);
        }
    }
    return (<>
      <PageHeader eyebrow="Identity & access" title={tr("身份与权限")} description={tr("租户隔离、角色权限与对象授权共同决定可见范围，所有管理操作写入审计链。")} actions={canManage ? <button className="button button-primary" onClick={() => setModalOpen(true)}><Plus size={15}/>{tr("添加成员")}</button> : <Badge tone="neutral">{tr("只读访问")}</Badge>}/>
      {members.error ? <ErrorState message={members.error} retry={members.reload}/> : null}
      <div className="grid-equal">
        <section className="card"><div className="card-header"><div><h2>{tr("租户成员")}</h2><p>{session?.tenant_id} · {allMembers.length}{tr("个成员")}</p></div><Badge tone="success">{tr("跨租户默认拒绝")}</Badge></div>{members.loading ? <Loading /> : <div className="table-wrap"><table><thead><tr><th>{tr("成员")}</th><th>{tr("角色")}</th><th>{tr("状态")}</th></tr></thead><tbody>{allMembers.map((member) => <tr key={member.user.id}><td><div className="cell-title">{member.user.display_name}</div><div className="cell-sub">{member.user.email}</div></td><td><Badge tone={member.membership.roles.includes("owner") ? "purple" : "neutral"}>{member.membership.roles.join(", ")}</Badge></td><td><StatusBadge status={member.membership.status}/></td></tr>)}</tbody></table></div>}</section>
        <section className="card"><div className="card-header"><div><h2>{tr("认证方式")}</h2><p>{tr("本地会话与企业单点登录")}</p></div><KeyRound size={18} color="var(--muted)"/></div><div className="card-body" style={{ display: "grid", gap: 14 }}><div className="role-row"><span className="role-icon"><UserCog size={16}/></span><div><strong>{tr("本地账号")}</strong><p>{tr("PBKDF2-SHA256 密码哈希 · 8 小时会话 · 可撤销")}</p></div><Badge tone="success">{tr("可用")}</Badge></div><div className="role-row"><span className="role-icon"><ShieldCheck size={16}/></span><div><strong>OIDC / SSO</strong><p>{oidc.error ?? (!oidc.data ? tr("正在读取认证配置…") : oidc.data.configured ? oidc.data.issuer : tr("尚未配置 OIDC"))}</p></div><Badge tone={oidc.data?.configured ? "warning" : "neutral"}>{!oidc.data ? tr("未知") : oidc.data.configured ? tr("待联调") : tr("未配置")}</Badge></div><p className="form-hint">{tr("可信代理模式仅用于受信任入口；生产环境必须配置独立认证服务。")}</p></div></section>
      </div>
      <section className="card" style={{ marginTop: 20 }}><div className="card-header"><div><h2>{tr("角色能力")}</h2><p>{tr("v1 将成员、租户、审批管理限定为 owner，不通过对象授权转授")}</p></div><Crown size={18} color="var(--muted)"/></div><div className="card-body role-list">{roles.map((role) => <div className="role-row" key={role.name}><span className="role-icon">{role.name === "agent" ? <ShieldCheck size={16}/> : <Users size={16}/>}</span><div><strong>{role.name}</strong><p>{role.description}</p></div>{role.name === "owner" ? <Badge tone="purple">{tr("人类专属")}</Badge> : null}</div>)}</div></section>
      <div className="notice" style={{ marginTop: 18 }}><ShieldCheck size={17}/><span>{tr("PostgreSQL RLS 已提供迁移与租户上下文接线；OpenFGA / OPA 尚未接入。启用 RLS 前必须使用非超级用户、非 BYPASSRLS 数据库角色。")}</span></div>
      <Modal open={modalOpen} title={tr("添加租户成员")} onClose={() => setModalOpen(false)}><form onSubmit={invite}><div className="modal-body">{formError ? <div className="error-state">{formError}</div> : null}<div className="form-field"><label>{tr("显示名称")}</label><input name="name" required placeholder={tr("例如：王测试")}/></div><div className="form-field"><label>{tr("邮箱")}</label><input name="email" type="email" required placeholder="name@company.com"/></div><div className="form-field"><label>{tr("角色")}</label><select name="role">{roles.filter((role) => role.name !== "owner").map((role) => <option key={role.name} value={role.name}>{role.name} · {role.description}</option>)}</select></div><p className="form-hint">{tr("成员创建后由管理员在 API 中设置初始密码；不会通过邮件泄露凭据。")}</p></div><div className="modal-footer"><button type="button" className="button button-secondary" onClick={() => setModalOpen(false)}>{tr("取消")}</button><button className="button button-primary" disabled={saving}>{saving ? tr("正在添加…") : tr("添加成员")}</button></div></form></Modal>
    </>);
}
