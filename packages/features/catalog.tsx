"use client";
import { type ReactNode as Node, type ComponentProps } from "react";
import { Modal, Loading, EmptyState } from "@testos/ui";
import { translate as tr, useLocale } from "@testos/i18n";
import { Layers, Network, ShieldCheck, type LucideIcon } from "lucide-react";
import { Records, SectionHeader } from "./panels";

type Header = Omit<ComponentProps<typeof SectionHeader>, "area" | "eyebrow">;
type Base = Header & { loading?: boolean; notice?: Node; children?: Node };
type Entry = {
  id: string;
  name: Node;
  description?: Node;
  state: Node;
  action?: Node;
};
type Driver = Entry & { version: Node; capacity: Node };
export function DriverCenter({
  metrics,
  rows,
  columns,
  empty,
  select,
  loading,
  notice,
  children,
  ...header
}: Base & {
  metrics: [string, number][];
  rows: Driver[];
  columns: [string, string];
  empty: ComponentProps<typeof EmptyState>;
  select: (id: string) => void;
}) {
  useLocale();
  return (
    <div data-page="drivers">
      <SectionHeader area="drivers" {...header} />
      <div className="metrics" style={{ marginBottom: 20 }}>
        {metrics.map(([name, count]) => (
          <div key={name} className="metric-card">
            <p>{name}</p>
            <div className="metric-value">{count}</div>
          </div>
        ))}
      </div>
      {notice}
      {loading ? (
        <Loading />
      ) : (
        <div className="card">
          {!rows.length ? (
            <EmptyState {...empty} />
          ) : (
            <Records
              columns={[tr("驱动与用途"), tr("状态"), ...columns, tr("操作")]}
            >
              {rows.map((d) => (
                <tr key={d.id}>
                  <td>
                    <strong>{d.name}</strong>
                    <div className="cell-sub">{d.description}</div>
                  </td>
                  <td>{d.state}</td>
                  <td>{d.version}</td>
                  <td>{d.capacity}</td>
                  <td>
                    <button
                      className="button button-secondary"
                      onClick={() => select(d.id)}
                    >
                      {tr("查看详情")}
                    </button>
                  </td>
                </tr>
              ))}
            </Records>
          )}
        </div>
      )}
      {children}
    </div>
  );
}
export function DriverDialog({
  name,
  state,
  description,
  summary,
  tabs,
  tab,
  onChange,
  onClose,
  children,
}: {
  name: string;
  state: Node;
  description: Node;
  summary: [string, Node][];
  tabs: { id: string; label: string; Icon: LucideIcon }[];
  tab: string;
  onChange: (key: string) => void;
  onClose: () => void;
  children: Node;
}) {
  useLocale();
  return (
    <Modal
      open
      title={tr("驱动详情")}
      className="driver-detail-modal"
      onClose={onClose}
    >
      <div className="driver-detail-hero">
        <div className="driver-detail-icon">
          <Layers size={26} />
        </div>
        <div className="driver-detail-heading">
          <div>
            <h2>{name}</h2>
            {state}
          </div>
          <p>{description}</p>
        </div>
      </div>
      <div className="driver-detail-summary">
        {summary.map(([label, value]) => (
          <div key={label}>
            <span>{label}</span>
            <strong className="driver-detail-kind">{value}</strong>
          </div>
        ))}
      </div>
      <div
        className="driver-detail-tabs"
        role="tablist"
        aria-label={tr("驱动详情分类")}
      >
        {tabs.map(({ id, label, Icon }) => (
          <button
            key={id}
            id={`driver-tab-${id}`}
            role="tab"
            aria-selected={tab === id}
            aria-controls="driver-detail-panel"
            className={tab === id ? "active" : ""}
            onClick={() => onChange(id)}
          >
            <Icon size={16} />
            {label}
          </button>
        ))}
      </div>
      <div
        className="driver-detail-content"
        id="driver-detail-panel"
        role="tabpanel"
        aria-labelledby={`driver-tab-${tab}`}
      >
        {children}
      </div>
      <div className="driver-detail-footer">
        <span>
          <ShieldCheck size={14} />
          {tr("历史报告与证据始终保留")}
        </span>
        <button className="button button-secondary" onClick={onClose}>
          {tr("关闭")}
        </button>
      </div>
    </Modal>
  );
}
export function Projects({
  groups,
  loading,
  notice,
  children,
  ...header
}: Base & {
  groups: {
    id: string;
    name: string;
    state: Node;
    projects: { id: string; name: string; action: Node }[];
  }[];
}) {
  useLocale();
  return (
    <div data-page="projects">
      <SectionHeader area="projects" {...header} />
      {notice}
      {loading ? (
        <Loading />
      ) : (
        <div className="workspace-grid">
          {groups.map((g) => (
            <section className="card workspace-card" key={g.id}>
              <div className="workspace-head">
                <span className="workspace-icon">
                  <Network size={19} />
                </span>
                <div>
                  <h3>{g.name}</h3>
                  <p>
                    {g.id} · {g.projects.length}
                    {tr("个项目")}
                  </p>
                </div>
                {g.state}
              </div>
              {g.projects.map((p) => (
                <div className="project-row" key={p.id}>
                  <strong>{p.name}</strong>
                  <span>{p.id}</span>
                  {p.action}
                </div>
              ))}
            </section>
          ))}
        </div>
      )}
      {children}
    </div>
  );
}
export function Assets<K extends string>({
  tabs,
  active,
  onChange,
  tools,
  rows,
  columns,
  loading,
  notice,
  empty,
  children,
  ...header
}: Base & {
  tabs: Record<K, string>;
  active: K;
  onChange: (key: K) => void;
  tools: Node;
  rows: Entry[];
  columns: [string, string, string];
  empty: string;
}) {
  useLocale();
  return (
    <div data-page="assets">
      <SectionHeader area="assets" {...header} />
      <div className="toolbar">
        {(Object.keys(tabs) as K[]).map((key) => (
          <button
            className={`button ${active === key ? "button-primary" : "button-secondary"}`}
            key={key}
            aria-pressed={active === key}
            onClick={() => onChange(key)}
          >
            {tabs[key]}
          </button>
        ))}
        {tools}
      </div>
      {notice}
      {loading ? (
        <Loading />
      ) : (
        <div className="card">
          {rows.length ? (
            <Records columns={[...columns, tr("操作")]}>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td>
                    {r.id}
                    <div className="cell-sub">{r.description}</div>
                  </td>
                  <td>{r.name}</td>
                  <td>{r.state}</td>
                  <td>{r.action}</td>
                </tr>
              ))}
            </Records>
          ) : (
            <EmptyState
              title={tr("暂无{0}", [tabs[active]])}
              description={empty}
            />
          )}
        </div>
      )}
      {children}
    </div>
  );
}
export function History({
  loading,
  notice,
  rows,
  empty,
  children,
  ...header
}: Base & {
  rows: (Entry & {
    run: Node;
    time: string;
    execution?: Node;
    validity?: Node;
    decision?: Node;
  })[];
  empty: string;
}) {
  useLocale();
  return (
    <div data-page="history">
      <SectionHeader area="history" {...header} />
      {notice}
      {loading ? (
        <Loading />
      ) : (
        <div className="card">
          {!rows.length ? (
            <EmptyState title={tr("暂无运行记录")} description={empty} />
          ) : (
            <Records
              columns={[
                "运行 ID",
                "场景",
                "执行状态",
                "有效性",
                "测试结论",
                "发布决策",
                "开始时间",
              ].map((k) => tr(k))}
            >
              {rows.map((r) => (
                <tr key={r.id}>
                  <td>
                    {r.run}
                    <div className="cell-sub">{r.description}</div>
                  </td>
                  <td className="cell-title">{r.name}</td>
                  <td>{r.execution ?? "—"}</td>
                  <td>{r.validity ?? "—"}</td>
                  <td>{r.state}</td>
                  <td>{r.decision ?? "—"}</td>
                  <td className="cell-muted">{r.time}</td>
                </tr>
              ))}
            </Records>
          )}
        </div>
      )}
      {children}
    </div>
  );
}
