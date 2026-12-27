"use client";
import { askConfirm } from "@testos/ui/decision";
import { useState } from "react";
import { Plug, RefreshCw } from "lucide-react";
import { ClientConnections } from "./client-connections";
import { translate as tr, useLocale } from "@testos/i18n";
import type { TourPort, TourRow } from "@testos/platform/ui-tour";
const button = "button button-secondary";
function Pair({ code, pair }: { code: string; pair: (v: string) => void }) {
  return (
    <label>
      {tr("本机配对码")}{" "}
      <input
        type="password"
        value={code}
        autoComplete="off"
        onChange={(e) => pair(e.target.value)}
      />
    </label>
  );
}
export function AgentCenter({
  port,
  paired,
  project,
  open,
  team,
}: {
  port?: TourPort;
  paired?: boolean;
  project?: string;
  open?: () => void;
  team?: () => void;
}) {
  useLocale();
  const [code, pair] = useState(""),
    [agent, select] = useState("codex"),
    [feedback, enable] = useState(false);
  const [state, set] = useState<TourRow>(),
    [plan, preview] = useState<TourRow>(),
    [busy, pending] = useState(false),
    [error, say] = useState("");
  const labels: Record<string, string> = {
    NO_CHECK: "已配置，尚无检查",
    CURRENT: "当前快照已检查",
    DISCONNECTED: "项目尚未接入",
    NO_PROJECT: "配对时未指定项目",
    CONFIG_CHANGED: "配置已改变",
    STALE: "结果已过期",
    UNAVAILABLE: "证据不可用",
    RUNNING: "执行中",
  };
  async function act(action: string) {
    if (!port) return;
    if (
      action === "agent_disconnect" &&
      !await askConfirm(tr("仅移除本项目中由 TestOS 注册的 Hook，保留历史记录。"), tr("断开连接"), true)
    )
      return;
    say("");
    pending(true);
    try {
      const result = await port(
        {
          action,
          agent,
          feedback,
          digest: plan?.digest,
          policy: state?.policy,
        },
        code.trim(),
      );
      if (action === "agent_preview") preview(result);
      else {
        set(result);
        preview(undefined);
      }
    } catch (e) {
      say(String(e));
      set(undefined);
      preview(undefined);
    } finally {
      pending(false);
    }
  }
  return (
    <section className="wf wf-box">
      <div className="wf-bar">
        <h2>
          <Plug size={18} /> {tr("Agent 集成")}
        </h2>
        {open && (
          <button className={button} onClick={open}>
            {tr("打开项目")}
          </button>
        )}
        {team && (
          <button className={button} onClick={team}>
            {tr("CI 与 Agent 接入")}
          </button>
        )}
      </div>
      <p>
        {paired
          ? tr("Web 仅查询执行器指定的项目。请在桌面端管理项目 Hook。")
          : project || tr("请先打开本地 Git 项目")}
      </p>
      {!paired && project && port && <ClientConnections key={project} port={port} />}
      {paired && (
        <code>testos ui-connect --origin {"<Web origin>"} --project .</code>
      )}
      <fieldset disabled={busy}>
        <div className="wf-bar">
          {paired && (
            <Pair
              code={code}
              pair={(v) => {
                pair(v);
                set(undefined);
                say("");
              }}
            />
          )}
          <button
            className={button}
            disabled={!port || (paired ? !code.trim() : !project)}
            onClick={() => act("agent_status")}
          >
            <RefreshCw size={16} />
            {tr("检查项目连接")}
          </button>
          <strong role="status">
            {state?.project}{" "}
            {state ? tr(labels[state.status] || state.status) : tr("待检测")}
          </strong>
        </div>
        <div className="wf-grid">
          {["codex", "workbuddy"].map((a) => (
            <button
              key={a}
              className={
                "wf-tile" + (a === agent && !paired ? " wf-special" : "")
              }
              disabled={paired || !!state?.connected}
              onClick={() => {
                select(a);
                preview(undefined);
              }}
            >
              <span>
                <Plug size={16} />
                {a === "codex" ? "Codex" : "WorkBuddy"}
              </span>
              <strong>
                {state?.agents?.includes(a)
                  ? tr("已注册 Hook")
                  : state?.agents
                    ? tr("未注册")
                    : tr("待检测")}
              </strong>
              <small>{state?.events?.[a] || tr("尚无当前客户端事件")}</small>
            </button>
          ))}
        </div>
        {state?.check_id && (
          <p>
            {state.checked_at_event} · {state.check_id} · {state.current_gate}
          </p>
        )}
        {!paired && state?.status === "DISCONNECTED" && (
          <>
            <p>
              {tr(
                "默认仅检查变更中的语法，不能代替业务验收。请在客户端审核 Hook。",
              )}
            </p>
            <label>
              <input
                type="checkbox"
                checked={feedback}
                onChange={(e) => {
                  enable(e.target.checked);
                  preview(undefined);
                }}
              />
              {tr("向开发 Agent 反馈失败")}
            </label>
            <button className={button} onClick={() => act("agent_preview")}>
              {tr("预览接入")} · {agent}
            </button>
            {plan && (
              <div className="wf-box">
                <p>
                  {plan.configs.join(", ")} · {plan.events[agent].join(" / ")}
                </p>
                <code>{plan.commands[0]}</code>
                <p>
                  <button
                    className="button button-primary"
                    onClick={() => act("agent_apply")}
                  >
                    {tr("确认写入项目 Hook")}
                  </button>
                </p>
              </div>
            )}
          </>
        )}
        {!paired && state?.connected && (
          <button
            className={button}
            disabled={state.running}
            onClick={() => act("agent_disconnect")}
          >
            {tr("断开项目连接")}
          </button>
        )}
      </fieldset>
      {error && <p role="alert">{error}</p>}
    </section>
  );
}
