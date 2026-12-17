import {TeamBinding} from "@testos/features/project-space";
import { useEffect, useState } from "react";
import { useLocale } from "@/lib/i18n";
import { StatusBadge } from "@/components/ui";
type Row = Record<string, any>;
type Asset = {
  kind: string;
  content: Row;
  version: number;
  dirty: boolean;
  scope: string;
  remote?: Row;
};
const primary = "button button-primary",
  secondary = "button button-secondary";
const uid = () => crypto.randomUUID().replaceAll("-", "");
const pretty = (x: any) => JSON.stringify(x, null, 2);
function read(key: string) {
  return JSON.parse(localStorage.getItem("testos.desk." + key) || "[]");
}
function save(key: string, value: any) {
  localStorage.setItem("testos.desk." + key, JSON.stringify(value));
}
function sample(kind: string) {
  const base = { id: "local-" + uid().slice(0, 8), title: "" };
  if (kind === "dataset")
    return { ...base, parameters: {}, preparation: "", cleanup: "" };
  if (kind === "test_case")
    return {
      ...base,
      steps: [""],
      expected_result: "",
      checks: [
        {
          kind: "browser",
          metric: "browser_assertion",
          expression: "visible",
          step_index: 0,
          requirement: { id: "", version: 1, criterion_id: "c1" },
        },
      ],
    };
  return {
    ...base,
    description: "",
    source_ref: "desktop",
    source_version: "1",
    confirmed: false,
    criteria: [{ id: "c1", description: "" }],
  };
}
export function Hub({
  active,
  goal,
  openWeb,
  signedTeam,
  call,
}: {
  active: boolean;
  goal: string;
  signedTeam: (api: string, user: Row) => Promise<void>;
  openWeb: (p: string) => void;
  call: (op: string, args: Row) => Promise<any>;
}) {
  const { locale } = useLocale();
  const t = (cn: string, en: string) => (locale === "en-US" ? en : cn);
  const tabs = [
    t("离线资产", "Assets"),
    t("AI 任务", "AI tasks"),
    t("执行节点", "Node"),
    t("连接账号", "Connect"),
  ];
  const [tab, setTab] = useState(0),
    [user, setUser] = useState<Row>(),
    [api, url] = useState("https://testos.zephastra.com/api"),
    [email, mail] = useState(""),
    [password, pw] = useState(""),
    [tenant, org] = useState("default");
  const [notice, note] = useState(""),
    [busy, working] = useState(false);
  const [assets, setAssets] = useState<Asset[]>(() => read("assets")),
    [kind, change] = useState("requirement"),
    [editor, edit] = useState(""),
    [selected, select] = useState<Asset>();
  const [drafts, setDrafts] = useState<Row[]>(() => read("drafts")),
    [tasks, setTasks] = useState<Row[]>([]),
    [targets, setTargets] = useState<Row[]>([]),
    [target, pick] = useState("");
  const [title, name] = useState(""),
    [criteria, spec] = useState(""),
    [address, site] = useState(""),
    [environment, env] = useState("test");
  const [device, setDevice] = useState(""),
    [pending, setPending] = useState<Row>(),
    [nodes, setNodes] = useState<Row[]>([]),
    [jobs, results] = useState<Row[]>([]),
    [node, choose] = useState(""),
    [pair, models] = useState("");
  const scope = user
    ? JSON.stringify([api, user.tenant_id, user.principal_id])
    : "";
  function request(action: string, body?: Row, extra: Row = {}) {
    return call("cloud", {
      api,
      session: user?.access_token,
      action,
      body,
      ...extra,
    });
  }
  async function perform(fn: () => Promise<void>) {
    working(true);
    note("");
    try {
      await fn();
    } catch (e) {
      note(String(e));
    } finally {
      working(false);
    }
  }
  function store(items: Asset[]) {
    save("assets", items);
    setAssets(items);
    edit("");
    select(undefined);
  }
  function saveDrafts(items: Row[]) {
    save("drafts", items);
    setDrafts(items);
  }
  function modify(a?: Asset) {
    select(a);
    edit(pretty(a?.content || sample(kind)));
  }
  function persist() {
    const data = JSON.parse(editor);
    const type = selected?.kind || kind;
    if (
      !/^[a-zA-Z0-9_-]{1,128}$/.test(data.id) ||
      !data.title?.trim() ||
      (selected && data.id !== selected.content.id)
    )
      throw Error(
        t("检查 ID 和标题，已有 ID 不可修改", "Check title and immutable ID"),
      );
    if (
      type === "dataset" &&
      Object.keys(data.parameters || {}).some((k) =>
        /password|passwd|secret|token|authorization|cookie|api.?key/i.test(k),
      )
    )
      throw Error("Credential fields forbidden");
    if (type === "requirement") data.confirmed = false;
    const row = {
      scope: selected?.scope || "",
      kind: type,
      version: selected?.version || 0,
      content: data,
      dirty: true,
      remote: selected?.remote,
    };
    if (
      !selected &&
      assets.some(
        (a) =>
          a.scope === row.scope && a.content.id === data.id && a.kind === type,
      )
    )
      throw Error("Duplicate ID");
    store(
      selected
        ? assets.map((a) => (a === selected ? row : a))
        : [row, ...assets],
    );
  }
  async function pull() {
    const all = await Promise.all(
      ["requirements", "dataset", "test_case"].map((k) => request(k)),
    );
    const next = [...assets];
    for (const r of all.flat()) {
      if (r.tenant_id !== user?.tenant_id) throw Error("Tenant mismatch");
      const i = next.findIndex(
        (a) => a.kind === r.kind && a.content.id === r.id && a.scope === scope,
      );
      const row = {
        scope,
        kind: r.kind,
        version: r.version,
        content: r.content,
        dirty: false,
      };
      if (i < 0) next.push(row);
      else if (r.version > next[i].version)
        next[i] = next[i].dirty ? { ...next[i], remote: r } : row;
    }
    store(next);
    note(
      t(
        "已拉取最新版本，冲突项保留两份内容",
        "Latest versions loaded. Conflicts retain both copies.",
      ),
    );
  }
  async function push(a: Asset) {
    if (!user || (a.scope && a.scope !== scope) || a.remote) return;
    const r = await request("publish", a.content, { base: a.version });
    if (
      r.kind !== a.kind ||
      r.id !== a.content.id ||
      r.tenant_id !== user.tenant_id
    )
      throw Error("Unexpected asset response");
    store(
      assets.map((x) =>
        x === a
          ? {
              scope,
              kind: r.kind,
              content: r.content,
              version: r.version,
              dirty: false,
            }
          : x,
      ),
    );
  }
  async function refresh() {
    const [list, available] = await Promise.all([
      request("tasks"),
      request("targets"),
    ]);
    setTasks(list);
    setTargets(available);
    pick(available[0]?.id || "");
  }
  async function submit(d: Row) {
    const auth = targets.find((a) => a.id === target);
    if (!auth) return;
    const payload = {
      goal: d.goal,
      requirements: d.requirements,
      target_url: address,
      target: auth.target,
      authorization: auth.id,
      environment,
    };
    const key = JSON.stringify([scope, d.id, payload]);
    const ids = read("requests");
    let id = ids.find((r: Row) => r.key === key)?.id;
    if (!id) {
      id = uid();
      save("requests", [{ key, id }, ...ids]);
    }
    const response = await request("plan", { ...payload, request_id: id });
    saveDrafts(
      drafts.map((x) => (x === d ? { ...x, cloud: response.id, scope } : x)),
    );
    await refresh();
  }
  async function status() {
    setNodes(
      (await request("nodes")).filter(
        (n: Row) => n.id.startsWith("desk-") && n.enabled && n.attached,
      ),
    );
    results(await request("jobs"));
  }
  useEffect(() => {
    if (!device || !user) return;
    let live = true,
      timer: number;
    async function pulse() {
      try {
        const r = await request("pulse", { installation: device });
        if (live) {
          setPending(r.jobs[0]);
          timer = window.setTimeout(pulse, 8000);
        }
      } catch (e) {
        if (live) {
          setDevice("");
          setPending(undefined);
          note(String(e));
        }
      }
    }
    void pulse();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [device, user]);
  function reset() {
    setDevice("");
    setPending(undefined);
    setTasks([]);
    setTargets([]);
    setNodes([]);
    results([]);
    choose("");
    edit("");
    select(undefined);
    autoPull(false);
    setUser(undefined);
    pw("");
  }
  const [auto, autoPull] = useState(false);
  useEffect(() => {
    if (!auto || !user || busy || editor || !active || tab !== 0) return;
    const timer = window.setTimeout(() => void perform(pull), 60000);
    return () => clearTimeout(timer);
  }, [auto, user, busy, editor, active, tab, assets]);
  if (!active) return null;
  const missing = !user && (
    <button className={secondary} onClick={() => setTab(3)}>
      {t("连接账号以同步", "Connect to sync")}
    </button>
  );
  return (
    <div className="desk hub" style={{ display: active ? "grid" : "none" }}>
      <section>
        <div className="os-panel-heading">
          <h2>{t("工作空间同步", "Workspace sync")}</h2>
          <span>
            {user
              ? user.display_name + " · " + user.tenant_id + " · " + api
              : t("本地模式", "Local")}
            {device ? " · " + t("正在接收任务", "Listening") : ""}
          </span>
        </div>
        {active&&user&&<TeamBinding key={scope} scope={scope} api={api} tenant={user.tenant_id} request={request}/>}
        <div className="ws-tabs">
          {tabs.map((v, i) => (
            <button
              key={v}
              aria-selected={tab === i}
              onClick={() => {
                setTab(i);
                note("");
              }}
            >
              {v}
            </button>
          ))}
        </div>
        {notice && (
          <p role="status" className="notice">
            {notice}
          </p>
        )}
        <fieldset disabled={busy}>
          {tab === 3 ? (
            <>
              {user ? (
                <>
                  <button
                    disabled={!api.replace(/\/$/, "").endsWith("/api")}
                    className={primary}
                    onClick={() => perform(() => signedTeam(api.trim(), user))}
                  >
                    {t(
                      "使用当前账号打开团队工作台",
                      "Continue to team workspace",
                    )}
                  </button>
                  <p>
                    {t(
                      "需要同站点 /api。此操作将替换已有团队视图。",
                      "Requires same-site /api. Replaces the current team view.",
                    )}
                  </p>
                  <button
                    className={secondary}
                    onClick={() =>
                      perform(async () => {
                        try {
                          await request("logout", {});
                        } finally {
                          reset();
                        }
                      })
                    }
                  >
                    {t("退出同步账号", "Sign out")}
                  </button>
                </>
              ) : (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    void perform(async () => {
                      const r = await request("login", {
                        email,
                        password,
                        tenant_id: tenant,
                      });
                      pw("");
                      edit("");
                      select(undefined);
                      setUser(r);
                      setTab(0);
                    });
                  }}
                >
                  <p>
                    {t(
                      "同步与网站登录相互独立。仅填写可信 TestOS API，密码不会保存。",
                      "Use a trusted TestOS API. Sign-in is separate from the website.",
                    )}
                  </p>
                  <label>
                    TestOS API
                    <input
                      required
                      value={api}
                      onChange={(e) => {
                        url(e.target.value);
                        pw("");
                      }}
                    />
                  </label>
                  <label>
                    {t("租户", "Tenant")}
                    <input
                      required
                      value={tenant}
                      onChange={(e) => org(e.target.value)}
                    />
                  </label>
                  <label>
                    {t("邮箱", "Email")}
                    <input
                      required
                      type="email"
                      value={email}
                      onChange={(e) => mail(e.target.value)}
                    />
                  </label>
                  <label>
                    {t("密码", "Password")}
                    <input
                      required
                      type="password"
                      autoComplete="off"
                      value={password}
                      onChange={(e) => pw(e.target.value)}
                    />
                  </label>
                  <button className={primary}>
                    {t("连接同步服务", "Connect")}
                  </button>
                </form>
              )}
            </>
          ) : tab === 0 ? (
            <>
              <p>
                {t(
                  "本地保存非敏感内容。拉取不会覆盖未提交的修改。发布前请核对内容与账号。",
                  "Use non-sensitive data. Review content and account before publishing.",
                )}
              </p>
              <div className="actions">
                <select
                  disabled={!!editor}
                  value={kind}
                  onChange={(e) => change(e.target.value)}
                >
                  <option value="requirement">{trName(0)}</option>
                  <option value="dataset">{trName(1)}</option>
                  <option value="test_case">{trName(2)}</option>
                </select>
                <button
                  className={primary}
                  disabled={!!editor}
                  onClick={() => modify()}
                >
                  {t("新建草稿", "New draft")}
                </button>
                {missing || (
                  <button
                    disabled={!!editor}
                    className={secondary}
                    onClick={() => perform(pull)}
                  >
                    {t("拉取团队资产", "Pull assets")}
                  </button>
                )}
              </div>
              {user && (
                <label>
                  <input
                    type="checkbox"
                    style={{ width: "auto" }}
                    checked={auto}
                    onChange={(e) => autoPull(e.target.checked)}
                  />{" "}
                  {t(
                    "浏览资产时每分钟拉取一次，编辑时暂停。发布仍需确认。",
                    "Refresh every minute while browsing. Editing pauses refresh. Publish manually.",
                  )}
                </label>
              )}
              {editor ? (
                <>
                  <Editor
                    value={editor}
                    edit={edit}
                    english={locale === "en-US"}
                  />
                  <div className="actions">
                    <button
                      className={primary}
                      onClick={() => perform(async () => persist())}
                    >
                      {t("保存本地草稿", "Save draft")}
                    </button>
                    <button className={secondary} onClick={() => edit("")}>
                      {t("取消", "Cancel")}
                    </button>
                  </div>
                </>
              ) : (
                assets
                  .filter((a) => !a.scope || a.scope === scope)
                  .map((a, i) => (
                    <details key={i}>
                      <summary>
                        {a.content.title} · {a.kind} · v{a.version}{" "}
                        {a.remote
                          ? t("冲突", "Conflict")
                          : a.dirty
                            ? t("待发布", "Draft")
                            : ""}
                      </summary>
                      <pre>{pretty(a.content)}</pre>
                      <div className="actions">
                        <button className={secondary} onClick={() => modify(a)}>
                          {t("编辑", "Edit")}
                        </button>
                        {user && a.dirty && !a.remote && (
                          <button
                            className={primary}
                            onClick={() => perform(() => push(a))}
                          >
                            {t("确认发布此版本", "Publish version")}
                          </button>
                        )}
                      </div>
                      {a.remote && (
                        <>
                          <pre>{pretty(a.remote.content)}</pre>
                          <button
                            className={secondary}
                            onClick={() =>
                              store(
                                assets.map((x) =>
                                  x === a
                                    ? {
                                        ...a,
                                        version: a.remote!.version,
                                        remote: undefined,
                                      }
                                    : x,
                                ),
                              )
                            }
                          >
                            {t(
                              "保留本地修改，改以此云端版本为基准",
                              "Rebase local edits on this version",
                            )}
                          </button>
                        </>
                      )}
                    </details>
                  ))
              )}
            </>
          ) : tab === 1 ? (
            <>
              <label>
                {t("测试目标", "Goal")}
                <input
                  value={title}
                  maxLength={4000}
                  onChange={(e) => name(e.target.value)}
                />
              </label>
              <label>
                {t("验收需求", "Requirements")}
                <textarea
                  rows={4}
                  value={criteria}
                  onChange={(e) => spec(e.target.value)}
                  maxLength={16000}
                />
              </label>
              <div className="actions">
                <button className={secondary} onClick={() => name(goal)}>
                  {t("带入首页目标", "Use home goal")}
                </button>
                <button
                  disabled={
                    title.trim().length < 3 || criteria.trim().length < 3
                  }
                  className={primary}
                  onClick={() => {
                    saveDrafts([
                      { id: uid(), goal: title, requirements: criteria },
                      ...drafts,
                    ]);
                    name("");
                    spec("");
                  }}
                >
                  {t("保存离线任务", "Save offline task")}
                </button>
                {missing || (
                  <button
                    className={secondary}
                    onClick={() => perform(refresh)}
                  >
                    {t(
                      "刷新团队任务和授权目标",
                      "Refresh team tasks and targets",
                    )}
                  </button>
                )}
              </div>
              {targets.length > 0 && (
                <>
                  <select value={target} onChange={(e) => pick(e.target.value)}>
                    {targets.map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.target} · {a.host} · {a.id}
                      </option>
                    ))}
                  </select>
                  <label>
                    URL
                    <input
                      value={address}
                      onChange={(e) => site(e.target.value)}
                    />
                  </label>
                  <select
                    value={environment}
                    onChange={(e) => env(e.target.value)}
                  >
                    {["test", "staging", "local"].map((s) => (
                      <option key={s}>{s}</option>
                    ))}
                  </select>
                  <p>
                    {t(
                      "提交会将需求发送到团队服务并可能产生模型费用。执行需另行确认。",
                      "Planning may incur charges. Execution requires separate approval.",
                    )}
                  </p>
                </>
              )}
              {drafts
                .filter((d) => !d.scope || d.scope === scope)
                .map((d) => (
                  <details key={d.id}>
                    <summary>
                      {d.goal} ·{" "}
                      {d.cloud
                        ? t("已提交", "Submitted")
                        : t("本地草稿", "Draft")}
                    </summary>
                    <p>{d.requirements}</p>
                    {target && user && !d.cloud && (
                      <button
                        disabled={!address}
                        className={primary}
                        onClick={() => perform(() => submit(d))}
                      >
                        {t("确认提交 AI 规划", "Submit for planning")}
                      </button>
                    )}
                  </details>
                ))}
              {tasks.map((row) => (
                <details key={row.id}>
                  <summary>
                    {row.data?.request?.goal || row.id}{" "}
                    <StatusBadge status={row.status} />
                  </summary>
                  <pre>{pretty(row.data?.plan || row.data?.request)}</pre>
                </details>
              ))}
              <button
                className={secondary}
                onClick={() => openWeb("/ai-tests")}
              >
                {t(
                  "在团队工作台审查与执行",
                  "Review and run in team workspace",
                )}
              </button>
            </>
          ) : (
            <>
              <p>
                {t(
                  "管理员可登记并接收纯数据状态模型任务。客户端不会执行远程脚本。关闭程序或停止接收后，节点会在心跳过期后离线。",
                  "Admins can register and receive data-only comparison jobs. No remote scripts.",
                )}
              </p>
              {missing || (
                <>
                  <div className="actions">
                    {device ? (
                      <button
                        className={secondary}
                        onClick={() => {
                          setDevice("");
                          setPending(undefined);
                        }}
                      >
                        {t("停止接收", "Stop listening")}
                      </button>
                    ) : (
                      <button
                        className={primary}
                        onClick={() =>
                          perform(async () => {
                            const installation =
                              localStorage.getItem("testos.install") || uid();
                            localStorage.setItem(
                              "testos.install",
                              installation,
                            );
                            const r = await request("register", {
                              installation,
                            });
                            setDevice(installation);
                            choose(r.id);
                            note(r.id);
                            await status();
                          })
                        }
                      >
                        {t("注册本机并接收任务", "Register and listen")}
                      </button>
                    )}
                    <button
                      className={secondary}
                      onClick={() => perform(status)}
                    >
                      {t("刷新节点与结果", "Refresh nodes and results")}
                    </button>
                  </div>
                  {pending && (
                    <details open>
                      <summary>{pending.id}</summary>
                      <pre>{pretty(pending)}</pre>
                      <button
                        className={primary}
                        onClick={() =>
                          perform(async () => {
                            const r = await request("evaluate", undefined, {
                              installation: device,
                              job: pending,
                            });
                            setPending(undefined);
                            note(r.gate);
                            await status();
                          })
                        }
                      >
                        {t(
                          "确认本机对比并回传结果",
                          "Approve comparison and return result",
                        )}
                      </button>
                    </details>
                  )}
                  <label>
                    {t("选择节点", "Select node")}
                    <select
                      value={node}
                      onChange={(e) => choose(e.target.value)}
                    >
                      <option value="">—</option>
                      {nodes.map((n) => (
                        <option key={n.id} value={n.id}>
                          {n.id} · {n.online ? "ONLINE" : "OFFLINE"}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    {t("规则与候选模型 JSON", "Rule and candidate JSON")}
                    <textarea
                      rows={6}
                      placeholder='{"rule": {}, "candidate": {}}'
                      value={pair}
                      onChange={(e) => models(e.target.value)}
                    />
                  </label>
                  <button
                    className={secondary}
                    disabled={!node || !pair}
                    onClick={() =>
                      perform(async () => {
                        const { rule, candidate } = JSON.parse(pair);
                        await request("queue", { node, rule, candidate });
                        models("");
                        await status();
                      })
                    }
                  >
                    {t("发送对比任务", "Send comparison")}
                  </button>
                  {jobs.map((j) => (
                    <details key={j.id}>
                      <summary>
                        {j.node} · {j.id.slice(0, 8)}{" "}
                        <StatusBadge status={j.result?.gate || j.status} />
                      </summary>
                      <pre>{pretty(j.result)}</pre>
                    </details>
                  ))}
                </>
              )}
            </>
          )}
        </fieldset>
      </section>
    </div>
  );
  function trName(i: number) {
    return [
      t("需求", "Requirement"),
      t("数据集", "Dataset"),
      t("用例", "Case"),
    ][i];
  }
}

function Editor({
  value,
  edit,
  english,
}: {
  value: string;
  edit: (s: string) => void;
  english: boolean;
}) {
  const [advanced, toggle] = useState(false);
  let row: Row;
  try {
    row = JSON.parse(value);
  } catch {
    row = {};
  }
  const labels: Record<string, string> = {
    title: "标题",
    description: "说明",
    source_ref: "来源",
    source_version: "来源版本",
    expected_result: "预期结果",
    preconditions: "前置条件",
    preparation: "准备",
    cleanup: "恢复",
    expression: "检查表达式",
    criterion_id: "标准 ID",
    version: "版本",
    id: "ID",
    steps: "步骤",
    criteria: "验收标准",
    checks: "检查",
    requirement: "关联需求",
    step_index: "步骤序号",
  };
  function fields(
    item: any,
    key: string,
    change: (v: any) => void,
  ): React.ReactNode {
    if (item !== null && typeof item === "object")
      return (
        <div>
          {Object.entries(item).map(([k, v]) => (
            <div key={k}>
              {fields(v, key ? key + "." + k : k, (next) => {
                const copy = structuredClone(item);
                copy[k] = next;
                change(copy);
              })}
            </div>
          ))}
        </div>
      );
    if (typeof item !== "string" && typeof item !== "number") return null;
    const label = english
      ? key
      : key
          .split(".")
          .map((k) => labels[k] || k)
          .join(" · ");
    return (
      <label>
        {label}
        <input
          aria-label={key}
          value={item}
          type={typeof item === "number" ? "number" : "text"}
          onChange={(e) =>
            change(
              typeof item === "number"
                ? Number(e.target.value)
                : e.target.value,
            )
          }
        />
      </label>
    );
  }
  return (
    <>
      <button className={secondary} onClick={() => toggle(!advanced)}>
        {advanced
          ? english
            ? "Form"
            : "表单"
          : english
            ? "Advanced JSON"
            : "高级 JSON"}
      </button>
      {advanced || !row?.id ? (
        <textarea
          rows={16}
          value={value}
          onChange={(e) => edit(e.target.value || " ")}
        />
      ) : (
        fields(row, "", (data) => edit(pretty(data)))
      )}
    </>
  );
}
