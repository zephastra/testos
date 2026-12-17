"use client";
import { type ReactNode as Node, type ComponentProps } from "react";
import { Loading, EmptyState } from "@testos/ui";
import { translate as tr, useLocale } from "@testos/i18n";
import { Network } from "lucide-react";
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
export { DriverCenter } from "./driver-center";
export { DriverDialog } from "./driver-dialog";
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
      <div className="pc-asset-actions">{header.actions}</div>
      <div className="toolbar">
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
