"use client";
import { askConfirm } from "@testos/ui/decision";
import { translate as tr, useLocale } from "@/lib/i18n";
import Link from "next/link";
import { useState } from "react";
import { hasRole, useAuth } from "@/components/providers";
import { PageHeader, ErrorState, Loading, Modal, formatTime } from "@/components/ui";
import { useData } from "@/lib/use-data";
import { request } from "@/lib/api";
import type { ExecutionNode } from "@/lib/types";
export default function NodesPage() {
    useLocale();
    const { session } = useAuth();
    const { data, loading, error, reload } = useData<ExecutionNode[]>("/execution-nodes", [], 5000);
    const [open, setOpen] = useState(false);
    const [busy, setBusy] = useState(false);
    const [message, setMessage] = useState("");
    const manage = hasRole(session?.roles ?? [], ["owner", "admin"]);
    async function configure(node: ExecutionNode) { setBusy(true); setMessage(""); try {
        await request("/execution-nodes", session?.access_token, { method: "PUT", body: JSON.stringify({ id: node.id, name: node.name, enabled: !node.attached || !node.enabled }) });
        reload();
        setMessage(node.attached && node.enabled ? tr("节点已停用，不再启动新任务；已启动任务继续完成。") : tr("节点已接入并启用。"));
    }
    catch (e) {
        setMessage(String(e));
    }
    finally {
        setBusy(false);
    } }
    async function detach(node: ExecutionNode) { if (!await askConfirm(tr("解除 {0} 与当前空间的接入关系？历史记录保留，机器继续运行。", [node.name]), tr("解除接入"), true))
        return; setBusy(true); try {
        await request(`/execution-nodes/${encodeURIComponent(node.id)}`, session?.access_token, { method: "DELETE" });
        reload();
        setMessage(tr("已解除节点接入，历史记录保留。"));
    }
    catch (e) {
        setMessage(String(e));
    }
    finally {
        setBusy(false);
    } }
    async function add(e: React.FormEvent<HTMLFormElement>) { e.preventDefault(); const f = new FormData(e.currentTarget); setBusy(true); setMessage(""); try {
        await request("/execution-nodes", session?.access_token, { method: "PUT", body: JSON.stringify({ id: String(f.get("id")), name: String(f.get("name")), enabled: true }) });
        setOpen(false);
        reload();
        setMessage(tr("节点记录已保存。机器上报心跳后会显示在线。"));
    }
    catch (e) {
        setMessage(String(e));
    }
    finally {
        setBusy(false);
    } }
    return <><PageHeader title={tr("执行节点")} description={tr("管理测试实际运行的机器，以及当前空间对这些机器的使用关系。")} actions={<div style={{ display: "flex", gap: 8 }}><Link href="/drivers" className="button button-secondary">{tr("驱动中心")}</Link>{manage ? <button className="button button-primary" onClick={() => setOpen(true)}>{tr("接入节点")}</button> : null}</div>}/>{error ? <ErrorState message={error} retry={reload}/> : null}{message ? <p className="notice" role="status">{message}</p> : null}{loading ? <Loading /> : data.map(n => <section className="card" key={n.id} style={{ marginBottom: 20 }}><div className="card-header"><h2>{n.name}</h2><strong>{n.online ? tr("在线") : tr("等待上线")} · {n.attached ? n.enabled ? tr("已接入") : tr("已停用") : tr("尚未接入当前空间")}</strong></div><div className="card-body"><p>{n.id} · {n.platform ?? tr("系统尚未上报")}{tr("· 最近心跳：")}{n.heartbeat_at ? formatTime(n.heartbeat_at) : tr("尚未收到")}</p><p>{tr("当前空间已配置")}{n.connections.length}{tr("个驱动连接。")}</p><h3>{tr("机器已安装的适配器与引擎")}</h3>{n.drivers.length ? <ul>{n.drivers.map(d => <li key={d.manifest.id}>{d.manifest.name}{tr("· 适配器")}{d.manifest.version} · {d.probe.available ? d.probe.version ?? tr("引擎已检测到") : tr("默认引擎不可用")}</li>)}</ul> : <p>{tr("等待节点上报已安装的适配器。")}</p>}{manage ? <div style={{ display: "flex", gap: 8 }}><button className="button button-secondary" disabled={busy} onClick={() => void configure(n)}>{!n.attached ? tr("接入当前空间") : n.enabled ? tr("停用节点") : tr("启用节点")}</button>{n.attached ? <button className="button button-secondary" disabled={busy || n.connections.length > 0} title={n.connections.length ? tr("请先移除此节点的驱动连接") : tr("解除当前空间接入")} onClick={() => void detach(n)}>{tr("解除接入")}</button> : null}</div> : null}<p className="form-hint">{tr("停用影响此空间后续任务，不终止已启动的任务，也不关闭远程机器。硬件设备信息尚未接入。")}</p></div></section>)}
 <section className="card"><div className="card-header"><h2>{tr("如何增加执行机器？")}</h2></div><div className="card-body"><ol><li>{tr("在目标机器部署 TestOS Worker 和所需的驱动包，配置可访问的数据库与目标授权。")}</li><li>{tr("设置唯一的 TESTOS_NODE_ID，启动 testos-worker。")}</li><li>{tr("点击“接入节点”，填写同一个节点标识。也可以先登记、后部署机器。")}</li><li>{tr("收到真实心跳后，回到驱动中心，为该节点添加驱动连接并自检。")}</li></ol><p>{tr("节点记录不会自动创建服务器；上线状态始终来自真实 Worker 心跳。")}</p></div></section>
 <Modal open={open} title={tr("接入执行节点")} onClose={() => setOpen(false)}><form onSubmit={add}><div className="modal-body"><div className="form-field"><label htmlFor="node-id">{tr("节点标识")}</label><input id="node-id" name="id" pattern="[a-zA-Z0-9][a-zA-Z0-9_.-]*" maxLength={128} required placeholder="lab-worker-01"/><p className="form-hint">{tr("必须与目标机器的 TESTOS_NODE_ID 一致。")}</p></div><div className="form-field"><label htmlFor="node-name">{tr("显示名称")}</label><input id="node-name" name="name" maxLength={128} required placeholder={tr("实验室测试机")}/></div>{message ? <p role="alert">{message}</p> : null}</div><div className="modal-footer"><button type="button" className="button button-secondary" onClick={() => setOpen(false)}>{tr("取消")}</button><button className="button button-primary" disabled={busy}>{tr("保存节点")}</button></div></form></Modal></>;
}
