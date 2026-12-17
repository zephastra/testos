"use client";
import { useState, useEffect } from "react";
import { Plug, Boxes, Cpu, RefreshCw } from "lucide-react";
import { translate as tr, useLocale } from "@testos/i18n";
import type { TourPort, TourRow } from "@testos/platform/ui-tour";
import {
  blocked,
  capabilities,
  readStore,
  type Version,
  type Kind,
} from "@testos/platform/workflow";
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
export function DriverLibrary({
  scope,
  port,
  paired,
  manage,
  create,
}: {
  scope: string;
  port?: TourPort;
  paired?: boolean;
  manage?: () => void;
  create: () => void;
}) {
  useLocale();
  const [kind, choose] = useState<Kind>("ui"),
    [code, pair] = useState(""),
    [filter, find] = useState("");
  const [engines, catalog] = useState<TourRow>();
  const runtime = kind === "suite" ? "node" : "k6";
  useEffect(() => catalog(undefined), [kind]);
  async function engine(action: string, version?: TourRow) {
    if (!port) return;
    if (
      version &&
      !window.confirm(
        [
          runtime,
          tr("变更本机引擎包，团队连接仍需单独自检。"),
          action,
          version.version,
          version.sha,
        ].join("\n"),
      )
    )
      return;
    pending(true);
    say("");
    try {
      catalog(
        await port(
          {
            action,
            engine: runtime,
            version: version?.version,
            sha: version?.sha,
            active: engines?.active,
          },
          code.trim(),
        ),
      );
    } catch (e) {
      say(String(e));
      catalog(undefined);
    } finally {
      pending(false);
    }
  }
  const [notice, say] = useState(""),
    [checked, health] = useState(""),
    [busy, pending] = useState(false);
  const [disabled, disable] = useState<Kind[]>([]),
    [all, load] = useState<Version[]>([]);
  function sync() {
    try {
      disable(
        (Object.keys(capabilities) as Kind[]).filter((k) => blocked(scope, k)),
      );
      load(readStore(scope + ".flows"));
    } catch (e) {
      say(String(e));
    }
  }
  useEffect(sync, [scope]);
  const current = capabilities[kind];
  const refs = all.filter((v) => v.nodes.some((n) => n.kind === kind));
  function toggle() {
    if (
      !disabled.includes(kind) &&
      !window.confirm(
        tr(
          "停用会阻止此设备当前空间的新工作流使用该节点，已有版本和运行记录保留。",
        ) +
          " (" +
          refs.length +
          ")",
      )
    )
      return;
    try {
      localStorage.setItem(
        scope + ".disabled." + kind,
        disabled.includes(kind) ? "0" : "1",
      );
      sync();
    } catch (e) {
      say(String(e));
    }
  }
  async function probe() {
    if (!port) return;
    pending(true);
    health("");
    try {
      const r = await port({ action: "driver_check" }, code.trim());
      health(
        (r.ok ? tr("自检通过") : tr("自检失败")) +
          " · Chromium " +
          r.version +
          " · " +
          new Date().toLocaleTimeString(),
      );
    } catch (e) {
      health(String(e));
    } finally {
      pending(false);
    }
  }
  return (
    <section className="wf wf-box">
      <div className="wf-bar">
        <h2>
          <Boxes size={18} /> {tr("工作流能力")}
        </h2>
        <input
          type="search"
          placeholder={tr("搜索驱动")}
          value={filter}
          onChange={(e) => find(e.target.value)}
        />
        {manage && (
          <button className={button} onClick={manage}>
            {tr("管理团队驱动")}
          </button>
        )}
        <button className={button} onClick={create}>
          {tr("新建测试")}
        </button>
      </div>
      <div className="wf-grid">
        {(Object.keys(capabilities) as Kind[])
          .filter(
            (k) =>
              k !== "report" &&
              (capabilities[k].driver + tr(capabilities[k].title))
                .toLowerCase()
                .includes(filter.toLowerCase()),
          )
          .map((k) => (
            <button
              key={k}
              className={"wf-tile" + (k === kind ? " wf-special" : "")}
              aria-pressed={k === kind}
              onClick={() => choose(k)}
            >
              <span>
                <Cpu size={17} />
                {capabilities[k].driver}
              </span>
              <strong>{tr(capabilities[k].title)}</strong>
              <small>
                {disabled.includes(k)
                  ? tr("已在工作流停用")
                  : tr(capabilities[k].detail)}
              </small>
            </button>
          ))}
      </div>
      <div className="wf-bar">
        <strong>{current.driver}</strong>
        <span>
          {tr(current.detail)} → {tr(current.output)}
        </span>
        <button className={button} onClick={toggle}>
          {disabled.includes(kind)
            ? tr("启用工作流节点")
            : tr("停用工作流节点")}
        </button>
      </div>
      <small>
        {tr("仅控制当前设备的工作流模板，不改变执行机或团队权限。")}
      </small>
      {(kind === "performance" || kind === "suite") && port && (
        <fieldset disabled={busy}>
          <div className="wf-bar">
            {paired && (
              <Pair
                code={code}
                pair={(v) => {
                  pair(v);
                  catalog(undefined);
                }}
              />
            )}
            <button
              className={button}
              disabled={paired && !code.trim()}
              onClick={() => engine("engine_list")}
            >
              {tr("查看本机引擎包")}
            </button>
          </div>
          {engines && (
            <p role="status">
              {runtime} ·{" "}
              {engines.executable ||
              engines.versions.some(
                (v: TourRow) => v.valid && v.version === engines.active,
              )
                ? tr("已启用托管版本")
                : engines.system
                  ? tr("检测到系统运行时，尚未验证兼容性")
                  : tr("未检测到系统运行时")}
              {engines.bundled &&
                " · " + tr("可从桌面包离线安装，无需另行下载")}
            </p>
          )}
          {engines && !engines.configured && (
            <p>
              {tr("请在执行机设置离线版本清单")} TESTOS_{runtime.toUpperCase()}
              _CATALOG
            </p>
          )}
          {engines?.readonly && <small>{tr("当前配对仅可查看")}</small>}
          {engines?.versions.map((v: TourRow) => (
            <div key={v.version} className="wf-result">
              <strong>
                {runtime} v{v.version} ·{" "}
                {v.version === engines.active
                  ? tr("当前版本")
                  : v.version === engines.previous
                    ? tr("上一版本")
                    : v.installed
                      ? tr("已安装")
                      : tr("待安装")}
              </strong>
              <code>SHA256 {v.sha}</code>
              {v.installed && !v.valid ? (
                <p role="alert">{tr("文件校验失败")}</p>
              ) : (
                !engines.readonly && (
                  <div className="wf-bar">
                    {!v.installed ? (
                      <button
                        className={button}
                        onClick={() => engine("engine_install", v)}
                      >
                        {tr("安装并启用")}
                      </button>
                    ) : v.version === engines.active ? (
                      <button
                        className={button}
                        onClick={() => engine("engine_deactivate", v)}
                      >
                        {tr("停用")}
                      </button>
                    ) : (
                      <>
                        <button
                          className={button}
                          onClick={() =>
                            engine(
                              v.version === engines.previous
                                ? "engine_rollback"
                                : "engine_activate",
                              v,
                            )
                          }
                        >
                          {v.version === engines.previous
                            ? tr("回退")
                            : tr("切换版本")}
                        </button>
                        <button
                          className={button}
                          onClick={() => engine("engine_remove", v)}
                        >
                          {tr("卸载")}
                        </button>
                      </>
                    )}
                  </div>
                )
              )}
            </div>
          ))}
          {engines?.executable && (
            <p>
              {runtime} · <code>{engines.executable}</code>
            </p>
          )}
        </fieldset>
      )}
      {kind === "ui" && port && (
        <div className="wf-bar">
          {paired && (
            <Pair
              code={code}
              pair={(v) => {
                pair(v);
                catalog(undefined);
                health("");
              }}
            />
          )}
          <button
            className={button}
            disabled={busy || (!!paired && !code.trim())}
            onClick={probe}
          >
            <RefreshCw size={15} />
            {tr("启动浏览器自检")}
          </button>
          <span role="status">{checked}</span>
        </div>
      )}
      <details>
        <summary>
          {tr("引用版本")} · {refs.length}
        </summary>
        {refs.map((v) => (
          <p key={v.id}>
            {v.name} · {v.id.slice(0, 8)}
          </p>
        ))}
      </details>
      {notice && <p>{notice}</p>}
    </section>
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
      !window.confirm(tr("仅移除本项目中由 TestOS 注册的 Hook，保留历史记录。"))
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
