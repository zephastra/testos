import {useProjects} from "@testos/features/project-space";
import { Assets } from "@testos/features/catalog";
import { useState } from "react";
import { translate as tr } from "@/lib/i18n";
import { type Row, secondary, Raw } from "./desktopRuntime";
import type { DesktopContext } from "./useDesktop";
export function AssetsPage({ ui }: { ui: DesktopContext }) {
  const { t, p, team, open } = ui;

  const c=useProjects(); const [tab, setTab] = useState<"rules" | "tests">(c.category==="tests"?"tests":"rules");
  const rules = t("候选需求", "Requirements"),
    tests = t("测试文件", "Test files");
  const list: unknown[] = (p?.[tab] ?? []).filter((v:unknown)=>!c.query||JSON.stringify(v).toLowerCase().includes(c.query.toLowerCase()));
  return (
    <Assets
      tabs={{ rules, tests }}
      totals={{rules:p?.rules?.length,tests:p?.tests?.length}}
      active={tab}
      onChange={setTab}
      title={tr("测试资产")}
      description={
        p?.project ||
        t(
          "选择项目查看需求和测试文件",
          "Select a project to review rules and tests",
        )
      }
      actions={open}
      tools={ui.teams &&
        <button className={secondary} onClick={() => team("/test-design")}>
          {t("管理团队需求、用例与数据", "Manage team assets")}
        </button>
      }
      empty={t(
        "选择包含需求或测试文件的项目。",
        "Choose a project with requirements or tests.",
      )}
      columns={["#", tr("名称"), t("来源", "Source")]}
      rows={list.map((item, i) => {
        const r: Row =
          typeof item === "string" ? { path: item } : (item as Row);
        return {
          id: String(i + 1),
          name: r.text || r.path || r.file || r.name || "—",
          state:
            [r.source ?? r.driver, r.line].filter(Boolean).join(" · ") || "—",
          action: <Raw data={item} title={tr("查看详情")} />,
        };
      })}
    />
  );
}
