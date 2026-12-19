"use client";
import { askConfirm } from "@testos/ui/decision";
import { goalUrl, localEntry } from "./site-intent";
import {useAgentPage} from "./workspace-agent";
import { useState, useRef, useEffect } from "react";
import { TourFlow, explain, gapText, interaction } from "./tour-flow";
import { ScanLine, Play, ShieldCheck, Camera } from "lucide-react";
import { translate as tr, useLocale } from "@testos/i18n";
import type { TourPort, TourRow } from "@testos/platform/ui-tour";

function verdict(status: string) {
  switch (status) {
    case "OBSERVED": return tr("当前范围内未发现异常");
    case "INCOMPLETE": return tr("采集不完整");
    case "REVIEW": return tr("检查结果待复核");
    default: return tr("无法核对原始记录");
  }
}

export function TourArchive({port, paired = false}: {port: TourPort; paired?: boolean}) {
  useLocale();
  const [open, setOpen] = useState(false);
  return <details className="tour-archive ui-studio" onToggle={e => setOpen(e.currentTarget.open)}>
    <summary>{tr("UI 巡检记录")}</summary>
    {open && <UiStudio port={port} paired={paired} archive />}
  </details>;
}

export function UiStudio({
  port,
  paired = false,
  archive = false,
  goal = "",
  initialViews,
  initialUrl,
  trackBusy,
  onUrl,
  pairingCode = "",
  onEvidence,
  back,
  teamTarget,
}: {
  goal?: string;
  pairingCode?: string;
  initialUrl?: string;
  trackBusy?:(busy:boolean)=>void;
  onUrl?:(url:string)=>void;
  initialViews?: {mobile?:boolean;dark?:boolean};
  onEvidence?:(status:string)=>void;
  back?: () => void;
  teamTarget?: () => void;
  port: TourPort;
  paired?: boolean;
  archive?: boolean;
}) {
  useLocale();
  const [code, setCode] = useState(pairingCode),
    [url, setUrl] = useState(() => initialUrl ?? goalUrl(goal)),
    [busy, setBusy] = useState(false);
  useEffect(()=>{trackBusy?.(busy);return ()=>trackBusy?.(false)},[busy,trackBusy]);
  const [report, setReport] = useState<TourRow>(),
    [notice, setNotice] = useState(""),
    [image, setImage] = useState<TourRow>();
  const [options, setOptions] = useState({
    mobile: !!initialViews?.mobile,
    dark: !!initialViews?.dark,
    pixels: !/不(?:要|用)?(?:保存)?截图|no screenshots/i.test(goal),
  });
  const [pages, setPages] = useState<string[]>([]),
    [assets, setAssets] = useState<string[]>([]);
  const [actions, setActions] = useState<string[]>([]),
    [progress, setProgress] = useState(""),
    [vision, setVision] = useState("");
  const [accepted, setAccepted] = useState(false);
  const mounted = useRef(true);
  const [activePlan, setActivePlan] = useState<TourRow>();
  const [live, setLive] = useState<TourRow>();
  const evidence = useRef(new Map<string, HTMLDetailsElement>());
  function locate(key: string) {
    const entry = evidence.current.get(key);
    if (!entry) return;
    entry.open = true;
    entry.scrollIntoView({block:"center"});
    entry.querySelector("summary")?.focus({preventScroll:true});
  }
  const [origin, setOrigin] = useState("");
  useEffect(() => {
    setOrigin(window.location.origin);
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  const send = (r: TourRow) => port(r, code.trim());
  const nodes: TourRow[] =
    report?.report.runs.flatMap((g: TourRow) => g.nodes) ?? [];
  const unique = (field: string) => [
    ...new Set<string>(nodes.flatMap((n) => n.state[field] ?? [])),
  ];
  const cov = report?.report.coverage;
  useAgentPage(report?{
    id:report.report.run_id,title:tr("UI 自动巡检"),
    facts:["Status · "+report.report.status,"Verified · "+cov?.verified+" / "+cov?.discovered,"Gaps · "+report.report.gaps.length],
    hint:tr("只引用运行状态与步骤摘要。截图和日志原文不会发送。")
  }:null);
  function reset() {
    setReport(undefined);
    setImage(undefined);
    setVision("");
    setActions([]);
    setPages([]);
    setAssets([]);
    setAccepted(false);
    setNotice("");
  }
  function toggle(list: string[], s: string) {
    setAccepted(false);
    return list.includes(s) ? list.filter((x) => x !== s) : [...list, s];
  }
  const stop = useRef(false);
  const [waiting, setWaiting] = useState(false);
  async function watch() {
    if (!report) return;
    setBusy(true);
    setWaiting(true);
    setImage(undefined);
    setNotice("");
    stop.current = false;
    try {
      for (let i = 0; i < 60 && mounted.current && !stop.current; i++) {
        setProgress(tr("等待修复信号") + " · " + (120 - i * 2) + "s");
        const result = await send({
          action: "retest",
          ticket: report.report.run_id,
          sha: report.sha,
        });
        if (!result.waiting) {
          setReport(result);
          setNotice(result.report.retest);
          return;
        }
        await new Promise((r) => setTimeout(r, 2000));
      }
      setNotice(tr("已停止等待，保留原始结果"));
    } catch (e) {
      setNotice(String(e));
    } finally {
      setProgress("");
      setWaiting(false);
      setBusy(false);
    }
  }
  async function perform(sample = false) {
    setNotice("");
    setBusy(true);
    setImage(undefined);
    setVision("");
    setProgress(tr("准备隔离浏览器"));
    let timer: ReturnType<typeof setInterval> | undefined;
    let polling = false;
    let finished = false;
    try {
      const input = {
        url,
        sample,
        ...options,
        pages,
        assets,
        toggles: actions.map((s) => JSON.parse(s)),
      };
      const preview = await send({ ...input, action: "preview" });
      if (!mounted.current) return;
      const ticket = preview.ticket;
      setReport(undefined);
      setActivePlan(preview.plan);
      timer = setInterval(async () => {
        if (!mounted.current || polling) return;
        polling = true;
        try {
          const update = await send({ action: "progress", ticket });
          if (mounted.current && !finished && (update.profile || update.stage))
            setLive(update);
        } catch {
          if (!finished && mounted.current) setLive(undefined);
        } finally {
          polling = false;
        }
      }, 450);
      const result = await send({
        ...input,
        action: "run",
        ticket,
        approved: preview.digest,
      });
      setReport(result);
      onEvidence?.(result.report.run_id+" · "+result.report.status+" · "+result.report.findings.length);
      setAccepted(false);
    } catch (e) {
      setNotice(String(e));
    } finally {
      finished = true;
      if (timer) clearInterval(timer);
      setActivePlan(undefined);
      setLive(undefined);
      setBusy(false);
      setProgress("");
    }
  }
  async function view(n: TourRow) {
    setBusy(true);
    setNotice("");
    setVision("");
    setImage(undefined);
    const ref = { ticket: report?.report.run_id, key: n.key, sha: n.sha256 };
    try {
      const res = await send({ action: "image", ...ref });
      setImage({ ...ref, src: res.image });
    } catch (e) {
      setNotice(String(e));
    } finally {
      setBusy(false);
    }
  }
  async function analyze() {
    if (!image) return;
    setBusy(true);
    setNotice("");
    setVision("");
    try {
      const ref = { ticket: image.ticket, key: image.key, sha: image.sha };
      const info = await send({ action: "provider", ...ref });
      if (
        await askConfirm(
          tr("仅发送当前预览截图，可能含有业务信息。确认调用一次模型？") +
            "\n" +
            info.name,
          tr("确认发送"),
        )
      ) {
        const result = await send({
          action: "vision",
          ...ref,
          approved: info.digest,
        });
        setVision(result.review);
      }
    } catch (e) {
      setNotice(String(e));
    } finally {
      setBusy(false);
    }
  }
  const [records, setRecords] = useState<TourRow>();
  async function readArchive(offset: number, row?: TourRow) {
    setBusy(true);
    reset();
    try {
      if (row) {
        const saved = await send({action: "archive", ticket: row.ticket, sha: row.sha});
        if (saved.report.run_id !== row.ticket || saved.sha !== row.sha) throw Error(tr("无法核对原始记录"));
        setReport(saved);
      } else {
        const result = await send({action: "history", offset});
        setRecords({...result, offset});
      }
    } catch (error) {
      setNotice(row ? tr("无法核对原始记录") : String(error));
    } finally {
      setBusy(false);
    }
  }
  const valid = localEntry(url);
  const suggestedActions = unique("candidates");
  return (
    <div className={archive ? "tour-history" : "ui-studio"}>
      {archive ? <p>{tr(paired ? "当前配对期间的巡检。重新配对后不显示此前的记录。" : "按时间倒序，选择记录可查看原始计划、结果和截图。")}</p> : <>
      {goal && <div className="site-goal">
        <button className="button button-secondary" disabled={busy} onClick={back}>{tr("修改测试目标")}</button>
        <h2>{tr("网站测试计划")}</h2>
        <p>{goal}</p>
        <strong>{tr("先检查哪个网站？")}</strong>
      </div>}
      <div className="uit-title">
        <ScanLine size={23} />
        <strong>{tr("UI 自动巡检")}</strong>
        <small>TESTOS / BROWSER</small>
      </div>
      <p>
        {tr(
          "先检查入口页，再选择允许探索的页面和操作。仅用于已授权的本机开发站点。",
        )}
      </p>
      </>}
      <fieldset disabled={busy}>
        {paired && (
          <label>
            {tr("本机配对码")}
            <input
              type="password"
              autoComplete="off"
              placeholder="testos ui-connect"
              value={code}
              onChange={(e) => {
                setCode(e.target.value);
                setRecords(undefined);
                reset();
              }}
            />
            <small>
              {tr("在本机项目终端运行")}{" "}
              <code>uv run testos ui-connect --origin {origin}</code>
            </small>
          </label>
        )}
        {archive ? <>
          <div className="uit-options">
            <button className="button button-secondary" disabled={paired && !code.trim()} onClick={() => readArchive(0)}>
              {tr("读取巡检记录")}
            </button>
            {report && <button className="button button-secondary" onClick={reset}>{tr("返回巡检记录")}</button>}
          </div>
          {records && !report && <div>
            {!records.items.length && <p>{tr("未找到已保存的巡检。")}</p>}
            {records.items.map((row: TourRow) => <button key={row.ticket} className="tour-record"
              disabled={!row.sha} onClick={() => readArchive(records.offset, row)}>
              <small>{new Date(row.time).toLocaleString()} · {row.ticket.slice(0,8)}</small>
              <strong>{row.sample ? tr("离线样例") : row.target}</strong>
              <span>{verdict(row.status)}</span>
            </button>)}
            {records.offset > 0 && <button className="button button-secondary" onClick={() => readArchive(records.offset - 20)}>{tr("较新记录")}</button>}
            {records.more && <button className="button button-secondary" onClick={() => readArchive(records.offset + 20)}>{tr("较早记录")}</button>}
          </div>}
        </> : <>
        <label>
          {tr("入口网址")}
          <input
            type="url"
            autoFocus={!!goal && !url && !paired}
            placeholder="http://127.0.0.1:3001/"
            value={url}
            onChange={(e) => {
              setUrl(e.target.value);
              onUrl?.(e.target.value);
              reset();
            }}
          />
        </label>
        {url && !valid && <div role="alert">
          <p>{tr("本机巡检仅支持 http://127.0.0.1[:端口]/路径，不含账号、查询参数或锚点。远程站点请在团队任务中选择已授权目标。")}</p>
          {teamTarget && <button className="button button-secondary" onClick={teamTarget}>{tr("打开团队测试任务")}</button>}
        </div>}
        {goal && <div className="site-scope">
          <strong>Playwright · Chromium</strong>
          <ol>
            <li>{tr("检查入口页加载与布局，记录页面异常。")}</li>
            <li>{tr("发现链接和可交互控件。选中允许的页面和操作后，再次确认运行。")}</li>
            <li>{tr("生成报告，列出证据、异常和未测项。")}</li>
          </ol>
          <p>{tr("未覆盖登录、表单提交及完整业务流程。不会自动点击所有按钮或判定业务通过。")}</p>
        </div>}
        <div className="uit-options">
          {(
            [
              ["mobile", "追加窄屏"],
              ["dark", "追加暗色"],
              ["pixels", "保存截图"],
            ] as const
          ).map(([k, label]) => (
            <label key={k}>
              <input
                type="checkbox"
                checked={options[k]}
                onChange={() => {
                  setOptions({ ...options, [k]: !options[k] });
                  setAccepted(false);
                }}
              />
              {tr(label)}
            </label>
          ))}
        </div>
        {report && !report.report.sample && (
          <div className="uit-choices">
            {[
              [
                tr("允许访问页面"),
                Array.from(new Set([...pages, ...unique("suggested_pages")])),
                pages,
                setPages,
              ],
              [
                tr("允许加载资源"),
                Array.from(new Set([...assets, ...unique("suggested_assets")])),
                assets,
                setAssets,
              ],
              [
                tr("允许执行操作"),
                Array.from(new Set([...actions, ...suggestedActions])),
                actions,
                setActions,
              ],
            ].map(
              ([title, items, selected, set]: any) =>
                items.length > 0 && (
                  <details key={title} open>
                    <summary>
                      {title} · {selected.length}/{items.length}
                    </summary>
                    {items.map((v: string) => (
                      <label key={v}>
                        <input
                          type="checkbox"
                          checked={selected.includes(v)}
                          onChange={() => set(toggle(selected, v))}
                        />
                        {v.startsWith("{")
                          ? JSON.parse(v).path +
                            " · " +
                            (JSON.parse(v).test_id || JSON.parse(v).kind) +
                            " · " +
                            (JSON.parse(v).dialog_id ||
                              JSON.parse(v).ordinal ||
                              "")
                          : v}
                      </label>
                    ))}
                  </details>
                ),
            )}
          </div>
        )}
        {!activePlan && (!goal || valid) && <TourFlow plan={{
          origin: "", pages: [url.trim(), ...pages], assets,
          toggles: actions.map(s => JSON.parse(s)), pixels: options.pixels,
          views: options.mobile ? ["desktop","mobile"] : ["desktop"],
          themes: options.dark ? ["light","dark"] : ["light"],
        }} />}
        <label className="uit-consent">
          <input
            type="checkbox"
            disabled={!valid || (paired && !code.trim())}
            checked={accepted}
            onChange={(e) => setAccepted(e.target.checked)}
          />
          <ShieldCheck size={16} />
          {tr("已核对同源 GET、所选交互与截图范围，确认使用隔离测试数据")}
        </label>
        <div className="uit-options">
          <button
            className="button button-primary"
            disabled={!accepted || !valid || (paired && !code.trim())}
            onClick={() => perform()}
          >
            <Play size={15} />
            {tr(goal ? report ? "按当前范围复测" : "开始探索与检查" : "开始巡检")}
          </button>
          {!goal && <button
            className="button button-secondary"
            disabled={paired && !code.trim()}
            onClick={() => {
              reset();
              setUrl("");
              void perform(true);
            }}
          >
            {tr("运行离线故障样例")}
          </button>}
        </div>
        </>}
      </fieldset>
      {notice && (
        <p className="notice" role="alert">
          {notice}
        </p>
      )}
      {activePlan && <TourFlow plan={activePlan} pending live={live} />}
      {busy && !activePlan && (
        <div role="status">
          <progress /> {progress || tr("正在处理")}
        </div>
      )}
      {report && cov && (
        <div className="uit-report">
          <h2>{tr("本次运行结果")} · {report.report.sample ? tr("离线样例") : tr("本机巡检")}</h2>
          <p role="status">{verdict(report.report.status)} · {report.report.status} · {tr("检查发现")} {report.report.findings.length}</p>
          {!archive && <p>{tr("巡检结果可从执行中心或测试报告中的「UI 巡检记录」重新打开。")}</p>}
          <small data-run={report.report.run_id}>{tr("运行编号")} · {report.report.run_id}</small>
          {report.report.original && <p>{tr("首次运行")} · {report.report.original} · {report.report.retest}</p>}
          {report.plan && <details className="tour-origin">
            <summary>{tr("查看原始计划")}</summary>
            <p>{report.plan.origin} · {report.plan.views.join(" / ")} · {report.plan.themes.join(" / ")}</p>
            <p>{tr("允许访问页面")} · {report.plan.pages.join(" · ")}</p>
            <p>{tr("允许加载资源")} · {report.plan.assets.join(" · ") || "—"}</p>
            <p>{tr("允许执行操作")} · {report.plan.toggles.length}</p>
            <small>{tr("原始计划摘要")} · {report.report.plan_hash}</small>
            <pre>{JSON.stringify(report.plan, null, 2)}</pre>
          </details>}
          {report.report.status === "REVIEW" &&
            !report.report.sample &&
            !report.report.original && (
              <details>
                <summary>Codex / WorkBuddy</summary>
                <p>
                  {tr(
                    "向开发 Agent 提供以下指令，启动等待后按原计划复测一次。",
                  )}
                </p>
                <code>
                  {tr(
                    "读取以下目录的 agent.json 和 plan.json，只修复应用并更新服务。完成后将 report_sha256 写入同目录 retest.request，不修改原始证据。",
                  )}{" "}
                  {report.folder}
                </code>
                <div>
                  <button
                    className="button button-secondary"
                    disabled={busy && !waiting}
                    onClick={() =>
                      waiting ? (stop.current = true) : void watch()
                    }
                  >
                    {tr(waiting ? "停止等待" : "等待修复并按原计划复测")}
                  </button>
                </div>
              </details>
            )}
          {report.plan && <TourFlow key={report.report.run_id} plan={report.plan} result={report.report} locate={locate}/>}
          <p>{tr("已验证控件")} {cov.verified}/{cov.discovered}</p>
          <p>{tr("按环境统计，失败也计入已验证。")} {tr("未验证的控件不能作为通过依据。")}</p>
          {report.report.gaps.some((g: TourRow) => g.reason === "blocked_origin") && (
            <p className="notice" role="note">{tr("页面加载成功仍可能缺少依赖。请核对站点依赖和本机响应是否发生变化，再在授权范围内复测。仅凭拦截无法判定是应用缺陷。")}</p>
          )}
          {report.report.gaps.map((g: TourRow, i: number) => (
            <p key={i}>
              {g.key} · {gapText(g)}
              {g.reason.startsWith("blocked_") && <small> · {g.reason}</small>}
            </p>
          ))}
          {nodes.map((n) => (
            <details key={n.key} open ref={el => {
              if (el) evidence.current.set(n.key, el);
              else evidence.current.delete(n.key);
            }}>
              <summary>
                {n.key} · {report.routes?.[n.page]} · {n.navigation}
              </summary>
              {report.report.findings
                .filter((f: TourRow) => f.key === n.key)
                .map((f: TourRow) => (
                  <p key={f.rule}>
                    {f.rule} · {tr(report.rules[f.rule])} × {f.value}
                  </p>
                ))}
              {n.state.checks?.map((c: TourRow) => (
                <p key={c.id} className={c.result === "FAIL" ? "tour-failure" : ""}>
                  {report.plan?.toggles.filter((a: TourRow) => a.path === report.routes[n.page])[c.id]?.test_id ?? "#" + c.id}
                  {" · "}{interaction(c)} · {c.result}
                </p>
              ))}
              {report.report.cases.some((c: TourRow) => c.key === n.key && c.result === "UNTESTED") &&
                <details>
                  <summary>{tr("未验证控件与原因")}</summary>
                  {report.report.cases.filter((c: TourRow) => c.key === n.key && c.result === "UNTESTED")
                    .map((c: TourRow) => <p key={c.ordinal}>#{c.ordinal + 1} · {c.control} · {explain(c.reason)}</p>)}
                </details>}
              {n.sha256 && (
                <button
                  className="button button-secondary"
                  disabled={busy}
                  onClick={() => view(n)}
                >
                  <Camera size={14} />
                  {tr("查看巡检截图")}
                </button>
              )}
              {image?.key === n.key && (
                <div>
                  {n.state.checks?.length > 0 && <small>{tr("页面截图在交互前采集。")}</small>}
                  <img src={image?.src} alt={n.key} />
                  <button
                    disabled={busy}
                    className="button button-secondary"
                    onClick={analyze}
                  >
                    {tr("AI 视觉复核")}
                  </button>
                  {vision && <p>{vision}</p>}
                </div>
              )}
            </details>
          ))}
          <details>
            <summary>{tr("页面地图与组件计划")}</summary>
            {report.report.runs.map((r: TourRow) => (
              <p key={r.profile}>
                {r.profile} ·{" "}
                {r.edges
                  .map(
                    (e: TourRow) =>
                      "P" +
                      e.from +
                      " → " +
                      (e.to < 0 ? "—" : "P" + e.to) +
                      " (" +
                      e.reason +
                      ")",
                  )
                  .join(" · ")}
              </p>
            ))}
            {report.report.cases.slice(0, 120).map((c: TourRow, i: number) => (
              <p key={i}>
                {c.key} · {c.control} · {tr(c.method)} · {c.result}
              </p>
            ))}
          </details>
          <small>
            {tr("本机证据目录")} · {report.folder}
          </small>
        </div>
      )}
    </div>
  );
}
