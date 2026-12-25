import { Launcher } from "@testos/features/layout";
import { osApps } from "@/lib/os-apps";
import { translate as tr } from "@/lib/i18n";
import { Cloud } from "lucide-react";
import { Modal } from "@/components/ui";
import { type Row, primary, secondary, Raw } from "./desktopRuntime";
import type { DesktopContext } from "./useDesktop";
export function DesktopDialog({ ui }: { ui: DesktopContext }) {
  const {
    t,
    p,
    confirm,
    ask,
    query,
    search,
    form,
    draft,
    server,
    setServer,
    connectionError,
    team,
    connect,
    intent,
    local,
    visit,
    extras,
    root,
    target,
    view,
    run,
    open,
    recent,
    plan,
  } = ui;
  return (
    <Modal
      open={!!confirm}
      className={confirm === "search" ? "os-launcher" : confirm === "team" ? "" : "scope-dialog"}
      title={
        confirm === "team"
          ? t("连接团队工作空间", "Connect workspace")
          : confirm === "search"
            ? tr("命令与应用")
            : t("确认执行范围", "Confirm execution scope")
      }
      onClose={() => ask("")}
    >
      {confirm === "team" ? (
        <form
          className="modal-body"
          onSubmit={(e) => {
            e.preventDefault();
            void connect();
          }}
        >
          <label>
            {t("TestOS 网站地址", "TestOS website URL")}
            <input
              type="url"
              required
              value={server}
              onChange={(e) => setServer(e.target.value)}
            />
          </label>
          <p>
            {t(
              "在当前窗口切换到团队工作台，使用顶部按钮返回本地。同步账号单独连接，不会自动上传项目。",
              "Switch to the team view in this window. Use the top bar to return. Sync signs in separately.",
            )}
          </p>
          {connectionError && <p role="alert">{connectionError}</p>}
          <div className="actions">
            <button className={primary}>
              <Cloud size={16} />
              {t("打开团队工作台", "Open workspace")}
            </button>
            <button type="button" className={secondary} onClick={() => ask("")}>
              {t("继续本地使用", "Stay local")}
            </button>
          </div>
        </form>
      ) : confirm === "search" ? (
        <Launcher
          query={query}
          search={search}
          intent={() => intent(query)}
          commands={[
            ...extras.map((a) => ({
              ...a,
              id: a.title,
              href: "#local",
              activate: a.action,
            })),
            ...(ui.teams ? osApps : ui.apps).map((a) => ({
              ...a,
              href: "#" + a.id,
              description:
                (a.id in local ? "" : t("团队 · ", "Team · ")) + a.description,
              activate: () => visit(a.id),
            })),
          ]}
        >
          {recent(query)}
        </Launcher>
      ) : (
        <>
          <div className="modal-body scope-body">
          <code>{root}</code>
          <p>
            {t(
              "仅运行可信项目。测试代码会以当前用户权限运行，临时目录不提供安全隔离。",
              "Only run trusted projects. Tests run with your user permissions without a security sandbox.",
            )}
          </p>
          {confirm === "watch" && (
            <p>
              {t(
                "120 秒内检测到符合条件的修改将自动复测一次。",
                "Automatically replay once on eligible edits within 120 seconds.",
              )}
            </p>
          )}
          {confirm === "suite" && p && (
            <>
              <h2>
                {t("回归计划", "Regression plan")} · {p.suite.cases}
              </h2>
              {p.suitePlan?.runtime && (
                <p>Python · {p.suitePlan.runtime.python}</p>
              )}
              {p.suitePlan?.cases.map((c: Row) => (
                <p className="scope-case" key={c.test}>
                  {c.tests?.join(", ") || c.test} · {c.driver} ×{" "}
                  {p.suitePlan.repetitions}
                  {c.timeout_seconds &&
                    " · " + c.timeout_seconds + " s / " + t("轮", "round")}
                  {!!c.resources?.length && (
                    <small style={{ display: "block" }}>
                      {t("额外资源", "Resources")} · {c.resources.join(", ")}
                    </small>
                  )}
                </p>
              ))}
              <p>
                {t("未覆盖项", "Gaps")} · {p.suite.gaps.length}
              </p>
            </>
          )}
          <Raw data={plan} title={t("完整执行范围", "Full scope")} />
          </div>
          <div className="modal-footer">
          <button className={secondary} onClick={() => ask("")}>{t("取消", "Cancel")}</button>
          <button
            className={primary}
            onClick={() =>
              run(confirm, {
                key:
                  confirm === "extra"
                    ? draft.key
                    : confirm === "examples"
                      ? p?.exampleKey
                      : p?.suite.id,
              })
            }
          >
            {t("确认执行", "Run now")}
          </button>
          </div>
        </>
      )}
    </Modal>
  );
}
