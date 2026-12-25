import { FirstTask, Resources, HomeItem } from "@testos/features/tasks";
import { Home } from "@testos/features/layout";
import { IntentComposer, AppTile } from "@testos/features/workspace";
import { translate as tr } from "@/lib/i18n";
import {
  FolderOpen,
  Cloud,
  ArrowRight,
  FileCheck2,
  ScanSearch,
  FlaskConical,
  Boxes,
  ScanLine,
  Play,
} from "lucide-react";
import { type Row, primary, secondary } from "./desktopRuntime";
import type { DesktopContext } from "./useDesktop";
export function DesktopHome({ ui }: { ui: DesktopContext }) {
  const {
    t,
    start,
    p,
    result,
    go,
    goal,
    setGoal,
    team,
    launch,
    intent,
    visit,
    recentTasks,
    apps,
    root,
    change,
    run,
    open,
    recent,
    plan,
  } = ui;
  return (
    <Home
      guide={null}
      composer={
        <>
          {" "}
          <IntentComposer
            goal={goal}
            change={setGoal}
            start={() => intent(goal)}
            limit={3000}
            hint={
              p
                ? p.project
                : t(
                    "可输入网站测试需求或本地项目目标",
                    "Describe a website check or a local project",
                  )
            }
          />
        </>
      }
      quick={
        <>
          {" "}
          <button onClick={() => run("pick", { quick: true })}>
            <Play size={15} />
            {t("一键测试项目", "Quick test")}
          </button>
          {recentTasks.length>0&&<button onClick={() => run("pick")}>
            <FolderOpen size={15} />
            {t("打开项目", "Open project")}
          </button>}
        </>
      }
      more={
        <>
          {" "}
          <a href="#projects" onClick={launch}>
            {t("全部项目", "All projects")}
            <ArrowRight size={14} />
          </a>
        </>
      }
      recent={
        <>
          {" "}
          {recentTasks.length ? (
            recentTasks.slice(0, 4).map((r) => (
              <a
                className="os-recent-task"
                href="#project"
                key={r.root}
                onClick={() => run("inspect", { root: r.root })}
              >
                <HomeItem
                  recent
                  Icon={FolderOpen}
                  title={<>{r.project}</>}
                  description={
                    <>
                      {r.time.slice(0, 10)} · {r.root}
                    </>
                  }
                  badge={<></>}
                />
              </a>
            ))
          ) : (
            <FirstTask
              hint={t(
                "打开工程目录，查看可用的测试和检查方式。",
                "Open a folder to discover tests and checks.",
              )}
            >
              {open}
            </FirstTask>
          )}
        </>
      }
      attention={
        <>
          {" "}
          <a
            className="os-attention"
            href="#plan"
            onClick={() => visit("regressions")}
          >
            <HomeItem
              Icon={FileCheck2}
              title={
                <>{p ? p.project : t("尚未选择项目", "No project selected")}</>
              }
              description={
                <>
                  {p
                    ? p.suite.cases +
                      t(" 个回归文件待审查", " regression files to review")
                    : t(
                        "选择项目，查看可执行的回归计划",
                        "Select a project to review tests",
                      )}
                </>
              }
            />
          </a>
          <a
            className="os-attention"
            href="#runs"
            onClick={() => visit("evidence")}
          >
            <HomeItem
              Icon={ScanSearch}
              title={
                <>
                  {t("最近五次阻断", "Blocked in last five")} ·{" "}
                  {start.history
                    ?.slice(0, 5)
                    .filter((h: Row) => h.result.gate === "BLOCK").length ?? 0}
                </>
              }
              description={<>{tr("根据真实证据定位问题")}</>}
            />
          </a>
          <Resources
            label={<>{t("本地执行器", "Local runner")}</>}
            hint={
              <>
                {t("仅在确认后执行项目代码", "Project code requires approval")}
              </>
            }
          />
        </>
      }
      tiles={
        <>
          {" "}
          <a href="#lab" onClick={()=>go(3)}>
            <AppTile Icon={FlaskConical} title={t("状态模型实验室","State model lab")} description={t("退款、预约与 JSON 对照","Refunds, bookings and JSON")}/>
          </a>
          {apps
            .filter((a) => !["home", "settings"].includes(a.id))
            .map((a) => (
              <a key={a.id} href={"#" + a.id} onClick={() => visit(a.id)}>
                <AppTile {...a} />
              </a>
            ))}
        </>
      }
    />
  );
}
