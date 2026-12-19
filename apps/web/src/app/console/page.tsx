"use client";
import { PlanContext } from "@testos/features/workspace-agent";
import { FirstTask, Resources, HomeItem } from "@testos/features/tasks";
import { Home } from "@testos/features/layout";
import { translate as tr, useLocale } from "@/lib/i18n";
import { IntentComposer, AppTile } from "@testos/features/workspace";
import Link from "next/link";
import { useState, useContext } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  Sparkles,
  Play,
  ScanSearch,
  FileCheck2,
  Plug,
  Plus,
} from "lucide-react";
import { useAuth, hasRole } from "@/components/providers";
import { useData } from "@/lib/use-data";
import { osApps } from "@/lib/os-apps";
import { ErrorState, Loading, formatTime } from "@/components/ui";
import type { AITask, Run, ExecutionNode, DriverInfo } from "@/lib/types";
export default function SystemHome() {
  useLocale();
  const { session } = useAuth();
  const router = useRouter();
  const [goal, setGoal] = useState("");
  const tasks = useData<AITask[]>("/ai/tasks", [], 5000, true);
  const runs = useData<Run[]>("/runs", [], 5000, true);
  const admin = hasRole(session?.roles ?? [], ["owner", "admin"]);
  const nodes = useData<ExecutionNode[]>(
    admin ? "/execution-nodes" : null,
    [],
    5000,
  );
  const drivers = useData<DriverInfo[]>(admin ? "/drivers" : null, [], 5000);
  const apps = osApps.filter(
    (a) => a.id !== "home" && (!("admin" in a) || !a.admin || admin),
  );
  const planning=useContext(PlanContext);
  function start(value = goal) {
    if(value.trim() && planning) planning.start(value.trim());
    else router.push("/new-test");
  }
  const ready = tasks.data.filter(
    (t) => t.status === "READY" && t.data.runs.length === 0,
  );
  const failed = runs.data.filter(
    (r) =>
      ["ERROR", "UNKNOWN"].includes(r.execution_status) || r.outcome === "FAIL",
  );
  const needs = drivers.data.filter(
    (d) => d.availability !== "READY" && d.availability !== "DISABLED",
  );
  return (
    <Home
      composer={
        <IntentComposer
          goal={goal}
          change={setGoal}
          start={() => start()}
          hint={tr("下一步可补充需求与测试环境")}
          limit={4000}
        />
      }
      quick={
        <>
            <Link href="/new-test"><Play size={15} />{tr("UI 测试")}</Link>
            <button onClick={() => start(tr("验证核心业务流程"))}>
            <Sparkles size={15} />
            {tr("验证核心流程")}
          </button>
          <Link href="/ai-tests">
            <Play size={15} />
            {tr("回放已有测试")}
          </Link>
          <Link href="/runs">
            <ScanSearch size={15} />
            {tr("分析失败证据")}
          </Link>
        </>
      }
      more={
        <Link href="/ai-tests">
          {tr("全部任务")}
          <ArrowRight size={14} />
        </Link>
      }
      recent={
        <>
          {tasks.error ? (
            <ErrorState message={tasks.error} retry={tasks.reload} />
          ) : tasks.loading ? (
            <Loading />
          ) : tasks.data.length ? (
            tasks.data.slice(0, 4).map((t) => (
              <Link
                key={t.id}
                className="os-recent-task"
                href={`/workspace?task=${t.id}`}
              >
                <HomeItem
                  recent
                  Icon={FileCheck2}
                  title={<>{t.data.plan?.title ?? t.data.request.goal}</>}
                  description={
                    <>
                      {formatTime(t.created_at)} · {t.data.runs.length}
                      {tr("次执行")}
                    </>
                  }
                  badge={
                    <>
                      <span
                        className={`os-pill ${t.status === "ERROR" ? "danger" : t.status === "READY" ? "success" : "warning"}`}
                      >
                        {(
                          {
                            READY: tr("计划就绪"),
                            PLANNING: tr("规划中"),
                            QUEUED: tr("排队中"),
                            NEEDS_INPUT: tr("待补充"),
                            ERROR: tr("规划失败"),
                          } as Record<string, string>
                        )[t.status] ?? t.status}
                      </span>
                    </>
                  }
                />
              </Link>
            ))
          ) : (
            <FirstTask hint={tr("描述目标后，系统会先给出可审查的计划。")}>
              <button
                className="button button-secondary"
                onClick={() => start()}
              >
                {tr("创建 AI 测试任务")}
              </button>
            </FirstTask>
          )}
          {!tasks.data.length && runs.data.length ? (
            <div className="os-existing-runs">
              <h3>{tr("已有运行记录")}</h3>
              {runs.data.slice(0, 3).map((r) => (
                <Link key={r.id} href={`/workspace?run=${r.id}`}>
                  {r.scenario_id}
                  <span>
                    {r.execution_status} · {r.outcome}
                  </span>
                  <ArrowRight size={14} />
                </Link>
              ))}
            </div>
          ) : null}
        </>
      }
      attention={
        <>
          <Link className="os-attention" href="/ai-tests">
            <HomeItem
              Icon={FileCheck2}
              title={
                <>
                  {tasks.error
                    ? tr("任务状态读取失败")
                    : tr("{0} 份计划待首次执行", [ready.length])}
                </>
              }
              description={<>{tr("审查验收标准与数据影响")}</>}
            />
          </Link>
          <Link className="os-attention" href="/runs">
            <HomeItem
              Icon={ScanSearch}
              title={
                <>
                  {runs.error
                    ? tr("运行状态读取失败")
                    : tr("{0} 项失败或不明运行", [failed.length])}
                </>
              }
              description={<>{tr("根据真实证据定位问题")}</>}
            />
          </Link>
          {admin ? (
            <Link className="os-attention" href="/drivers">
              <HomeItem
                Icon={Plug}
                title={
                  <>
                    {drivers.error
                      ? tr("驱动状态读取失败")
                      : tr("{0} 个驱动待处理", [needs.length])}
                  </>
                }
                description={<>{tr("配置与自检后可用于新任务")}</>}
              />
            </Link>
          ) : null}
          <Resources
            label={
              <>
                {admin
                  ? nodes.error
                    ? tr("节点状态不可用")
                    : tr("{0} 个已启用节点在线", [
                        nodes.data.filter(
                          (n) => n.online && n.attached && n.enabled,
                        ).length,
                      ])
                  : tr("资源由管理员维护")}
              </>
            }
            hint={<>{tr("实际状态 · 自动刷新")}</>}
          />
        </>
      }
      tiles={
        <>
          {apps
            .filter((a) =>
              [
                "ai",
                "regressions",
                "integrations",
                "assets",
                "evidence",
                "drivers",
              ].includes(a.id),
            )
            .map((a) => (
              <Link key={a.id} href={a.href}>
                <AppTile {...a} />
              </Link>
            ))}
          {admin ? (
            <Link href="/drivers">
              <div className="os-app-icon">
                <Plus size={24} />
              </div>
              <div>
                <strong>{tr("添加能力")}</strong>
                <p>{tr("接入已部署的测试适配器")}</p>
              </div>
            </Link>
          ) : null}
        </>
      }
    />
  );
}
