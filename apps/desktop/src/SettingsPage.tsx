import { SectionHeader } from "@testos/features/panels";
import { ModelPanel } from "./ModelPanel";
import { translate as tr } from "@/lib/i18n";
import { primary, secondary } from "./desktopRuntime";
import type { DesktopContext } from "./useDesktop";
import { UpdateCenter, type useDesktopUpdates } from "./UpdateCenter";
export function SettingsPage({ ui, updates }: { ui: DesktopContext; updates: ReturnType<typeof useDesktopUpdates> }) {
  const { t, models, setModels, form, team, visit, target, change, details } =
    ui;
  return (
    <section>
      <SectionHeader
        area="settings"
        eyebrow="SETTINGS"
        title={tr("设置")}
        description={!ui.teams ? t("在本机配置 AI 模型。", "Configure AI models locally.") : t(
          "直接连接模型，无需登录 TestOS。团队服务可单独配置。",
          "Connect directly without a TestOS account, or configure a team service.",
        )}
      />
      <UpdateCenter ui={ui} updates={updates} />
      <ModelPanel
        models={models}
        changed={(r) => {
          setModels(r);
          change({ provider: undefined, token: "" });
        }}
      />
      {ui.teams && <details className="model-team card">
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
          <button className={secondary} onClick={() => team("/ai-settings")}>
            {t("管理团队模型与授权", "Manage team models")}
          </button>
        </div>
      </details>}
    </section>
  );
}
