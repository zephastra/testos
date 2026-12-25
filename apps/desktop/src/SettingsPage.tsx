import { ArrowLeft, Cable, Info } from "lucide-react";
import { SectionHeader } from "@testos/features/panels";
import { ModelPanel } from "./ModelPanel";
import { translate as tr } from "@/lib/i18n";
import { primary, secondary } from "./desktopRuntime";
import type { DesktopContext } from "./useDesktop";
import { UpdateCenter, type useDesktopUpdates } from "./UpdateCenter";
export function SettingsPage({
  ui,
  updates,
}: {
  ui: DesktopContext;
  updates: ReturnType<typeof useDesktopUpdates>;
}) {
  const { t, models, setModels, form, team, visit, target, change, details } =
    ui;
  const section = ui.settingsSection;
  return (
    <section>
      <SectionHeader
        area="preferences"
        eyebrow="SETTINGS"
        title={tr("设置")}
        description={
          section === "updates"
            ? t(
                "查看当前版本，管理此设备上的更新。",
                "Check your version and manage updates on this device.",
              )
            : !ui.teams
              ? t("在本机配置 AI 模型。", "Configure AI models locally.")
              : t(
                  "直接连接模型，无需登录 TestOS。团队服务可单独配置。",
                  "Connect directly without a TestOS account, or configure a team service.",
                )
        }
      />
      <div className="settings-sections">
        <nav aria-label={t("设置分类", "Settings sections")}>
          <button
            aria-current={section === "models" ? "page" : undefined}
            onClick={() => ui.setSettingsSection("models")}
          >
            <Cable size={16} />
            {t("模型连接", "Model connections")}
          </button>
          <button
            aria-current={section === "updates" ? "page" : undefined}
            onClick={() => ui.setSettingsSection("updates")}
          >
            <Info size={16} />
            {t("关于与更新", "About & updates")}
            {updates.data?.offer && <i />}
          </button>
        </nav>
        {ui.setup && (
          <button className={secondary} onClick={() => ui.setSetup(false)}>
            <ArrowLeft size={15} />
            {ui.tab === 10
              ? t("返回新建测试", "Back to new test")
              : t("返回首页", "Back home")}
          </button>
        )}
      </div>
      {section === "updates" && <UpdateCenter ui={ui} updates={updates} />}
      <div hidden={section !== "models"}>
        <ModelPanel
          models={models}
          changed={(r) => {
            setModels(r);
            change({ provider: undefined, token: "" });
          }}
        />
        {ui.teams && (
          <details className="model-team card">
            <summary>{t("可选 · 团队服务", "Optional · Team service")}</summary>
            <label>
              TestOS API
              <input
                value={form.url}
                onChange={(e) => change({ url: e.target.value, token: "" })}
              />
            </label>
            <div className="actions">
              <button className={primary} onClick={() => visit("ai")}>
                {tr("AI 测试")}
              </button>
              <button
                className={secondary}
                onClick={() => team("/ai-settings")}
              >
                {t("管理团队模型与授权", "Manage team models")}
              </button>
            </div>
          </details>
        )}
      </div>
    </section>
  );
}
