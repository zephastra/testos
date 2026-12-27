"use client";
import { useState, useEffect, useRef } from "react";
import { translate as tr, useLocale } from "@testos/i18n";
import type { TourPort, TourRow } from "@testos/platform/ui-tour";
import { Plug, CircleCheck, RefreshCw } from "lucide-react";
import { askConfirm } from "@testos/ui/decision";

const names: Record<string, string> = {
  codex: "Codex",
  workbuddy: "WorkBuddy",
  openclaw: "OpenClaw",
};
const label: Record<string, string> = {
  CURRENT: "已配置",
  SWITCH: "切换项目连接",
  ADD: "添加连接",
  CONFLICT: "已有其他配置，请手动核对",
  NO_CONFIG_DIR: "未发现配置目录",
  CHECK_CONFIG: "请检查配置格式和权限",
};
const button = "button button-secondary";
export function ClientConnections({ port }: { port: TourPort }) {
  useLocale();
  const [rows, setRows] = useState<TourRow[]>([]),
    [busy, setBusy] = useState(true),
    [feedback, setFeedback] = useState("");
  const latest = useRef(port);
  latest.current = port;
  const serial = useRef(0);
  async function run(action = "list", row?: TourRow) {
    const id = ++serial.current;
    setBusy(true);
    setFeedback("");
    try {
      if (row) {
        const undo = action === "undo";
        if (
          (undo || action === "apply") &&
          !(await askConfirm(
            tr(
              undo
                ? "仅撤销上次写入的 TestOS 连接。"
                : "将写入当前用户的客户端配置，其他项目也会看到此连接。不会自动批准测试。",
            ) +
              "\n" +
              row.project +
              "\n" +
              row.config,
            tr(undo ? "撤销配置" : label[row.status]),
            undo,
          ))
        )
          return;
        if (id !== serial.current) return;
        const response = await latest.current(
          { action: "mcp_" + action, client: row.client, digest: row.digest },
          "",
        );
        if (id !== serial.current) return;
        const message =
          response.status === "RESTORED"
            ? "连接已撤销"
            : response.status === "CURRENT" && response.handshake === "OK"
              ? "本机工具可用，客户端调用待验证"
              : response.status === "CHECK_CONFIG"
                ? "配置已改变，请刷新后重新确认"
                : "自检未通过";
        setFeedback(
          names[row.client] +
            " · " +
            tr(message) +
            (message === "自检未通过" ? " · " + response.status : ""),
        );
      }
      const result = await latest.current({ action: "mcp_list" }, "");
      if (id === serial.current) setRows(result.clients);
    } catch {
      if (id === serial.current) setFeedback(tr("请检查配置格式和权限"));
    } finally {
      if (id === serial.current) setBusy(false);
    }
  }
  useEffect(() => {
    void run();
    return () => {
      serial.current++;
    };
  }, []);
  return (
    <section className="wf-connections" aria-busy={busy}>
      <div className="wf-bar">
        <h3>{tr("助手连接")} · MCP</h3>
        <button className={button} disabled={busy} onClick={() => void run()}>
          <RefreshCw size={14} />
          {tr("检查配置")}
        </button>
      </div>
      <div className="wf-grid">
        {rows.map((row) => (
          <section
            key={row.client}
            className="wf-client"
            data-linked={row.status === "CURRENT"}
          >
            <strong>
              {row.status === "CURRENT" ? (
                <CircleCheck size={17} />
              ) : (
                <Plug size={17} />
              )}
              {names[row.client]}
            </strong>
            <p>
              {tr(
                row.status === "ADD"
                  ? "此项目尚未连接"
                  : row.status === "SWITCH"
                    ? "已连接其他项目"
                    : label[row.status] || "请检查配置格式和权限",
              )}
            </p>
            {row.config && <small>{row.config}</small>}
            <div className="wf-bar">
              {["ADD", "SWITCH"].includes(row.status) && (
                <button
                  disabled={busy}
                  className={button}
                  onClick={() => void run("apply", row)}
                >
                  {tr(label[row.status])}
                </button>
              )}
              {row.status === "CURRENT" && (
                <button
                  disabled={busy}
                  className={button}
                  onClick={() => void run("probe", row)}
                >
                  {tr("本机自检")}
                </button>
              )}
              {row.undo && (
                <button
                  disabled={busy}
                  className={button}
                  onClick={() => void run("undo", row)}
                >
                  {tr("撤销配置")}
                </button>
              )}
            </div>
          </section>
        ))}
      </div>
      {feedback && <p role="status">{feedback}</p>}
      {rows.some((r) => r.status === "CURRENT") && (
        <div className="wf-connection-help">
          <p>
            {tr("请重新加载客户端，按提示信任连接器。新建会话后发送以下请求。")}
          </p>
          <code>
            {tr(
              "请调用 TestOS 的 inspect_project，仅列出当前项目可用的测试能力。",
            )}
          </code>
        </div>
      )}
      <h3 className="wf-hook-heading">{tr("Git 自动检查")}</h3>
    </section>
  );
}
