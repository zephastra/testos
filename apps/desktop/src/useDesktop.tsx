import { Home } from "@testos/features/layout";
import { type LocalModels } from "./ModelPanel";
import { osApps } from "@/lib/os-apps";
import { useState, useEffect } from "react";
import { FolderOpen, Cloud, FlaskConical, ChevronRight } from "lucide-react";
import { useLocale } from "@/lib/i18n";
import { type Row, invoke, call, primary, Raw, smoke } from "./desktopRuntime";
declare const __TESTOS_TEAMS__: boolean;
export function useDesktop() {
  const teams = __TESTOS_TEAMS__;
  const { locale } = useLocale();
  const t = (zh: string, en: string) => (locale === "en-US" ? en : zh);
  const [start, setStart] = useState<Row>({ recent: [] }),
    [p, setP] = useState<Row>(),
    [result, setResult] = useState<Row>();
  const [models, setModels] = useState<LocalModels>({ items: [], active: "" });
  const [ticket, setTicket] = useState("");
  const [inspectPanel,setInspectPanel]=useState(false);
  const [settingsSection, setSettingsSection] = useState<"models"|"updates">("models");
  const [setup, setSetup] = useState(false);
  const [tab, setTab] = useState(0),
    [busy, setBusy] = useState("startup"),
    [error, fail] = useState(""),
    [confirm, ask] = useState(""),
    [query, search] = useState("");
  const [form, update] = useState<Row>({
      url: "",
      token: "",
      text: "",
      index: 0,
    }),
    [draft, setDraft] = useState<Row>({});
  const nav = [
    t("主页", "Home"),
    t("项目", "Project"),
    t("补测", "AI tests"),
    t("实验室", "Lab"),
    t("证据", "Evidence"),
    t("历史", "History"),
  ];
  const [remote, setRemote] = useState(false);
  async function restore(disconnect = false) {
    try {
      await invoke("local_workspace", { disconnect });
      setRemote(false);
    } catch (e) {
      fail(String(e));
      setRemote(false);
    }
  }
  const [goal, setGoal] = useState("");
  const [pythonPath, setPythonPath] = useState("");
  const [server, setServer] = useState(
    localStorage.getItem("testos.server") || "https://testos.zephastra.com",
  );
  const [destination, setDestination] = useState("/console");
  const [connectionError, setConnectionError] = useState("");
  async function signedTeam(api: string, user: Row) {
    const site = new URL(api).origin;
    await invoke("workspace", {
      server: site,
      path: "/console",
      login: { api, user },
    });
    setServer(site);
    setRemote(true);
  }
  function team(path = "/console") {
    if (!teams) return;
    setDestination(path);
    setConnectionError("");
    ask("team");
  }
  async function connect() {
    if (!teams) return;
    try {
      await invoke("workspace", { server, path: destination });
      setRemote(true);
      localStorage.setItem("testos.server", server.trim());
      ask("");
    } catch (e) {
      setConnectionError(String(e));
    }
  }
  function launch() {
    search("");
    ask("search");
  }
  const [taskGoal, setTaskGoal] = useState("");
  function intent(value: string) {
    ask("");
    fail("");
    setGoal(value);
    setTaskGoal(value.trim());
    go(10);
  }
  const local: Record<string, number> = {
    home: 0,
    new: 10,
    spaces: 1,
    execution: 11,
    issues: 12,
    integrations: 13,
    extensions: 14,
    ai: 2,
    regressions: 1,
    evidence: 5,
    assets: 6,
    drivers: 7,
    settings: 8,
  };
  function go(next: number) {
    setSetup(false);
    setTab(next);
  }
  function openSettings(section: "models"|"updates") {
    setSettingsSection(section);
    if (tab === 0 || tab === 10) setSetup(true);
    else go(8);
  }
  function visit(id: string) {
    if(id === "settings") {
      ask(""); fail(""); openSettings("models"); return;
    }
    setInspectPanel(false);
    setTaskGoal("");
    ask("");
    fail("");
    const index = local[id];
    if (index === undefined) team(osApps.find((a) => a.id === id)?.href);
    else if ([5, 11, 12].includes(index)) void run("history", { tab: index });
    else go(index);
  }
  const recentTasks: Row[] = start.recent;
  const apps = osApps.filter((a) => a.id in local).map(a =>
    !teams && a.id === "spaces" ? { ...a, title: t("项目", "Projects"),
      description: t("管理本地项目", "Manage local projects") } : a);
  const extras = [
    ...(teams ? [{
      title: t("同步与离线草稿", "Sync and drafts"),
      Icon: Cloud,
      action: () => {
        ask("");
        go(9);
      },
    }] : []),
    {
      title: t("打开项目", "Open project"),
      Icon: FolderOpen,
      action: () => run("pick"),
    },
    {
      title: t("状态模型实验室", "State model lab"),
      Icon: FlaskConical,
      action: () => {
        ask("");
        go(3);
      },
    },
    ...(teams ? [{
      title: t("团队工作空间", "Team workspace"),
      Icon: Cloud,
      action: () => team(),
    }] : []),
  ];
  const root = p?.root,
    target = p?.targets[form.index];
  function change(patch: Row) {
    update({ ...form, ...patch });
    setDraft({});
  }
  const [view, setView] = useState(1);
  function show(data: Row) {
    setView(1);
    setResult(data);
    go(4);
  }
  async function refresh() {
    const s = await call("startup");
    setStart(s);
    return s;
  }
  async function run(op: string, args: Row = {}) {
    ask("");
    fail("");
    if (op === "suite") {
      const id = crypto.randomUUID();
      args = { ...args, ticket: id };
      setTicket(id);
    }
    setBusy(op);
    try {
      if (op === "startup") {
        const s = await refresh();
        update({ ...form, url: s.url });
        if (s.smoke) await smoke(s);
        else setModels(await call("models"));
        return;
      }
      if (op === "pick" || op === "inspect") {
        const folder = args.root || (await call("pick"));
        if (!folder) return;
        const selectedPython =
          args.python ?? (folder === p?.root ? p?.python_override : "");
        const data = await call("inspect", {
          root: folder,
          python: selectedPython,
        });
        setPythonPath(data.python_override || "");
        if (data.comparison) {
          setP(undefined);
          show(data.comparison);
        } else {
          setP(data);
          setInspectPanel(!args.quick && args.intent===undefined);
          if (args.quick) {
            if (data.suite.cases) ask("suite");
            else if (data.cases) ask("examples");
            else
              fail(
                t(
                  "未找到可执行的测试，已保留扫描结果。请检查需求和驱动缺口。",
                  "No executable tests. Review requirements and driver gaps.",
                ),
              );
          }
          setResult(undefined);
          change({ index: 0, text: args.intent ?? "", token: "" });
          go(args.intent !== undefined || (tab === 2 && op === "pick") ? 2 : 1);
        }
      } else if (op === "history") {
        setStart({ ...start, history: await call(op) });
        go(args.tab ?? 5);
        return;
      } else if (op === "ai") {
        setDraft(
          await call(op, {
            ...form,
            id: form.provider ?? models.active,
            root,
            snapshot: p?.snapshot,
            target,
            digest: draft.digest,
          }),
        );
        return;
      } else {
        const data = await call(op, { root, ...args });
        if (!data) return;
        show(data);
        if (["suite", "watch", "static", "examples", "extra"].includes(op))
          setP(await call("inspect", { root, python: p?.python_override }));
      }
      await refresh();
    } catch (e) {
      fail(String(e));
    } finally {
      setBusy("");
    }
  }
  useEffect(() => {
    void run("startup");
  }, []);
  useEffect(() => {
    function key(e: KeyboardEvent) {
      if (
        e.ctrlKey &&
        e.key.toLowerCase() === "k" &&
        !busy &&
        !remote &&
        !confirm
      ) {
        e.preventDefault();
        search("");
        ask("search");
      }
    }
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [busy, confirm, remote]);
  useEffect(() => {
    document.querySelector(".os-main")?.scrollTo(0, 0);
  }, [tab, busy]);
  const open = (
    <button className={primary} onClick={() => run("pick")}>
      <FolderOpen size={17} />
      {t("打开项目", "Open project")}
    </button>
  );
  const recent = (q: string) =>
    start.recent
      .filter((r: Row) => r.root.toLowerCase().includes(q.toLowerCase()))
      .slice(0, 10)
      .map((r: Row) => (
        <button className="drow" key={r.root} onClick={() => run("inspect", r)}>
          <FolderOpen size={19} />
          <span>
            <b>{r.project}</b>
            <small>{r.root}</small>
          </span>
          {r.time.slice(0, 10)}
          <ChevronRight size={16} />
        </button>
      ));
  const plan =
    confirm === "extra"
      ? draft.plan
      : confirm === "examples"
        ? p?.examplePlan
        : p?.suitePlan;
  const details = t("原始证据", "Raw evidence");
  return {
    locale,
    t,
    start,
    p,
    result,
    models,
    setModels,
    settingsSection, setSettingsSection, setup, setSetup, openSettings,
    ticket,
    tab,
    go,
    busy,
    error,
    confirm,
    ask,
    query,
    search,
    form,
    draft,
    nav,
    remote,
    restore,
    goal,
    setGoal,
    pythonPath,
    setPythonPath,
    server,
    setServer,
    connectionError,
    team,
    connect,
    launch,
    taskGoal,
    intent,
    local,
    visit,
    inspectPanel,
    recentTasks,
    apps,
    extras,
    root,
    target,
    change,
    view,
    setView,
    show,
    run,
    signedTeam,
    teams,
    open,
    recent,
    plan,
    details,
  };
}
export type DesktopContext = ReturnType<typeof useDesktop>;
