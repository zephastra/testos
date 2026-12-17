"use client";
import { History } from "@testos/features/catalog";
import { TourArchive } from "@testos/features/ui-studio";
import { useAuth, hasRole } from "@/components/providers";
import { localPort } from "../regressions/ui-port";
import { translate as tr, useLocale } from "@/lib/i18n";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Gauge, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { Badge, ErrorState, StatusBadge, formatTime } from "@/components/ui";
import { useData } from "@/lib/use-data";
import type { Run } from "@/lib/types";
export default function RunsPage() {
  useLocale();
  const path = usePathname();
  const { session } = useAuth();
  const issues = path === "/issues";
  const execution = path === "/execution";
  const { data, loading, error, reload } = useData<Run[]>("/runs", [], 5000);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("ALL");
  const filtered = useMemo(
    () =>
      data.filter(
        (run) =>
          (!issues || (!["RUNNING","PENDING"].includes(run.execution_status) &&
            (run.outcome !== "PASS" || run.validity !== "VALID" || run.release_decision === "BLOCK"))) &&
          (status === "ALL" || run.execution_status === status) &&
          `${run.id} ${run.scenario_id}`
            .toLowerCase()
            .includes(query.toLowerCase()),
      ),
    [data, query, status, issues],
  );
  return (
    <>
      {!issues && hasRole(session?.roles ?? [], ["owner","admin","operator"]) &&
        <TourArchive key={JSON.stringify([session?.tenant_id,session?.principal_id])} paired port={localPort} />}
      <History
        title={tr(issues ? "问题中心" : execution ? "执行中心" : "测试报告")}
        description={issues ? tr("需要复核的运行") : tr(
          "每次执行都保留状态、有效性、结论与发布决策，运行中每 5 秒自动刷新。",
        )}
        actions={
          <><Link href="/regressions" className="button button-secondary">{tr("回归与版本对比")}</Link>
          <Link href="/scenarios" className="button button-primary">
            <Gauge size={15} />
            {tr("从场景发起")}
          </Link></>
        }
        notice={
          <>
            {error ? <ErrorState message={error} retry={reload} /> : null}
            <div className="toolbar">
              <label className="search-box">
                <Search size={15} />
                <input
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  placeholder={tr("搜索运行 ID 或场景")}
                />
              </label>
              <select
                className="filter-select"
                value={status}
                onChange={(event) => setStatus(event.target.value)}
              >
                <option value="ALL">{tr("全部状态")}</option>
                {[
                  "PENDING",
                  "RUNNING",
                  "COMPLETED",
                  "ERROR",
                  "UNKNOWN",
                  "CANCELLED",
                ].map((item) => (
                  <option key={item}>{item}</option>
                ))}
              </select>
              <span className="filter-count">
                {filtered.length}
                {tr("条记录")}
              </span>
            </div>
          </>
        }
        loading={loading}
        empty={tr("提交一个已授权场景后，执行记录会出现在这里。")}
        rows={filtered.map((run) => ({
          id: run.id,
          run: (
            <Link href={`/runs/${run.id}`} className="run-link">
              {run.id}
            </Link>
          ),
          description: run.environment,
          name: run.scenario_id,
          execution: <StatusBadge status={run.execution_status} />,
          validity: <StatusBadge status={run.validity} />,
          state: <StatusBadge status={run.outcome} />,
          decision: <StatusBadge status={run.release_decision} />,
          time: formatTime(run.started_at),
        }))}
      />
      <div className="notice" style={{ marginTop: 18 }}>
        <Badge tone="info">{tr("判定规则")}</Badge>
        <span>
          {tr(
            "FAIL 表示产品未达到验收标准；ERROR / UNKNOWN / INVALID 表示测试本身不可信，不会被视为产品失败，也不会放行。",
          )}
        </span>
      </div>
    </>
  );
}
