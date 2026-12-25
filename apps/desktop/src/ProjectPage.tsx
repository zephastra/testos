import { Projects } from "@testos/features/catalog";
import { ShieldCheck, RotateCw, Play, ChevronRight } from "lucide-react";
import { StatusBadge } from "@/components/ui";
import { type Row, primary, secondary, Raw } from "./desktopRuntime";
import type { DesktopContext } from "./useDesktop";
export function ProjectPage({ ui }: { ui: DesktopContext }) {
  const {
    t,
    p,
    go,
    ask,
    pythonPath,
    setPythonPath,
    root,
    target,
    run,
    open,
    plan,
    details,
  } = ui;
  const recent = ui.recentTasks
    .filter((r) => r.root !== root)
    .map((r) => ({
      id: r.root,
      name: r.project,
      action: (
        <button
          className={secondary}
          onClick={() =>
            run("inspect", {
              root: r.root,
              ...(ui.tab === 2 ? { intent: ui.goal } : {}),
            })
          }
        >
          {t("打开", "Open")}
        </button>
      ),
    }));
  if (!p)
    return (
      <Projects
        title={t("先选择要分析的项目", "Choose a project to analyze")}
        description={t(
          "打开本地目录，或从最近的项目中选择。",
          "Open a folder or choose a recent project.",
        )}
        actions={open}
        groups={[
          {
            id: "LOCAL",
            name: t("本地工作空间", "Local workspace"),
            state: null,
            projects: recent,
          },
        ]}
      />
    );
  return (
    <>
      <Projects
        groups={[
          {
            id: "LOCAL",
            name: t("本地工作空间", "Local workspace"),
            state: null,
            projects: [
              {
                id: root,
                name: p.project,
                action: (
                  <button className={secondary} onClick={() => go(6)}>
                    {t("查看资产", "View assets")}
                  </button>
                ),
              },
              ...recent,
            ],
          },
        ]}
        title={p.project}
        description={p.root}
        actions={
          <>
            <button
              className={secondary}
              onClick={() => run("inspect", { root })}
            >
              <RotateCw size={15} />
              {t("刷新", "Refresh")}
            </button>
            {open}
          </>
        }
      />
      <div className="desk">
        <div className="dgrid">
          {[
            [
              t("候选需求", "Requirements"),
              p.rules.length,
              Object.keys(p.languages).join(" · "),
            ],
            [
              t("建议测试文件", "Selected files"),
              p.impact.selected.length,
              p.impact.base?.slice(0, 10) ||
                t("无基线 · 全量分析", "No baseline · full scan"),
            ],
            [
              t("静态变异检出", "Mutants detected"),
              p.static.detected + " / " + p.static.total,
              t("不代表业务通过", "Not a business verdict"),
            ],
          ].map(([label, n, hint]) => (
            <section key={label}>
              <small>{label}</small>
              <strong className="num">{n}</strong>
              {hint}
            </section>
          ))}
        </div>
        <section className="suite-plan">
          <h2>
            {t("回归计划", "Regression plan")} · {p.suite.cases}
          </h2>
          {p.suitePlan?.runtime && (
            <details>
              <summary>
                {t("选择 Python 环境", "Select Python environment")}
              </summary>
              <input
                aria-label={t("解释器完整路径", "Python executable path")}
                placeholder={t(
                  "留空自动识别 .venv 或 venv",
                  "Auto-detect .venv or venv",
                )}
                value={pythonPath}
                onChange={(e) => setPythonPath(e.target.value)}
              />
              <button className={secondary}
                onClick={() =>
                  run("inspect", {
                    root: p.root,
                    python: pythonPath.trim(),
                  })
                }
              >
                {t("重新生成计划", "Rebuild plan")}
              </button>
            </details>
          )}
          {p.incomplete && <p>{t("扫描范围不完整", "Incomplete scan")}</p>}
          {p.suitePlan?.runtime && <p>Python · {p.suitePlan.runtime.python}</p>}
          {p.suitePlan?.cases.map((c: Row) => (
            <div className="drow" key={c.test}>
              <ShieldCheck size={17} />
              <span>{c.tests?.join(", ") || c.test}</span>
              <code>{c.driver} × {p.suitePlan.repetitions}{c.timeout_seconds ? " · "+c.timeout_seconds+" s" : ""}</code>
            </div>
          ))}
          {p.suite.gaps.map((g: any, i: number) => (
            <p key={i}>{typeof g === "string" ? g : JSON.stringify(g)}</p>
          ))}
          <div className="actions">
            <button
              className={primary}
              disabled={!p.suite.cases}
              onClick={() => ask("suite")}
            >
              <Play size={15} />
              {t("审查并运行", "Review & run")}
            </button>
            {p.cases > 0 && (
              <button className={secondary} onClick={() => ask("examples")}>
                {t("执行文档示例", "Run examples")}
              </button>
            )}
            {p.mutation.length > 0 && (
              <button className={secondary} onClick={() => run("static")}>
                {t("静态变异", "Static mutation")}
              </button>
            )}
            <button className={secondary} onClick={() => go(2)}>
              {t("AI 补测", "AI tests")} · {p.targets.length}
            </button>
          </div>
          <Raw
            data={p.impact}
            title={t("变更链路与历史风险", "Impact and historical risks")}
          />
          <Raw
            data={p.rules}
            title={t("需求来源与缺口", "Requirements and gaps")}
          />
          <Raw data={p.mutation} title={t("变异明细", "Mutation details")} />
          <Raw
            data={[p.environment, p.agent_events]}
            title={t("本机环境与 Agent", "Environment and agents")}
          />
        </section>
        <section>
          <h2>
            {t("项目证据", "Project evidence")} · {p.plans.length}
          </h2>
          {p.invalid_evidence > 0 && (
            <p>
              {t("无法验证", "Unverified")} · {p.invalid_evidence}
            </p>
          )}
          {p.plans.map((a: Row) => (
            <button
              key={a.plan}
              className="drow"
              onClick={() => run("report", { path: a.evidence })}
            >
              <StatusBadge status={a.last} />
              <span>
                {a.method} · {a.plan.slice(0, 10)}
              </span>
              {a.current
                ? t("当前文件", "Current")
                : t("文件已变化", "Changed")}
              <ChevronRight size={16} />
            </button>
          ))}
        </section>
      </div>
    </>
  );
}
