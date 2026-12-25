"use client";
import { askConfirm } from "@testos/ui/decision";
import { useState, useEffect, useRef } from "react";
import {
  Monitor,
  Gauge,
  Package,
  Cpu,
  RefreshCw,
  Plus,
  Search,
  SlidersHorizontal,
  Network,
  History,
  Info,
  Layers,
  Check,
  ChevronRight,
  Cloud,
} from "lucide-react";
import { translate as tr, useLocale } from "@testos/i18n";
import { DriverDialog } from "./driver-dialog";
import type { TourPort } from "@testos/platform/ui-tour";
import type {
  EnginePackage,
  EngineCatalog,
  LocalEngine,
  DriverRow,
  DriverTeam,
} from "@testos/platform/driver-center";
const secondary = "button button-secondary",
  primary = "button button-primary";
const names = { playwright: "Playwright", k6: "Grafana k6", node: "Node.js" };
const categories = {
  playwright: "浏览器自动化",
  k6: "性能测试",
  node: "运行环境",
};
const features = {
  playwright: ["页面布局", "浏览器交互", "页面截图"],
  k6: ["HTTP 请求", "并发负载", "响应时间"],
  node: ["JavaScript", "项目测试运行时"],
};
const tabs = [
  ["overview", "概览", Info],
  ["settings", "配置", SlidersHorizontal],
  ["deps", "依赖", Network],
  ["versions", "版本", Layers],
  ["log", "日志", History],
] as const;
const verbs: Record<string, string> = {
  engine_install: "安装并启用",
  engine_deactivate: "停用",
  engine_activate: "切换版本",
  engine_rollback: "回退",
  engine_remove: "卸载",
};
const keys: LocalEngine[] = ["playwright", "k6", "node"];
const newer = (a: string, b: string) => {
  const left = a.split(".").map(Number),
    right = b.split(".").map(Number);
  for (let i = 0; i < 3; i++)
    if (left[i] !== right[i]) return left[i] > right[i];
  return false;
};
function Mark({ id }: { id: string }) {
  const Icon =
    id === "playwright"
      ? Monitor
      : id === "k6"
        ? Gauge
        : id === "node"
          ? Cpu
          : Package;
  return (
    <span className="dc-mark" data-tool={id}>
      <Icon size={25} strokeWidth={1.7} />
    </span>
  );
}
function State({ row }: { row: DriverRow }) {
  return (
    <span className="dc-state" data-tone={row.tone}>
      <i />
      {row.state}
    </span>
  );
}
type EventRow = { time: string; message: string; error?: boolean };
export function DriverCenter({
  port,
  team,
  openTeam,
}: {
  port?: TourPort;
  team?: DriverTeam;
  openTeam?: () => void;
}) {
  useLocale();
  const [local, setLocal] = useState(!team),
    [section, sectionTo] = useState("installed");
  const [query, search] = useState(""),
    [type, filterType] = useState(""),
    [status, filterStatus] = useState("");
  const [code, pair] = useState(""),
    [catalog, setCatalog] = useState<
      Partial<Record<LocalEngine, EngineCatalog>>
    >({});
  const [errors, fail] = useState<Partial<Record<LocalEngine, string>>>({});
  const [journal, append] = useState<Partial<Record<LocalEngine, EventRow[]>>>(
    {},
  );
  const [browser, setBrowser] = useState<{
    ok: boolean;
    version: string;
    time: string;
  }>();
  const [detail, select] = useState<LocalEngine>(),
    [tab, choose] = useState("overview"),
    [pendingEngines, pending] = useState<LocalEngine[]>([]);
  const busy = pendingEngines.length > 0;
  const [loaded, complete] = useState(false);
  const running = useRef(new Set<LocalEngine>());
  const paired = !!team;
  const allowed = !!port && (!paired || !!code.trim());
  function reset() {
    search("");
    filterStatus("");
    filterType("");
  }
  function go(id: string) {
    reset();
    sectionTo(id);
  }
  function show(id: LocalEngine, key = "overview") {
    select(id);
    choose(key);
  }
  function log(id: LocalEngine, message: string, error = false) {
    const entry = { time: new Date().toLocaleString(), message, error };
    append((prev) => ({
      ...prev,
      [id]: [entry, ...(prev[id] ?? [])].slice(0, 25),
    }));
  }
  async function request(id: LocalEngine, action: string, v?: EnginePackage) {
    if (!port) return;
    try {
      const r = await port(
        {
          action,
          engine: id,
          version: v?.version,
          sha: v?.sha,
          active: catalog[id]?.active,
        },
        code.trim(),
      );
      if (action === "driver_check") {
        setBrowser({
          ok: !!r.ok,
          version: r.version,
          time: new Date().toLocaleString(),
        });
        log(
          id,
          tr(r.ok ? "自检通过" : "自检失败") + " · Chromium " + r.version,
          !r.ok,
        );
      } else {
        if (!Array.isArray(r.versions)) throw Error(tr("无法读取引擎清单"));
        setCatalog((prev) => ({ ...prev, [id]: r as EngineCatalog }));
        if (id === "playwright" && catalog[id]?.version !== r.version)
          setBrowser(undefined);
        log(
          id,
          (action === "engine_list" || action === "browser_info"
            ? tr("已刷新")
            : tr(verbs[action] ?? action)) +
            " " +
            (v?.version ?? ""),
        );
      }
      fail((prev) => ({ ...prev, [id]: undefined }));
    } catch (e) {
      const error = String(e);
      if (id === "playwright") setBrowser(undefined);
      fail((prev) => ({ ...prev, [id]: error }));
      if (action !== "driver_check")
        setCatalog((prev) => ({ ...prev, [id]: undefined }));
      log(id, error, true);
    }
  }
  async function run(id?: LocalEngine, action?: string, v?: EnginePackage) {
    // Self-check can proceed once its own engine was probed. Mutations stay exclusive.
    if (!allowed || (id && action === "driver_check"
      ? running.current.has(id)
      : running.current.size > 0)) return;
    filterStatus("");
    if (
      id &&
      v &&
      !await askConfirm(
        [
          names[id],
            tr(team || openTeam ? "变更本机引擎包，团队连接仍需单独自检。" : "变更后请重新运行本机自检。"),
          tr(verbs[action ?? ""] ?? action ?? ""),
          v.version,
          "SHA256 " + v.sha,
        ].join("\n"),
        tr(verbs[action ?? ""] ?? "确认"),
      )
    )
      return;
    const probe = async (engine: LocalEngine) => {
      running.current.add(engine);
      pending([...running.current]);
      try {
        await request(
          engine,
          action ?? (engine === "playwright" ? "browser_info" : "engine_list"),
          v,
        );
      } finally {
        running.current.delete(engine);
        pending([...running.current]);
      }
    };
    if (id) await probe(id);
    else {
      await Promise.all(keys.map(probe));
      complete(true);
    }
  }
  useEffect(() => {
    if (!paired) void run();
  }, [paired]);
  function localRow(id: LocalEngine): DriverRow {
    const c = catalog[id],
      active = c?.versions.find((v) => v.version === c.active);
    const installed = !!(
      c?.present ||
      c?.system ||
      c?.versions.some((v) => v.installed)
    );
    const broken =
      !!errors[id] ||
      !!(c?.active && !active?.valid) ||
      (id === "playwright" && browser?.ok === false);
    const ready = id === "playwright" && browser?.ok;
    const state = broken
      ? "需要处理"
      : ready
        ? "就绪"
        : !c
          ? "尚未检测"
          : !installed
            ? "未安装"
            : active?.valid
              ? "文件已校验"
              : c.system
                ? "待验证"
                : c.present
                  ? "待自检"
                  : "已停用";
    return {
      id,
      name: names[id],
      kind: tr(categories[id]),
      features: features[id].map((s) => tr(s)),
      installed,
      state: tr(state),
      tone: broken ? "bad" : ready ? "good" : installed ? "idle" : "off",
      version: c?.version ?? (active?.valid ? active.version : ""),
      source: tr(
        c?.present
          ? c.bundled
            ? "内置"
            : "本机环境"
          : c?.active
            ? "托管安装"
            : c?.system
              ? "系统环境"
              : c?.configured
                ? "离线清单"
                : "本机执行器",
      ),
      update:
        !!c?.active && c.versions.some((v) => newer(v.version, c.active!)),
    };
  }
  const all = keys.map(localRow);
  const drivers = all.filter((r) => r.id !== "node");
  const installed = local ? drivers.filter((r) => r.installed) : team!.rows;
  const available = local ? drivers : team!.available;
  const updates = all.filter((r) => r.update);
  const data =
    section === "installed"
      ? installed
      : section === "available"
        ? available
        : section === "runtime"
          ? all.filter((r) => r.id === "node")
          : updates;
  const rows = data.filter(
    (r) =>
      (!type || r.kind === type) &&
      (!status || r.state === status) &&
      [r.name, r.kind, ...r.features, r.id]
        .join(" ")
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );
  const current = detail && localRow(detail),
    info = detail && catalog[detail];
  const operating = local ? busy : team?.loading;
  const check = (id: LocalEngine) =>
    run(id, id === "playwright" ? "driver_check" : "engine_list");
  const errorList = Object.entries(errors).filter(([, v]) => v);
  const options = [
    ["installed", local ? "已安装" : "已接入"],
    ["available", "可用驱动"],
    ...(local
      ? [
          ["runtime", "运行环境"],
          ["updates", "更新"],
        ]
      : []),
  ];
  return (
    <div className="dc" data-page="drivers">
      <header className="dc-header">
        <div>
          <h1>{tr("驱动中心")}</h1>
          <p>
            {tr(
              local
                ? "管理本机的测试引擎及运行环境"
                : "管理团队执行节点上的驱动连接与限额。",
            )}
          </p>
        </div>
        <div className="dc-actions">
          {team ? (
            <select
              aria-label={tr("执行位置")}
              disabled={busy}
              value={local ? "local" : "team"}
              onChange={(e) => {
                setLocal(e.target.value === "local");
                go("installed");
              }}
            >
              <option value="team">{tr("团队工作空间")}</option>
              <option value="local">{tr("本机执行器")}</option>
            </select>
          ) : (
            openTeam && (
              <button className={secondary} onClick={openTeam}>
                <Cloud size={15} />
                {tr("团队驱动")}
              </button>
            )
          )}
          {!local && team?.actions}
          <button
            className={secondary}
            disabled={!!operating || (local && !allowed)}
            onClick={() => {
              reset();
              if (local) void run();
              else team?.refresh();
            }}
          >
            <RefreshCw size={15} />
            {tr("刷新")}
          </button>
          {local ? (
            <button
              className={primary}
              disabled={busy || !allowed}
              onClick={() => {
                go("available");
                if (!loaded) void run();
              }}
            >
              <Plus size={16} />
              {tr("安装驱动")}
            </button>
          ) : (
            team?.add && (
              <button className={primary} onClick={() => team.add?.()}>
                <Plus size={16} />
                {tr("添加驱动")}
              </button>
            )
          )}
        </div>
      </header>
      {local && paired && (
        <div className="dc-pair">
          {port ? (
            <>
              <label>
                {tr("本机配对码")}{" "}
                <input
                  type="password"
                  autoComplete="off"
                  disabled={busy}
                  value={code}
                  onChange={(e) => {
                    pair(e.target.value);
                    complete(false);
                    setCatalog({});
                    setBrowser(undefined);
                    fail({});
                    append({});
                    reset();
                  }}
                />
              </label>
              <button
                disabled={!allowed || busy}
                className={secondary}
                onClick={() => run()}
              >
                {tr("连接并检测")}
              </button>
            </>
          ) : (
            tr("需要操作员权限才能探测本机环境。")
          )}
        </div>
      )}
      {!local && team?.notice}
      <nav className="dc-tabs">
        {options.map(([id, label]) => (
          <button key={id} aria-pressed={section === id} onClick={() => go(id)}>
            {tr(label)}
            {id === "installed" &&
              (!local || (loaded && !errorList.length)) && (
                <b>{installed.length}</b>
              )}
            {id === "updates" && updates.length > 0 && <b>{updates.length}</b>}
          </button>
        ))}
      </nav>
      <div className="dc-tools">
        <label>
          <Search size={16} />
          <input
            type="search"
            value={query}
            placeholder={tr("搜索驱动")}
            aria-label={tr("搜索驱动")}
            onChange={(e) => search(e.target.value)}
          />
        </label>
        <select
          aria-label={tr("全部类型")}
          value={type}
          onChange={(e) => filterType(e.target.value)}
        >
          <option value="">{tr("全部类型")}</option>
          {[...new Set(data.map((r) => r.kind))].map((t) => (
            <option key={t}>{t}</option>
          ))}
        </select>
        <select
          aria-label={tr("全部状态")}
          value={status}
          onChange={(e) => filterStatus(e.target.value)}
        >
          <option value="">{tr("全部状态")}</option>
          {[...new Set(data.map((r) => r.state))].map((t) => (
            <option key={t}>{t}</option>
          ))}
        </select>
      </div>
      {local &&
        errorList.map(([key, error]) => (
          <p key={key} role="alert" className="dc-error">
            {names[key as LocalEngine]} · {error}
          </p>
        ))}
      {local && section === "available" && (
        <p className="dc-note">
          {tr("仅列出支持的工具，实际安装状态以本机探测为准。")}
        </p>
      )}
      <div className="dc-list" aria-busy={!!operating}>
        {rows.map((r) => {
          const id = r.id as LocalEngine;
          const open = (key = "overview") =>
            local
              ? show(id, key)
              : section === "available"
                ? team?.add?.(r.id)
                : team?.select(r.id);
          return (
            <article key={id} className="dc-row" data-engine={id}>
              <div className="dc-name">
                <Mark id={id} />
                <div>
                  <h2>{r.name}</h2>
                  <span>{r.kind}</span>
                  <p>{r.features.join(" · ")}</p>
                </div>
              </div>
              <div className="dc-meta">
                <State row={r} />
                <small>
                  {r.version ? "v" + r.version + " · " : ""}
                  {r.source}
                </small>
              </div>
              <div className="dc-ops">
                {local &&
                  r.installed &&
                  (id === "playwright" || !!catalog[id]?.active) && (
                    <button
                      className={secondary}
                      disabled={!allowed || (id === "playwright" ? pendingEngines.includes(id) : busy)}
                      onClick={() => check(id)}
                    >
                      {tr(id === "playwright" ? "自检" : "校验文件")}
                    </button>
                  )}
                {!local && section === "installed" && r.check && (
                  <button
                    className={secondary}
                    disabled={team?.loading}
                    onClick={r.check}
                  >
                    {tr("自检")}
                  </button>
                )}
                <button
                  className={secondary + " dc-manage"}
                  disabled={
                    local
                      ? !allowed || busy
                      : section === "available" && !team?.add
                  }
                  onClick={() =>
                    open(
                      section === "updates" || !r.installed
                        ? "versions"
                        : "overview",
                    )
                  }
                >
                  {tr(
                    !local && section === "available"
                      ? "添加驱动"
                      : section === "updates"
                        ? "查看更新"
                        : !r.installed
                          ? id === "k6" &&
                            catalog.k6?.versions.length &&
                            !catalog.k6.readonly
                            ? "安装"
                            : "查看版本"
                          : "管理",
                  )}
                  <ChevronRight size={14} />
                </button>
              </div>
            </article>
          );
        })}
        {!rows.length && (
          <div className="dc-empty">
            <Package size={28} />
            <p>
              {tr(
                operating
                  ? "检测中"
                  : query || status || type
                    ? "无匹配引擎"
                    : local && !loaded
                      ? "请先连接本机执行器"
                      : section === "updates"
                        ? "离线清单中没有可确认的更新"
                        : local
                          ? "未检测到已安装的驱动"
                          : "暂无驱动连接",
              )}
            </p>
            {query || status || type ? (
              <button className={secondary} onClick={reset}>
                {tr("清除筛选")}
              </button>
            ) : (
              section === "installed" && (
                <button className={secondary} onClick={() => go("available")}>
                  {tr("可用驱动")}
                </button>
              )
            )}
          </div>
        )}
      </div>
      {local && detail && current && (
        <DriverDialog
          name={current.name}
          description={current.kind}
          state={<State row={current} />}
          icon={<Mark id={detail} />}
          summary={[]}
          tabs={tabs.map(([id, label, Icon]) => ({
            id,
            label: tr(label),
            Icon,
          }))}
          tab={tab}
          onChange={choose}
          onClose={() => select(undefined)}
        >
          {errors[detail] && (
            <p role="alert" className="dc-error">
              {errors[detail]}
            </p>
          )}
          {tab === "overview" && (
            <>
              <dl className="dc-facts">
                {[
                  [tr("引擎版本"), current.version || tr("未知")],
                  [tr("安装来源"), current.installed ? current.source : "—"],
                  [tr("执行位置"), tr("本机执行器")],
                  [
                    tr("最近自检"),
                    detail === "playwright" && browser ? browser.time : "—",
                  ],
                ].map(([k, v]) => (
                  <div key={k}>
                    <dt>{k}</dt>
                    <dd>{v}</dd>
                  </div>
                ))}
              </dl>
              <h3>{tr(detail === "node" ? "运行环境" : "支持的测试能力")}</h3>
              {current.features.map((f) => (
                <p className="dc-feature" key={f}>
                  <Check size={15} />
                  {f}
                </p>
              ))}
              {detail === "playwright" && (
                <p className="dc-feature">
                  Chromium · {browser?.ok ? browser.version : tr("尚未检测")}
                </p>
              )}
              <button className={secondary} onClick={() => choose("deps")}>
                {tr("运行依赖")}
                <ChevronRight size={15} />
              </button>
            </>
          )}
          {tab === "deps" && (
            <>
              <h3>{tr("运行依赖")}</h3>
              {detail === "playwright" ? (
                <p>
                  Chromium · {browser?.ok ? browser.version : tr("尚未检测")}
                </p>
              ) : (
                <p>{tr("使用经过校验的托管版本或执行机系统环境。")}</p>
              )}
            </>
          )}
          {tab === "settings" && (
            <>
              <h3>{tr("配置")}</h3>
              {detail === "playwright" ? (
                <p>
                  {tr(
                    "浏览器随执行器管理。页面地址和交互范围在 UI 节点中设置。",
                  )}
                </p>
              ) : (
                <>
                  <p>{tr("请在执行机设置离线版本清单")}</p>
                  <code>TESTOS_{detail.toUpperCase()}_CATALOG</code>
                  {info?.executable && (
                    <p>
                      <code>{info.executable}</code>
                    </p>
                  )}
                  <button
                    className={secondary}
                    onClick={() => choose("versions")}
                  >
                    {tr("查看版本")}
                  </button>
                </>
              )}
            </>
          )}
          {tab === "versions" && (
            <>
              <h3>{tr("版本")}</h3>
              {detail === "playwright" ? (
                <p>
                  Playwright {current.version} ·{" "}
                  {tr("随执行器升级，无法单独卸载。")}
                </p>
              ) : (
                <>
                  {info?.system && (
                    <p>{tr("检测到系统运行时，尚未验证兼容性")}</p>
                  )}
                  {info?.bundled && (
                    <p>{tr("可从桌面包离线安装，无需另行下载")}</p>
                  )}
                  {info?.readonly && <p>{tr("当前配对仅可查看")}</p>}
                  {info?.active &&
                    info.versions.some(
                      (v) => v.version === info.active && v.valid,
                    ) && (
                      <p role="status">
                        {tr("已启用托管版本")} · {info.active}
                      </p>
                    )}
                  {!info?.versions.length && (
                    <p>
                      {tr("请在执行机设置离线版本清单")}{" "}
                      <code>TESTOS_{detail.toUpperCase()}_CATALOG</code>
                    </p>
                  )}
                  {info?.versions.map((v) => (
                    <div className="dc-version" key={v.version}>
                      <strong>
                        v{v.version} ·{" "}
                        {tr(
                          v.version === info.active
                            ? "当前版本"
                            : v.installed
                              ? "已安装"
                              : "待安装",
                        )}
                      </strong>
                      <code>SHA256 {v.sha}</code>
                      {v.installed && !v.valid ? (
                        <p role="alert">{tr("文件校验失败")}</p>
                      ) : (
                        !info.readonly && (
                          <div className="dc-actions">
                            {!v.installed ? (
                              <button
                                disabled={busy}
                                className={primary}
                                onClick={() => run(detail, "engine_install", v)}
                              >
                                {tr("安装并启用")}
                              </button>
                            ) : v.version === info.active ? (
                              <button
                                disabled={busy}
                                className={secondary}
                                onClick={() =>
                                  run(detail, "engine_deactivate", v)
                                }
                              >
                                {tr("停用")}
                              </button>
                            ) : (
                              <>
                                <button
                                  disabled={busy}
                                  className={secondary}
                                  onClick={() =>
                                    run(
                                      detail,
                                      v.version === info.previous
                                        ? "engine_rollback"
                                        : "engine_activate",
                                      v,
                                    )
                                  }
                                >
                                  {tr(
                                    v.version === info.previous
                                      ? "回退"
                                      : "切换版本",
                                  )}
                                </button>
                                <button
                                  disabled={busy}
                                  className={secondary}
                                  onClick={() =>
                                    run(detail, "engine_remove", v)
                                  }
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
                </>
              )}
            </>
          )}
          {tab === "log" && (
            <>
              <h3>{tr("本次会话")}</h3>
              {journal[detail]?.map((e, i) => (
                <p key={i} className={e.error ? "dc-error" : ""}>
                  {e.time} · {e.message}
                </p>
              )) ?? tr("暂无记录")}
            </>
          )}
          <div className="dc-actions dc-controls">
            <button
              className={primary}
              disabled={!allowed || busy}
              onClick={() => check(detail)}
            >
              <RefreshCw size={15} />
              {tr(detail === "playwright" ? "运行自检" : "刷新")}
            </button>
            <button className={secondary} onClick={() => choose("settings")}>
              {tr("配置驱动")}
            </button>
          </div>
        </DriverDialog>
      )}
    </div>
  );
}
