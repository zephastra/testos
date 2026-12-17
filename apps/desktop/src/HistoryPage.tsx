import { PerformanceSeries } from "@testos/features/performance-series";
import { TourArchive } from "@testos/features/ui-studio";
import { call } from "./desktopRuntime";
import { History } from "@testos/features/catalog";
import { translate as tr } from "@/lib/i18n";
import { ChevronRight } from "lucide-react";
import { StatusBadge } from "@/components/ui";
import { type Row } from "./desktopRuntime";
import type { DesktopContext } from "./useDesktop";
export function HistoryPage({ ui }: { ui: DesktopContext }) {
  const { t, start, show, run, tab } = ui;
  const issues = tab === 12;
  const rows = (start.history ?? []).filter((h: Row) =>
    !issues || h.result.gate !== "PASS"
  );

  return (
    <>
      {!issues && <TourArchive key={tab} port={req => call("ui_tour", req)} />}
      {tab === 5 && <PerformanceSeries />}
      <History
        title={tr(issues ? "问题中心" : tab === 11 ? "执行中心" : "测试报告")}
        description={
          (issues ? tr("需要复核的运行") : t("本地运行记录", "Local runs")) + " · " + rows.length
        }
        empty={t("暂无本地运行记录", "No local runs yet")}
        rows={rows.map((h: Row, i: number) => ({
          id: String(i),
          run: (
            <button
              className="drow"
              onClick={() =>
                h.result.root ? run("report", h.result) : show(h.result)
              }
            >
              {h.result.report || h.label}
              <ChevronRight size={16} />
            </button>
          ),
          name: h.label,
          state: <StatusBadge status={h.result.gate} />,
          time: h.time,
        }))}
      />
    </>
  );
}
