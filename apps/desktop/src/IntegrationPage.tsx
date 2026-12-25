import { PageHeader } from "@/components/ui";
import { primary, secondary, smoke } from "./desktopRuntime";
import type { DesktopContext } from "./useDesktop";
export function IntegrationPage({ ui }: { ui: DesktopContext }) {
  const { t, p, search, nav, run } = ui;
  return (
    <>
      <section>
        <h2>{t("合成测试基准", "Synthetic benchmark")}</h2>
        <p>
          {t(
            "比较冒烟测试、不同深度的枚举与状态模型对比。仅衡量合成样本，不代表真实 Agent 水平。",
            "Compare smoke, bounded search and model checks on synthetic fixtures only.",
          )}
        </p>
        <button className={secondary} onClick={() => run("benchmark")}>
          {t("运行基准", "Run benchmark")}
        </button>
      </section>
      <PageHeader
        eyebrow="LAB"
        title={nav[3]}
        description={t(
          "比较模型可达状态，定位最短失败路径。",
          "Compare reachable states to find a minimal failure path.",
        )}
        actions={
          <button className={secondary} onClick={() => run("json_pair")}>
            {t("选择规则与候选 JSON", "Compare JSON pair")}
          </button>
        }
      />
      {["refund", "booking"].map((kind) => (
        <section key={kind}>
          <h2>
            {kind === "refund"
              ? t("退款后发货", "Dispatch after refund")
              : t("重复预约", "Double booking")}
          </h2>
          <div className="actions">
            <button className={primary} onClick={() => run("lab", { kind })}>
              {t("验证候选", "Test candidate")}
            </button>
            <button
              className={secondary}
              onClick={() => run("lab", { kind, control: true })}
            >
              {t("示例修复对照", "Test control")}
            </button>
          </div>
        </section>
      ))}
    </>
  );
}
