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
    guide,
    setGuide,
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
      guide={
        <>
          {" "}
          {guide && (
            <div className="first-run">
              <strong>
                {t(
                  "首次使用 · 无需登录或密钥",
                  "First run · no account or key",
                )}
              </strong>
              <p>
                {t(
                  "选择内置订单样例 → 确认运行 → 查看重复扣库存的失败证据。预期结果为 BLOCK。",
                  "Run the sample, approve the plan and inspect the duplicate reservation. Expect BLOCK.",
                )}
              </p>
              <div className="actions">
                <button
                  className={primary}
                  onClick={() =>
                    run("inspect", { root: start.projects, quick: true })
                  }
                >
                  {t("试跑内置样例", "Try sample")}
                </button>
                <button className={secondary} onClick={() => visit("settings")}>
                  {t("配置模型", "Set up AI")}
                </button>
                <button
                  className={secondary}
                  onClick={() => {
                    localStorage.setItem("testos.guide.v1", "done");
                    setGuide(false);
                  }}
                >
                  {t("不再显示", "Dismiss")}
                </button>
              </div>
            </div>
          )}
        </>
      }
      composer={
        <>
          {" "}
          <IntentComposer
            goal={goal}
            change={setGoal}
            start={() => intent(goal)}
            limit={1000}
            hint={
              p
                ? p.project
                : t(
                    "下一步选择本地项目，审查可补测的缺口",
                    "Next, choose a folder and review supported gaps",
                  )
            }
          />
        </>
      }
      quick={
        <>
          {" "}
          <button onClick={() => visit("new")}><ScanSearch size={15} />{tr("UI 测试")}</button>
          <button onClick={() => run("pick", { quick: true })}>
            <Play size={15} />
            {t("一键测试项目", "Quick test")}
          </button>
          <button onClick={() => run("pick")}>
            <FolderOpen size={15} />
            {t("打开项目", "Open project")}
          </button>
          <button onClick={() => visit("regressions")}>
            <Play size={15} />
            {tr("回放已有测试")}
          </button>
          <button onClick={() => visit("evidence")}>
            <ScanSearch size={15} />
            {tr("分析失败证据")}
          </button>
          <button onClick={() => team()}>
            <Cloud size={15} />
            {t("团队工作空间", "Team workspace")}
          </button>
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
                "打开本地项目，或选择下方示例体验一次完整回归。",
                "Open a folder or try a regression sample below.",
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
          {[
            [
              t("订单重试回归", "Order retry"),
              t("支付通知重试与库存核对", "Payment retry and stock checks"),
              start.projects,
              Boxes,
            ],
            [
              t("边界漏测分析", "Boundary analysis"),
              t("检查已有断言的有效性", "Evaluate existing assertions"),
              start.probe,
              ScanLine,
            ],
            [
              t("状态模型实验室", "State model lab"),
              t("退款、预约与 JSON 对照", "Refunds, bookings and JSON"),
              null,
              FlaskConical,
            ],
          ].map(([title, desc, path, Icon]) => (
            <a
              key={title}
              href="#sample"
              onClick={() => (path ? run("inspect", { root: path }) : go(3))}
            >
              <AppTile Icon={Icon} title={title} description={desc} />
            </a>
          ))}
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
