"use client";
import { translate as tr, useLocale } from "@/lib/i18n";
import { useState } from "react";
import { Modal } from "@/components/ui";
import { request } from "@/lib/api";
import type { DriverInfo, DriverConnection, ExecutionNode, DriverCheck } from "@/lib/types";
export function DriverWizard({ driverId, packages, nodes, token, onClose, onSaved, initial }: {
    driverId?: string;
    packages: DriverInfo[];
    nodes: ExecutionNode[];
    token?: string;
    onClose: () => void;
    onSaved: () => void;
    initial?: DriverConnection;
}) {
    useLocale();
    const [step, setStep] = useState(initial ? 2 : 0);
    const [driver, setDriver] = useState(initial?.driver_id ?? driverId ?? "");
    const [node, setNode] = useState(initial?.node_id ?? "");
    const [version, setVersion] = useState(initial?.version ?? "");
    const [path, setPath] = useState(initial?.configuration.executable_path ?? "");
    const [saved, setSaved] = useState<DriverConnection | null>(null);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState("");
    const [checkMessage, setCheckMessage] = useState("");
    const selected = packages.find(p => p.manifest.id === driver);
    const selectedNode = nodes.find(n => n.id === node);
    const availableVersions = Array.from(new Set(selected?.nodes.filter(n => n.id === node).map(n => n.manifest_version) ?? []));
    const validVersion = availableVersions.includes(version) ? version : availableVersions[0] ?? "";
    const candidates = nodes.filter(n => n.attached && selected?.nodes.some(l => l.id === n.id) && (!!initial || !n.connections.some(c => c.driver_id === driver)));
    async function save() { setBusy(true); setError(""); try {
        const result = await request<DriverConnection>("/driver-connections", token, { method: "POST", body: JSON.stringify({ driver_id: driver, node_id: node, version: validVersion, configuration: path.trim() ? { executable_path: path.trim() } : {} }) });
        setSaved(result);
        setCheckMessage("");
        setStep(3);
        onSaved();
    }
    catch (e) {
        setError(String(e));
    }
    finally {
        setBusy(false);
    } }
    async function check() { if (!saved)
        return; setBusy(true); setError(""); setCheckMessage(tr("正在节点上真实启动引擎…")); try {
        const result = await request<DriverConnection>(`/driver-connections/${saved.id}/actions`, token, { method: "POST", body: JSON.stringify({ action: "check" }) });
        let task = await request<DriverCheck>(`/driver-checks/${result.task_id}`, token);
        for (let i = 0; i < 40 && task.status === "PENDING"; i++) {
            await new Promise(r => setTimeout(r, 1000));
            task = await request<DriverCheck>(`/driver-checks/${result.task_id}`, token);
        }
        setCheckMessage(task.result?.reason ?? tr("自检仍在运行，可在驱动详情查看状态。"));
        setSaved({ ...result, status: task.status === "SUCCEEDED" ? "READY" : task.status === "FAILED" ? "FAILED" : "CHECKING", probe: task.result });
        onSaved();
    }
    catch (e) {
        setError(String(e));
    }
    finally {
        setBusy(false);
    } }
    async function enable() { if (!saved)
        return; setBusy(true); setError(""); try {
        await request(`/driver-connections/${saved.id}/actions`, token, { method: "POST", body: JSON.stringify({ action: "enable" }) });
        onSaved();
        onClose();
    }
    catch (e) {
        setError(String(e));
    }
    finally {
        setBusy(false);
    } }
    return <Modal open title={initial ? tr("配置或升级驱动") : tr("添加测试驱动")} onClose={() => { if (!busy)
        onClose(); }}><div className="modal-body"><p className="form-hint">{[tr("选择适配器"), tr("选择执行节点"), tr("配置引擎"), tr("自检并启用")].map((s, i) => <span key={s} style={{ fontWeight: step === i ? 700 : 400, color: step === i ? "#4f46e5" : undefined }}>{i + 1}. {s}{i < 3 ? " → " : ""}</span>)}</p>
 {step === 0 ? <><h3>{tr("接入哪一种测试能力？")}</h3>{packages.filter(p => p.nodes.length > 0).map(p => <label key={p.manifest.id} className="notice" style={{ display: "block", marginBottom: 12, cursor: "pointer" }}><input type="radio" name="driver" checked={driver === p.manifest.id} onChange={() => { setDriver(p.manifest.id); setNode(""); setVersion(""); }}/> <strong>{p.manifest.name}</strong><p>{p.manifest.engine} · {p.manifest.kinds.join("、")} · {p.nodes.length}{tr("个节点已安装适配器")}</p></label>)}<p className="form-hint">{tr("这里列出节点已安装并上报的适配器。新增测试工具，需要先在节点部署对应的驱动包。")}</p>{!packages.some(p => p.nodes.length) ? <p>{tr("暂无可接入的适配器，请先接入执行节点。")}</p> : null}</> : null}
 {step === 1 ? <><h3>{tr("在哪里运行")}{selected?.manifest.name}？</h3><label htmlFor="driver-node">{tr("执行节点")}</label><select id="driver-node" value={node} onChange={e => { setNode(e.target.value); setVersion(""); }}><option value="">{tr("请选择节点")}</option>{candidates.map(n => <option key={n.id} value={n.id}>{n.name} · {n.online ? tr("在线") : tr("离线，可先保存配置")}{!n.enabled ? tr(" · 已停用") : ""}</option>)}</select>{!candidates.length ? <p>{tr("没有可新增的节点：已接入的连接请在驱动详情配置；增加机器请先前往“执行节点”接入。")}</p> : null}<p className="form-hint">{tr("增加一台执行机器无需创建新的驱动类型。")}</p></> : null}
 {step === 2 ? <><h3>{selected?.manifest.name} · {selectedNode?.name ?? node}</h3>{initial ? <p>{tr("当前接入版本：")}{initial.version}{tr("。保存配置会停用此连接，并要求重新自检；排队任务的旧绑定将失效。")}</p> : null}<div className="form-field"><label htmlFor="adapter-version">{tr("适配器版本")}</label><select id="adapter-version" value={validVersion} onChange={e => setVersion(e.target.value)}>{availableVersions.map(v => <option key={v} value={v}>{v}</option>)}</select><p className="form-hint">{tr("只显示该节点实际安装的版本。升级驱动包后，这里会出现节点上报的新版本。")}</p></div><div className="form-field"><label htmlFor="engine-path">{tr("引擎可执行文件路径（可选）")}</label><input id="engine-path" value={path} onChange={e => setPath(e.target.value)} placeholder={tr("留空使用节点默认引擎")}/><p className="form-hint">{tr("填写执行节点上的路径。引擎不存在时仍可保存，但无法通过自检和启用。")}</p></div></> : null}
 {step === 3 ? <><h3>{saved?.status === "READY" ? tr("自检通过，可以启用") : tr("配置已保存")}</h3><p>{selected?.manifest.name} · {node}{tr("· 版本")}{saved?.version}</p><p>{tr("当前尚未接收新任务。自检通过后，再启用此连接。")}</p>{checkMessage ? <p className="notice" role="status">{checkMessage}</p> : null}<button className="button button-secondary" disabled={busy || !selectedNode?.online || saved?.status === "CHECKING"} onClick={() => void check()}>{tr("运行引擎自检")}</button>{!selectedNode?.online ? <p>{tr("节点离线，请上线后在驱动详情继续自检。")}</p> : null}</> : null}
 {error ? <p role="alert" className="error-state">{error}</p> : null}</div><div className="modal-footer"><button className="button button-secondary" disabled={busy} onClick={onClose}>{saved ? tr("保留配置，稍后继续") : tr("取消")}</button>{step > 0 && step < 3 && !initial ? <button className="button button-secondary" disabled={busy} onClick={() => setStep(step - 1)}>{tr("上一步")}</button> : null}{step < 2 ? <button className="button button-primary" disabled={busy || (step === 0 ? !driver : !node)} onClick={() => setStep(step + 1)}>{tr("下一步")}</button> : step === 2 ? <button className="button button-primary" disabled={busy || !validVersion} onClick={() => void save()}>{tr("保存配置")}</button> : <button className="button button-primary" disabled={busy || saved?.status !== "READY" || !selectedNode?.enabled} onClick={() => void enable()}>{tr("启用并完成")}</button>}</div></Modal>;
}
