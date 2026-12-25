import { useEffect, useRef, useState } from "react";
import { Brand } from "@testos/ui/brand";
import { ArrowDownToLine, RefreshCw, ShieldCheck } from "lucide-react";
import { call, invoke, primary, secondary } from "./desktopRuntime";
import type { DesktopContext } from "./useDesktop";

type Status = {
  version: string;
  managed: boolean;
  auto: boolean;
  background: boolean;
  checked?: number;
  offer?: { version: string; size: number; notes: string; sha256: string };
  builds: { version: string; active: boolean }[];
  ready: boolean;
  notify: boolean;
};

export function useDesktopUpdates() {
  const [data, setData] = useState<Status>();
  const [pending, setPending] = useState("");
  const [error, setError] = useState("");
  const lock = useRef(false);
  async function run(action: string, options: Record<string, unknown> = {}) {
    if (lock.current) return;
    lock.current = true;
    setPending(action);
    setError("");
    try {
      const response = await call("update", {
        action,
        version: data?.offer?.version,
        ...options,
      });
      if (response?.restart) {
        await invoke("window_chrome", { action: "close" });
      } else if (response) setData(response);
    } catch (e) {
      if (action !== "startup") setError(String(e));
    } finally {
      lock.current = false;
      setPending("");
    }
  }
  useEffect(() => {
    if (!(window as any).__TAURI_INTERNALS__) return;
    let active = true;
    void run("status").then(() => {
      if (active) void run("startup");
    });
    const timer = window.setInterval(() => void run("startup"), 86400000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);
  return { data, pending, error, run };
}

export function UpdateCenter({
  ui,
  updates,
}: {
  ui: DesktopContext;
  updates: ReturnType<typeof useDesktopUpdates>;
}) {
  const { t } = ui;
  const { data: d, run, pending, error } = updates;
  const [choice, choose] = useState("");
  useEffect(
    () => choose(""),
    [d?.offer?.version, d?.offer?.sha256, d?.version],
  );
  const version = d?.version;
  const offer = d?.offer;
  const disabled = !!pending || !!ui.busy;
  return (
    <div className="card desktop-updates" aria-busy={!!pending}>
      <div className="update-line">
        <div>
          <h2>
            <Brand size={36} />
            {version && <span>{version}</span>}
          </h2>
          {!d && !error && (
            <small>
              {pending
                ? t("正在读取版本…", "Loading version…")
                : t("版本信息暂不可用", "Version information unavailable")}
            </small>
          )}
          {d && (
            <small>
              Windows x64 · Alpha ·{" "}
              {d.managed ? t("安装版", "Installed") : t("便携版", "Portable")}
            </small>
          )}
        </div>
        <button
          className={secondary}
          disabled={disabled}
          onClick={() => {
            choose("");
            void run("check");
          }}
        >
          <RefreshCw size={15} />
          {pending === "check" || pending === "startup"
            ? t("正在检查", "Checking…")
            : error
              ? t("重试", "Retry")
              : t("检查更新", "Check for updates")}
        </button>
      </div>
      <div role="status">
        {error ? (
          <p className="update-error">
            {error === "busy"
              ? t(
                  "请等待测试和恢复结束，断开本机助手连接后重试。",
                  "Finish testing and recovery, then disconnect local assistants and retry.",
                )
              : error === "unverified"
                ? t(
                    "未通过更新校验，已停止。当前版本可继续使用。",
                    "Verification failed. The current version remains available.",
                  )
                : t(
                    "更新服务或文件不可用，请稍后重试。",
                    "Update service or file unavailable. Try again later.",
                  )}
          </p>
        ) : d?.checked ? (
          <small>
            {!offer && t("已是最新实验版 · ", "Up to date · ")}
            {t("上次检查", "Last checked")}{" "}
            {new Date(d.checked * 1000).toLocaleString(
              ui.locale === "en-US" ? "en-US" : "zh-CN",
              { dateStyle: "medium", timeStyle: "short" },
            )}
          </small>
        ) : null}
      </div>
      {offer && (
        <div className="update-release">
          <strong>
            {t("可用版本", "Available")} · {offer.version} ·{" "}
            {(offer.size / 1048576).toFixed(1)} MB
          </strong>
          <p>{offer.notes}</p>
          {d?.managed && (
            <div className="actions">
              {d.ready ? (
                <>
                  <small>
                    <ShieldCheck size={15} />{" "}
                    {t("签名和文件已验证", "Signature and file verified")}
                  </small>
                  <button
                    className={primary}
                    disabled={disabled}
                    onClick={() => choose("install")}
                  >
                    {t("安装更新", "Install update")}
                  </button>
                </>
              ) : (
                <button
                  className={primary}
                  disabled={disabled}
                  onClick={() => void run("download")}
                >
                  <ArrowDownToLine size={16} />
                  {pending === "download"
                    ? t("正在下载并校验…", "Downloading and verifying…")
                    : t("下载更新", "Download update")}
                </button>
              )}
              {d.notify && (
                <button
                  className={secondary}
                  disabled={disabled}
                  onClick={() => {
                    choose("");
                    void run("defer");
                  }}
                >
                  {t("明天提醒", "Remind me tomorrow")}
                </button>
              )}
            </div>
          )}
          <details>
            <summary>SHA-256</summary>
            <code>{offer.sha256}</code>
          </details>
        </div>
      )}
      {d?.managed ? (
        <>
          <div className="update-options">
            <label>
              <input
                type="checkbox"
                disabled={disabled}
                checked={d.auto}
                onChange={(e) =>
                  void run("preferences", {
                    auto: e.target.checked,
                    background: d.background,
                  })
                }
              />
              {t("每天自动检查一次", "Check once a day")}
            </label>
            <label>
              <input
                type="checkbox"
                disabled={disabled}
                checked={d.background}
                onChange={(e) =>
                  void run("preferences", {
                    auto: d.auto,
                    background: e.target.checked,
                  })
                }
              />
              {t(
                "自动下载，安装前询问",
                "Download automatically and ask before installing",
              )}
            </label>
          </div>
          <details className="update-builds">
            <summary>
              {t("已安装的版本", "Installed versions")} · {d.builds.length}
            </summary>
            {d.builds.map((b, i) => (
              <p key={i} data-active={b.active}>
                {b.version} {b.active && t("· 当前运行", "· Running")}
              </p>
            ))}
            {d.builds.length > 1 && (
              <button
                disabled={disabled}
                className={secondary}
                onClick={() => choose("rollback")}
              >
                {t("切换到上一版", "Switch to previous version")}
              </button>
            )}
          </details>
        </>
      ) : (
        d && (
          <p>
            {t(
              "便携版请下载新 ZIP，解压到新目录，保留旧目录并重新连接助手。",
              "Extract the new ZIP into a separate folder. Keep the old folder and reconnect your assistant.",
            )}{" "}
            <code>github.com/zephastra/testos/releases</code>
          </p>
        )
      )}
      {choice && (
        <div className="update-release">
          <strong>
            {choice === "install"
              ? t("安装并重新启动？", "Install and restart?")
              : t("回退并重新启动？", "Roll back and restart?")}
          </strong>
          <p>
            {t(
              "请先保存工作并断开助手。仅切换程序版本，保留项目、设置和报告。",
              "Save your work and disconnect assistants. Projects, settings and reports stay in place.",
            )}
          </p>
          <div className="actions">
            <button className={secondary} onClick={() => choose("")}>
              {t("取消", "Cancel")}
            </button>
            <button
              className={primary}
              disabled={disabled}
              onClick={() => {
                void run(choice, { confirmed: true });
                choose("");
              }}
            >
              {t("确认并重启", "Confirm and restart")}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
