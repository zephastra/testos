import { Tasks } from "@testos/features/tasks";
import { Advice } from "./Personal";
import { type Row, primary, secondary } from "./desktopRuntime";
import type { DesktopContext } from "./useDesktop";
export function TaskPage({ ui }: { ui: DesktopContext }) {
  const {
    locale,
    t,
    p,
    models,
    ask,
    form,
    draft,
    goal,
    team,
    visit,
    target,
    change,
    run,
    open,
    plan,
  } = ui;
  if (!p) return null;
  return (
    <Tasks
      description={
        t("AI 补充测试", "AI supplemental tests") + " · " + p.project
      }
      actions={ui.teams &&
        <button className={secondary} onClick={() => team("/ai-tests")}>
          {t("打开团队 AI 任务", "Open team AI tasks")}
        </button>
      }
      goal={form.text}
      change={(text) => change({ text })}
      limit={1000}
      label={
        target
          ? t("已确认的需求", "Confirmed requirement")
          : t("测试目标", "Test goal")
      }
      source={
        target ? (
          <>
            {p.rules.length > 0 && (
              <select
                aria-label="Requirement source"
                value=""
                onChange={(e) => {
                  if (e.target.value !== "")
                    change({
                      text: p.rules[Number(e.target.value)].text,
                    });
                }}
              >
                <option value="">
                  {t(
                    "从项目需求中选取，核对后再发送",
                    "Choose a project requirement for review",
                  )}
                </option>
                {p.rules.map((r: Row, i: number) => (
                  <option key={i} value={i} disabled={r.text.length > 1000}>
                    {r.source}:{r.line} · {r.text.slice(0, 65)}
                  </option>
                ))}
              </select>
            )}
          </>
        ) : null
      }
      history={(ui.start.history ?? [])
        .filter(
          (item: Row) =>
            item.result.root === p.root &&
            item.result.root &&
            item.label.endsWith(" · extra"),
        )
        .map((item: Row, i: number) => ({
          id: String(i),
          title: item.label,
          detail: item.time,
          state: item.result.gate,
          open: () => run("report", item.result),
        }))}
    >
      <Advice
        key={p.snapshot + form.text + models.active}
        models={models}
        t={t}
        task="plan"
        data={{
          goal: form.text,
          language: locale,
          drivers: p.suite.drivers,
          testFiles: p.suite.test_files,
        }}
        open={() => visit("settings")}
      />
      {p.suite.cases > 0 && (
        <button className={secondary} onClick={() => ask("suite")}>
          {t(
            "审查已有回归范围（不执行 AI 建议）",
            "Review existing suite only",
          )}
        </button>
      )}
      {!target ? (
        <p>
          {t(
            "未发现支持的整数比较缺口。可从主页打开边界漏测示例。",
            "No supported integer comparison gaps. Try the boundary sample.",
          )}
        </p>
      ) : (
        <>
          <select
            value={form.index}
            onChange={(e) => change({ index: Number(e.target.value) })}
          >
            {p.targets.map((x: Row, i: number) => (
              <option key={i} value={i}>
                {x.source} · {x.function} {x.operator} · {x.probes.join(", ")}
              </option>
            ))}
          </select>
          <label>
            {t("补测模型", "Supplement provider")}
            <select
              value={form.provider ?? models.active}
              onChange={(e) => change({ provider: e.target.value, token: "" })}
            >
              {models.items.map((m: Row) => (
                <option value={m.id} key={m.id}>
                  {m.model} · {m.url}
                </option>
              ))}
              <option value="">TestOS API</option>
            </select>
          </label>
          {!(form.provider ?? models.active) && (
            <>
              <label>
                TestOS API
                <input
                  value={form.url}
                  onChange={(e) => change({ url: e.target.value, token: "" })}
                />
              </label>
              <label>
                TestOS Access Token
                <input
                  type="password"
                  autoComplete="off"
                  value={form.token}
                  onChange={(e) => change({ token: e.target.value })}
                />
              </label>
            </>
          )}

          <p>
            {(form.provider ?? models.active)
              ? t(
                  "预览仅在本机生成，确认后发送需求、比较符和探针值。",
                  "Review locally before sending the requirement, operator and probes.",
                )
              : t(
                  "预览会将需求和比较符发送至所填 TestOS 服务。确认后才调用模型。",
                  "Preview sends the requirement and operator to this TestOS service. Confirm before calling the model.",
                )}
          </p>
          {draft.key ? (
            <>
              <pre>{draft.code}</pre>
              <button className={primary} onClick={() => ask("extra")}>
                {t("审查补测计划", "Review tests")}
              </button>
            </>
          ) : (
            <>
              {draft.payload && (
                <pre>{JSON.stringify(draft.payload, null, 2)}</pre>
              )}
              <p>
                {draft.endpoint} {draft.model}
              </p>
              <button className={primary} onClick={() => run("ai")}>
                {draft.digest
                  ? t("确认调用模型", "Confirm model request")
                  : t("预览请求", "Preview request")}
              </button>
            </>
          )}
        </>
      )}
    </Tasks>
  );
}
