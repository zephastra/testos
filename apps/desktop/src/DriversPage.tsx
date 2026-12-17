import { DriverCenter, DriverDialog } from "@testos/features/catalog";
import { useState } from "react";
import { FileCheck2, Server } from "lucide-react";
import { translate as tr } from "@/lib/i18n";
import { type Row, Raw, call } from "./desktopRuntime";
import {DriverLibrary} from "@testos/features/centers";
import type { DesktopContext } from "./useDesktop";
export function DriversPage({ ui }: { ui: DesktopContext }) {
  const { t, p, team, run, open, plan } = ui;

  const [selected, select] = useState<string>();
  const [tab, setTab] = useState("tests");
  const groups = new Map<string, Row[]>();
  for (const c of p?.suitePlan?.cases ?? []) {
    const cases = groups.get(c.driver) ?? [];
    cases.push(c);
    groups.set(c.driver, cases);
  }
  const cases = selected ? groups.get(selected) : undefined;
  const time = (rows: Row[]) =>
    Array.from(
      new Set(
        rows.map((c) => (c.timeout_seconds ? c.timeout_seconds + " s" : "—")),
      ),
    ).join(", ");
  const files = (rows: Row[]) =>
    rows.flatMap((c) => (c.tests?.length ? c.tests : [c.test]));
  const planned = t("计划中", "Planned");
  const filesLabel = t("测试文件", "Test files"),
    limit = t("每轮时限", "Timeout per run");
  return (
    <><DriverLibrary scope={"desktop:"+(ui.root||"local")} port={req=>call("ui_tour",req)} create={()=>ui.visit("new")} manage={()=>team("/drivers")}/>
    <DriverCenter
      title={tr("驱动中心")}
      description={t(
        "本地执行计划，不代表驱动已通过自检。",
        "Local plan only. Driver health has not been verified.",
      )}
      actions={open}
      metrics={[
        [t("计划驱动", "Planned drivers"), groups.size],
        [t("计划入口", "Entries"), p?.suitePlan?.cases.length ?? 0],
        [filesLabel, new Set(files(p?.suitePlan?.cases ?? [])).size],
      ]}
      columns={[filesLabel, limit]}
      empty={{
        title: t("暂无计划驱动", "No planned drivers"),
        description: t(
          "打开项目查看可识别的测试入口。",
          "Open a project to inspect test entries.",
        ),
      }}
      rows={Array.from(groups, ([id, list]) => ({
        id,
        name: id,
        description: p?.project,
        state: planned,
        version: files(list).length,
        capacity: time(list),
      }))}
      select={(id) => {
        select(id);
        setTab("tests");
      }}
    >
      {p?.suitePlan?.runtime && <p>Python · {p.suitePlan.runtime.python}</p>}
      {p && (
        <Raw data={p.environment} title={t("本机环境", "Local environment")} />
      )}
      {cases && selected && (
        <DriverDialog
          name={selected}
          description={p?.project}
          state={planned}
          summary={[
            [filesLabel, files(cases).length],
            [limit, time(cases)],
            [t("计划入口", "Entries"), cases.length],
          ]}
          tabs={[
            { id: "tests", label: filesLabel, Icon: FileCheck2 },
            {
              id: "environment",
              label: t("本机环境", "Local environment"),
              Icon: Server,
            },
          ]}
          tab={tab}
          onChange={setTab}
          onClose={() => select(undefined)}
        >
          {tab === "tests" ? (
            <ul>
              {cases.map((c, i) => (
                <li key={i}>
                  {files([c]).join(", ")} · {time([c])}
                </li>
              ))}
            </ul>
          ) : (
            <pre>{JSON.stringify(p?.environment, null, 2)}</pre>
          )}
        </DriverDialog>
      )}
    </DriverCenter></>
  );
}
