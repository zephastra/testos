"use client";
import { DriverDialog } from "@testos/features/catalog";
import { translate as tr, useLocale } from "@/lib/i18n";
import { useState } from "react";
import {
  Activity,
  CheckCircle2,
  ChevronRight,
  Code2,
  Power,
  RefreshCw,
  Server,
  Settings2,
  ShieldCheck,
  SlidersHorizontal,
  Trash2,
} from "lucide-react";
import { Badge } from "@/components/ui";
import type { DriverInfo, DriverConnection } from "@/lib/types";
const capabilityNames: Record<string, string> = {
  get cancellable() {
    return tr("执行取消");
  },
  get distributed() {
    return tr("分布式执行");
  },
  get screenshots() {
    return tr("页面截图");
  },
  get metrics() {
    return tr("性能指标");
  },
  get requires_target_authorization() {
    return tr("目标授权检查");
  },
};
const states: Record<string, string> = {
  get DRAFT() {
    return tr("等待自检");
  },
  get CHECKING() {
    return tr("正在自检");
  },
  get READY() {
    return tr("自检通过");
  },
  get FAILED() {
    return tr("需要处理");
  },
  get REMOVED() {
    return tr("已移除");
  },
};
const statusNames: Record<string, string> = {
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
};
type Props = {
  driver: DriverInfo;
  manage: boolean;
  busy: boolean;
  message: string;
  onClose: () => void;
  onConfigure: (c: DriverConnection) => void;
  onAction: (c: DriverConnection, action: string) => void;
  onRemove: (c: DriverConnection) => void;
  onSave: (e: React.FormEvent<HTMLFormElement>, d: DriverInfo) => void;
};
export function DriverDetail({
  driver,
  manage,
  busy,
  message,
  onClose,
  onConfigure,
  onAction,
  onRemove,
  onSave,
}: Props) {
  useLocale();
  const [tab, setTab] = useState("connections");
  const connections = driver.installations ?? [];
  const usable = connections.filter((c) => c.usable).length;
  const tone =
    driver.availability === "READY"
      ? "success"
      : driver.availability === "DISABLED"
        ? "neutral"
        : "warning";
  return (
    <DriverDialog
      name={driver.manifest.name}
      state={
        <Badge tone={tone}>
          {statusNames[driver.availability] ?? driver.availability}
        </Badge>
      }
      description={
        <>
          {driver.manifest.engine} / {driver.manifest.id}
        </>
      }
      onClose={onClose}
      tab={tab}
      onChange={setTab}
      summary={[
        [
          tr("执行连接"),
          <>
            {connections.length}
            <small>{tr("个节点")}</small>
          </>,
        ],
        [
          tr("当前可用"),
          <>
            {usable}
            <small>
              / {connections.length}
              {tr("个连接")}
            </small>
          </>,
        ],
        [
          tr("测试类型"),
          driver.manifest.kinds
            .map((k) =>
              k === "performance"
                ? tr("性能测试")
                : k === "browser"
                  ? tr("浏览器功能测试")
                  : k,
            )
            .join("、"),
        ],
      ]}
      tabs={[
        { id: "connections", label: tr("执行连接"), Icon: Server },
        { id: "settings", label: tr("运行设置"), Icon: SlidersHorizontal },
        { id: "capabilities", label: tr("能力与协议"), Icon: Code2 },
      ]}
    >
      {" "}
      {message ? (
        <div className="driver-feedback" role="status">
          <Activity size={16} />
          <span>{message}</span>
        </div>
      ) : null}
      {tab === "connections" ? (
        <>
          <div className="driver-section-heading">
            <div>
              <h3>{tr("已接入的执行节点")}</h3>
              <p>{tr("每个连接独立配置、自检与启停。")}</p>
            </div>
            <span>
              {connections.length}
              {tr("个连接")}
            </span>
          </div>
          {!driver.settings.enabled ? (
            <div className="driver-feedback driver-feedback-warning">
              <Power size={16} />
              <span>
                {tr("驱动已整体停用。可在“运行设置”中允许接收新任务。")}
              </span>
            </div>
          ) : null}
          <div className="driver-connection-list">
            {connections.map((c) => (
              <section className="driver-connection" key={c.id}>
                <header>
                  <div className="driver-node-identity">
                    <div className="driver-node-icon">
                      <Server size={20} />
                    </div>
                    <div>
                      <h4>{c.node_id}</h4>
                      <p>
                        <span
                          className={`driver-online-dot ${c.online ? "online" : ""}`}
                        />
                        {c.online ? tr("节点在线") : tr("节点离线")}
                        {!c.node_enabled ? tr(" · 节点已停用") : ""}
                      </p>
                    </div>
                  </div>
                  <Badge
                    tone={
                      c.usable
                        ? "success"
                        : c.status === "FAILED"
                          ? "danger"
                          : "neutral"
                    }
                  >
                    {c.usable
                      ? tr("可接收任务")
                      : !c.enabled
                        ? tr("连接未启用")
                        : tr("暂不可用")}
                  </Badge>
                </header>
                <dl className="driver-connection-fields">
                  <div>
                    <dt>{tr("适配器版本")}</dt>
                    <dd>
                      <span className="driver-version">v{c.version}</span>
                    </dd>
                  </div>
                  <div>
                    <dt>{tr("引擎版本")}</dt>
                    <dd>{c.probe?.version ?? tr("尚未检测")}</dd>
                  </div>
                  <div className="driver-path-field">
                    <dt>{tr("引擎位置")}</dt>
                    <dd>
                      {c.configuration.executable_path ? (
                        <code>{c.configuration.executable_path}</code>
                      ) : (
                        tr("使用节点默认引擎")
                      )}
                    </dd>
                  </div>
                </dl>
                <div
                  className={`driver-check-result ${c.status === "FAILED" ? "failed" : ""}`}
                >
                  <ShieldCheck size={17} />
                  <div>
                    <strong>{states[c.status] ?? c.status}</strong>
                    <p>
                      {c.probe?.reason ??
                        tr("保存配置后运行一次自检，验证引擎能够正常启动。")}
                    </p>
                  </div>
                </div>
                {manage ? (
                  <footer>
                    <div className="driver-connection-actions">
                      <button
                        className="button button-secondary"
                        disabled={busy}
                        onClick={() => onConfigure(c)}
                      >
                        <Settings2 size={14} />
                        {tr("配置 / 升级")}
                      </button>
                      <button
                        className="button button-secondary"
                        disabled={busy || !c.online || c.status === "CHECKING"}
                        onClick={() => onAction(c, "check")}
                      >
                        <RefreshCw
                          size={14}
                          className={c.status === "CHECKING" ? "spin" : ""}
                        />
                        {tr("自检")}
                      </button>
                      <button
                        className={`button ${c.enabled ? "button-secondary" : "button-primary"}`}
                        disabled={
                          busy ||
                          (!c.enabled &&
                            (c.status !== "READY" ||
                              !c.node_enabled ||
                              !c.online))
                        }
                        onClick={() =>
                          onAction(c, c.enabled ? "disable" : "enable")
                        }
                      >
                        <Power size={14} />
                        {c.enabled ? tr("停用连接") : tr("启用连接")}
                      </button>
                    </div>
                    <button
                      className="driver-remove-button"
                      disabled={busy}
                      onClick={() => onRemove(c)}
                    >
                      <Trash2 size={14} />
                      {tr("从空间移除")}
                    </button>
                  </footer>
                ) : null}
              </section>
            ))}
          </div>
        </>
      ) : null}
      {tab === "settings" ? (
        <form
          key={JSON.stringify(driver.settings)}
          onSubmit={(e) => onSave(e, driver)}
        >
          <div className="driver-section-heading">
            <div>
              <h3>{tr("执行策略")}</h3>
              <p>{tr("作用于当前空间的此类驱动，已启动任务继续执行。")}</p>
            </div>
          </div>
          <fieldset
            disabled={!manage || busy}
            className="driver-settings-fieldset"
          >
            <label className="driver-enable-setting">
              <div>
                <strong>{tr("允许接收新任务")}</strong>
                <span>{tr("关闭后，所有执行连接停止启动新任务。")}</span>
              </div>
              <input
                type="checkbox"
                name="enabled"
                defaultChecked={driver.settings.enabled}
              />
            </label>
            <div className="driver-limits-grid">
              <div className="form-field">
                <label htmlFor="limit-duration">{tr("最长执行时间")}</label>
                <div className="driver-input-unit">
                  <input
                    id="limit-duration"
                    name="duration"
                    type="number"
                    min="1"
                    max="3600"
                    defaultValue={driver.settings.limits.max_duration_seconds}
                    required
                  />
                  <span>{tr("秒")}</span>
                </div>
                <p>{tr("单次任务申请的执行时长上限。")}</p>
              </div>
              <div className="form-field">
                <label htmlFor="limit-vus">{tr("最大并发用户数")}</label>
                <div className="driver-input-unit">
                  <input
                    id="limit-vus"
                    name="concurrency"
                    type="number"
                    min="1"
                    max="1000"
                    defaultValue={driver.settings.limits.max_concurrency}
                    required
                  />
                  <span>{tr("用户")}</span>
                </div>
                <p>{tr("限制任务的负载规模。")}</p>
              </div>
              <div className="form-field">
                <label htmlFor="limit-parallel">{tr("同时运行上限")}</label>
                <div className="driver-input-unit">
                  <input
                    id="limit-parallel"
                    name="parallel"
                    type="number"
                    min="1"
                    max="10"
                    defaultValue={driver.settings.limits.max_parallel_runs}
                    required
                  />
                  <span>{tr("任务")}</span>
                </div>
                <p>{tr("当前空间此驱动的运行名额上限。")}</p>
              </div>
            </div>
            {manage ? (
              <div className="driver-settings-save">
                <button className="button button-primary" disabled={busy}>
                  <CheckCircle2 size={15} />
                  {tr("保存设置")}
                </button>
              </div>
            ) : (
              <p className="form-hint">
                {tr("只有空间管理员可以修改执行策略。")}
              </p>
            )}
          </fieldset>
        </form>
      ) : null}
      {tab === "capabilities" ? (
        <>
          <div className="driver-section-heading">
            <div>
              <h3>{tr("驱动能力")}</h3>
              <p>{tr("以下能力来自适配器声明。")}</p>
            </div>
          </div>
          <div className="driver-capabilities">
            {Object.entries(driver.manifest.capabilities ?? {})
              .filter(([, value]) => value)
              .map(([key]) => (
                <div key={key}>
                  <CheckCircle2 size={16} />
                  {capabilityNames[key] ?? key}
                </div>
              ))}
          </div>
          <details className="driver-schema">
            <summary>
              <Code2 size={16} />
              {tr("查看场景配置协议")}
              <ChevronRight size={15} />
            </summary>
            <pre>
              {JSON.stringify(driver.manifest.scenario_schema, null, 2)}
            </pre>
          </details>
        </>
      ) : null}
    </DriverDialog>
  );
}
