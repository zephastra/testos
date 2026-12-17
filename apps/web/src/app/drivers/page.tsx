"use client";
import { DriverLibrary } from "@testos/features/centers";
import { localPort } from "../regressions/ui-port";
import { useRouter } from "next/navigation";
import { DriverCenter } from "@testos/features/catalog";
import { translate as tr, useLocale } from "@/lib/i18n";
import Link from "next/link";
import { useState } from "react";
import { hasRole, useAuth } from "@/components/providers";
import { ErrorState, Modal } from "@/components/ui";
import { DriverDetail } from "@/components/driver-detail";
import { DriverWizard } from "@/components/driver-wizard";
import { useData } from "@/lib/use-data";
import { request } from "@/lib/api";
import type {
  DriverInfo,
  DriverCheck,
  DriverSettings,
  DriverConnection,
  ExecutionNode,
  DriverImpact,
} from "@/lib/types";
const labels: Record<string, string> = {
  get READY() {
    return tr("可用");
  },
  get DISABLED() {
    return tr("已停用");
  },
  get CHECKING() {
    return tr("自检中");
  },
  get NEEDS_CONFIGURATION() {
    return tr("待配置");
  },
  get DRAFT() {
    return tr("待自检");
  },
  get FAILED() {
    return tr("自检失败");
  },
  get REMOVED() {
    return tr("已移除");
  },
};
export default function DriversPage() {
  useLocale();
  const { session } = useAuth();
  const router=useRouter();
  const scope=JSON.stringify(["workflow",session?.tenant_id,session?.principal_id]);
  const token = session?.access_token;
  const { data, loading, error, reload } = useData<DriverInfo[]>(
    "/drivers",
    [],
    5000,
    true,
  );
  const packages = useData<DriverInfo[]>("/driver-packages", [], 5000);
  const nodes = useData<ExecutionNode[]>("/execution-nodes", [], 5000);
  const [wizard, setWizard] = useState<{
    initial?: DriverConnection;
  } | null>(null);
  const [detail, setDetail] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [remove, setRemove] = useState<{
    connection: DriverConnection;
    impact: DriverImpact;
  } | null>(null);
  const [ack, setAck] = useState(false);
  const manage = hasRole(session?.roles ?? [], ["owner", "admin"]);
  const selected = data.find((d) => d.manifest.id === detail);
  function refresh() {
    reload();
    packages.reload();
    nodes.reload();
  }
  async function action(c: DriverConnection, action: string) {
    setBusy(true);
    setMessage("");
    try {
      const result = await request<DriverConnection>(
        `/driver-connections/${c.id}/actions`,
        token,
        { method: "POST", body: JSON.stringify({ action }) },
      );
      if (action === "check") {
        let task = await request<DriverCheck>(
          `/driver-checks/${result.task_id}`,
          token,
        );
        for (let i = 0; i < 40 && task.status === "PENDING"; i++) {
          await new Promise((r) => setTimeout(r, 1000));
          task = await request<DriverCheck>(
            `/driver-checks/${result.task_id}`,
            token,
          );
        }
        setMessage(task.result?.reason ?? tr("自检仍在运行"));
      } else
        setMessage(
          action === "enable"
            ? tr("驱动连接已启用")
            : tr("已停用此连接，已启动任务继续执行"),
        );
      refresh();
    } catch (e) {
      setMessage(String(e));
    } finally {
      setBusy(false);
    }
  }
  async function inspect(c: DriverConnection) {
    setBusy(true);
    setMessage("");
    try {
      const affected = await request<DriverImpact>(
        `/drivers/${c.driver_id}/impact?node_id=${encodeURIComponent(c.node_id)}`,
        token,
      );
      setAck(false);
      setRemove({ connection: c, impact: affected });
    } catch (e) {
      setMessage(String(e));
    } finally {
      setBusy(false);
    }
  }
  async function removeConnection() {
    if (!remove) return;
    setBusy(true);
    try {
      await request(
        `/driver-connections/${remove.connection.id}/actions`,
        token,
        {
          method: "POST",
          body: JSON.stringify({ action: "remove", acknowledge: ack }),
        },
      );
      setRemove(null);
      setDetail(null);
      setMessage(tr("已从当前空间移除连接，历史报告与证据已保留。"));
      refresh();
    } catch (e) {
      setMessage(String(e));
    } finally {
      setBusy(false);
    }
  }
  async function saveSettings(
    e: React.FormEvent<HTMLFormElement>,
    d: DriverInfo,
  ) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true);
    try {
      const settings: DriverSettings = {
        enabled: f.get("enabled") === "on",
        limits: {
          max_duration_seconds: Number(f.get("duration")),
          max_concurrency: Number(f.get("concurrency")),
          max_parallel_runs: Number(f.get("parallel")),
        },
      };
      await request(`/drivers/${d.manifest.id}/settings`, token, {
        method: "PUT",
        body: JSON.stringify(settings),
      });
      setMessage(tr("驱动限额已保存"));
      refresh();
    } catch (e) {
      setMessage(String(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <DriverLibrary paired key={scope} scope={scope} port={hasRole(session?.roles??[],["operator","owner","admin"])?localPort:undefined} create={()=>router.push("/new-test")}/>
      <DriverCenter
        title={tr("驱动中心")}
        description={tr("为当前空间接入测试能力，管理配置、版本和使用状态。")}
        actions={
          <div style={{ display: "flex", gap: 8 }}>
            <Link className="button button-secondary" href="/execution-nodes">
              {tr("执行节点")}
            </Link>
            {manage ? (
              <button
                className="button button-primary"
                onClick={() => {
                  setDetail(null);
                  setWizard({});
                }}
              >
                {tr("添加驱动")}
              </button>
            ) : null}
          </div>
        }
        metrics={[
          [tr("已接入驱动"), data.length],
          [
            tr("可用驱动"),
            data.filter((d) => d.availability === "READY").length,
          ],
          [
            tr("待处理"),
            data.filter((d) => !["READY", "DISABLED"].includes(d.availability))
              .length,
          ],
        ]}
        loading={loading}
        notice={
          <>
            {error ? <ErrorState message={error} retry={reload} /> : null}
            {message ? (
              <p className="notice" role="status">
                {message}
              </p>
            ) : null}
          </>
        }
        empty={{
          title: tr("尚未接入测试驱动"),
          description: tr(
            "点击“添加驱动”，选择适配器、执行节点并配置引擎。可以先保存配置，稍后完成自检。",
          ),
        }}
        columns={[tr("接入版本"), tr("可用连接")]}
        select={setDetail}
        rows={data.map((d) => ({
          id: d.manifest.id,
          name: d.manifest.name,
          description: (
            <>
              {d.manifest.engine} ·{" "}
              {d.manifest.kinds
                .map((k) =>
                  k === "performance"
                    ? tr("性能测试")
                    : k === "browser"
                      ? tr("浏览器功能测试")
                      : k,
                )
                .join("、")}
            </>
          ),
          state: labels[d.availability] ?? d.availability,
          version: Array.from(
            new Set(d.installations?.map((i) => i.version)),
          ).join("、"),
          capacity: (
            <>
              {d.installations?.filter((i) => i.usable).length ?? 0} /{" "}
              {d.installations?.length ?? 0}
            </>
          ),
        }))}
      />
      <p className="form-hint" style={{ marginTop: 20 }}>
        {tr(
          "添加驱动用于接入测试能力；增加执行机器请前往“执行节点”。驱动与引擎的详细状态位于详情中。",
        )}
      </p>
      {selected && !wizard && !remove ? (
        <DriverDetail
          key={selected.manifest.id}
          driver={selected}
          manage={manage}
          busy={busy}
          message={message}
          onClose={() => setDetail(null)}
          onConfigure={(c) => setWizard({ initial: c })}
          onAction={(c, verb) => void action(c, verb)}
          onRemove={(c) => void inspect(c)}
          onSave={(e, d) => void saveSettings(e, d)}
        />
      ) : null}
      {wizard ? (
        <DriverWizard
          key={wizard.initial?.id ?? "new"}
          initial={wizard.initial}
          packages={packages.data}
          nodes={nodes.data}
          token={token}
          onSaved={refresh}
          onClose={() => setWizard(null)}
        />
      ) : null}
      <Modal
        open={!!remove}
        title={tr("移除前的影响检查")}
        onClose={() => setRemove(null)}
      >
        {remove ? (
          <>
            <div className="modal-body">
              <p>
                {tr("从当前空间移除")}
                {remove.connection.driver_id}
                {tr("在")}
                {remove.connection.node_id}
                {tr("上的连接。")}
              </p>
              <p>
                {tr("关联场景")}
                {remove.impact.scenarios.length}
                {tr("个；排队任务")}
                {remove.impact.pending_runs.length}
                {tr("个；运行中任务")}
                {remove.impact.running_runs.length}
                {tr("个。")}
              </p>
              {remove.impact.scenarios.length ? (
                <details>
                  <summary>{tr("查看关联场景")}</summary>
                  <ul>
                    {remove.impact.scenarios.map((s) => (
                      <li key={s}>{s}</li>
                    ))}
                  </ul>
                </details>
              ) : null}
              <p>
                {tr("其他已启用连接：")}
                {remove.impact.other_connections}
                {tr("。历史运行")}
                {remove.impact.historical_runs}
                {tr("条、报告和证据会保留。")}
              </p>
              <p>
                {tr(
                  "此操作解除当前空间的使用关系，其他空间和节点上的系统驱动包保留。",
                )}
              </p>
              {remove.impact.pending_runs.length +
                remove.impact.running_runs.length >
              0 ? (
                <p role="alert">
                  {tr(
                    "请等待任务结束后再移除。停用连接不会终止已经启动的任务。",
                  )}
                </p>
              ) : null}
              <label>
                <input
                  type="checkbox"
                  checked={ack}
                  onChange={(e) => setAck(e.target.checked)}
                />
                {tr("我已了解关联场景可能无法继续运行")}
              </label>
              {message ? <p role="status">{message}</p> : null}
            </div>
            <div className="modal-footer">
              <button
                className="button button-secondary"
                onClick={() => setRemove(null)}
              >
                {tr("取消")}
              </button>
              <button
                className="button button-primary"
                disabled={
                  busy ||
                  !ack ||
                  remove.impact.pending_runs.length +
                    remove.impact.running_runs.length >
                    0
                }
                onClick={() => void removeConnection()}
              >
                {tr("确认移除")}
              </button>
            </div>
          </>
        ) : null}
      </Modal>
    </>
  );
}
