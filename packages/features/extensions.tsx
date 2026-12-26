"use client";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  Blocks,
  PackagePlus,
  X,
  ChevronRight,
  Download,
  Layers,
  Gauge,
  Monitor,
  Database,
  Globe,
  ShieldCheck,
  Search,
  ArrowRight,
} from "lucide-react";
import { translate as tr } from "@testos/i18n";
import { askConfirm } from "@testos/ui/decision";
import {
  type Slot,
  type Choice,
  type Action,
  official,
  marketEntries,
  checked,
  readSlots,
  update,
  opKinds,
} from "@testos/platform/extensions";
import {
  type Bundle,
  type Recipe,
  type Extension,
  pack,
  maxBytes,
  newer,
} from "@testos/platform/extension-sdk";
import { capabilities } from "@testos/platform/workflow";
import { extensionUsage, statusOf } from "@testos/platform/projects";
import { inputLabels } from "@testos/platform/inputs";
import { useProjects } from "./project-space";
import {
  loadMarket,
  refreshMarket,
  type Market,
} from "@testos/platform/registry";

type Registry = {
  choices: Choice[];
  show: (id?: string) => void;
  pending?: Choice;
  consume: () => void;
  choose: (value: Choice) => void;
};
const Store = createContext<Registry>({
  choices: [],
  show: () => {},
  consume: () => {},
  choose: () => {},
});
export const useExtensions = () => useContext(Store);
export const recipeTitle = (c: Choice) =>
  c.bundle.manifest.id.startsWith("testos.")
    ? tr(c.recipe.name)
    : c.recipe.name;
const icons: Record<string, typeof Layers> = {
  "testos.data": Database,
  "testos.assert": ShieldCheck,
  "testos.browser": Monitor,
  "testos.http": Globe,
  "testos.performance": Gauge,
};
const descriptions: Record<string, string> = {
  "testos.quality": "组合代码检查、交互核验与页面缺口统计",
  "testos.data": "页面路径、公开样本与需求输入",
  "testos.assert": "使用本轮巡检证据核验交互或提取指标",
  "testos.http": "仅限桌面本机 GET · 2xx 与响应关键字",
  "testos.browser": "桌面、窄屏和暗色页面检查",
  "testos.performance": "复用团队已批准的回归场景",
};
export function routeOf(r: Recipe) {
  return [
    ...r.steps.map((p) =>
      [
        p.input && tr(inputLabels[p.input]),
        p.op === "get" ? "GET · k6" : tr(capabilities[opKinds[p.op]].title),
        p.mobile && tr("窄屏"),
        p.dark && tr("暗色"),
        p.field,
      ]
        .filter(Boolean)
        .join(" · "),
    ),
    tr("汇总报告"),
  ].join(" → ");
}
function supports(r: Recipe, localOnly?: boolean) {
  return !localOnly || !r.steps.some(p => p.op === "load" || p.op === "replay");
}
function requirements(r: Recipe) {
  return [
    ...new Set(
      r.steps.map((p) =>
        tr(
          {
            browser: "本机浏览器或已配对的执行器",
            get: "桌面端 · 本机 k6",
            source: "桌面端 · 工程目录",
            replay: "团队已批准场景",
            load: "团队已批准场景",
            assert: "本轮 UI 证据",
            measure: "本轮 UI 证据",
          }[p.op],
        ),
      ),
    ),
  ].join(" · ");
}
type Library = {
  slots: Slot[];
  error: string;
  ready: boolean;
  change: (b: Bundle, a: Action) => Promise<void>;
};
const LibraryContext = createContext<Library | null>(null);

export function ExtensionProvider({ children }: { children: ReactNode }) {
  const index = useProjects();
  const key = index?.key + ".extensions.1";
  const [slots, set] = useState<Slot[]>([]);
  const [pending, send] = useState<Choice>();
  const [error, warn] = useState("");
  const [ready, init] = useState(false);
  const [view, toggle] = useState<string>();
  const revision = useRef(0);
  const reload = useCallback(async () => {
    const rev = ++revision.current;
    try {
      const list = await readSlots(localStorage.getItem(key));
      if (rev === revision.current) {
        set(list);
        warn("");
        init(true);
      }
    } catch (e) {
      if (rev === revision.current) {
        warn(String(e));
        set([]);
        init(false);
      }
    }
  }, [key]);
  useEffect(() => {
    void reload();
    const refresh = (e: StorageEvent) => {
      if (!e.key || e.key === key) void reload();
    };
    window.addEventListener("storage", refresh);
    return () => {
      revision.current++;
      window.removeEventListener("storage", refresh);
    };
  }, [reload]);
  useEffect(() => {
    if (!pending) return;
    const t = setTimeout(() => send(undefined), 15000);
    return () => clearTimeout(t);
  }, [pending]);
  const choices = slots
    .filter((s) => s.enabled)
    .flatMap((s) =>
      s.current.manifest.recipes.filter(r => supports(r, index.port.localOnly)).map((recipe) => ({
        bundle: s.current,
        recipe,
      })),
    );
  useEffect(() => {
    toggle(undefined);
  }, [index.port.page]);
  async function change(bundle: Bundle, action: Action) {
    const commit = async () => {
      const old = slots.find(
        (s) => s.current.manifest.id === bundle.manifest.id,
      );
      const raw = localStorage.getItem(key);
      const list = await readSlots(raw);
      const current = list.find(
        (s) => s.current.manifest.id === bundle.manifest.id,
      );
      if (JSON.stringify(old) !== JSON.stringify(current))
        throw Error(tr("扩展状态已更改，请重新操作"));
      const next = update(
        list,
        await checked(bundle),
        action,
        old?.current.sha256,
      );
      if (localStorage.getItem(key) !== raw)
        throw Error(tr("扩展状态已更改，请重新操作"));
      localStorage.setItem(key, JSON.stringify(next));
    };
    try {
      if (navigator.locks) await navigator.locks.request(key, commit);
      else await commit();
    } finally {
      await reload();
    }
  }
  return (
    <Store.Provider
      value={{
        choices,
        show: (id) => {
          if (index.port.page === "new") toggle(id ?? "");
          else index.go({ page: "extensions", id });
        },
        pending,
        consume: () => send(undefined),
        choose: (c) => {
          toggle(undefined);
          send(c);
          if (index.port.page !== "new") index.go({ page: "new" });
        },
      }}
    >
      <LibraryContext.Provider value={{ slots, change, error, ready }}>
        {children}
        {view !== undefined && index.port.page === "new" && (
          <ExtensionCatalog
            quick={{ id: view, close: () => toggle(undefined) }}
          />
        )}
      </LibraryContext.Provider>
    </Store.Provider>
  );
}

export function ExtensionCenter() {
  return <ExtensionCatalog />;
}

function ExtensionCatalog({
  quick,
}: {
  quick?: { id: string; close: () => void };
}) {
  const { choose } = useExtensions();
  const { slots, change, error, ready } = useContext(LibraryContext)!;
  const index = useProjects();
  const initial = quick?.id ?? index.jump?.id;
  const dialog = useRef<HTMLDialogElement>(null);
  const [query, search] = useState("");
  const [operation, filterBy] = useState("");
  const kinds = Object.keys(opKinds) as Array<keyof typeof opKinds>;
  const [tab, select] = useState(0);
  const [focus, inspect] = useState(initial ?? "");
  const [notice, say] = useState("");
  const [busy, wait] = useState(false);
  const [incoming, preview] = useState<Bundle>();
  const [market, setMarket] = useState<Market>();
  const [network, setNetwork] = useState<
    "idle" | "sync" | "online" | "unavailable"
  >("idle");
  const request = useRef(0);
  useEffect(() => {
    const current = ++request.current;
    void loadMarket().then((cached) => {
      if (current === request.current) setMarket(cached);
    });
    return () => {
      request.current++;
    };
  }, []);
  async function refresh() {
    const current = ++request.current;
    setNetwork("sync");
    say("");
    try {
      const next = await refreshMarket();
      if (current === request.current) {
        setMarket(next);
        setNetwork("online");
      }
    } catch {
      const previous = await loadMarket();
      if (current === request.current) {
        setMarket(previous);
        setNetwork("unavailable");
      }
    }
  }
  const remote = market?.bundles ?? [];
  const visible = (m: Extension) => m.recipes.some(r => supports(r, index.port.localOnly));
  const available = marketEntries(remote).filter(visible);
  const installedCount = slots.filter(s => visible(s.current.manifest)).length;
  const publisher = (m: Extension) =>
    !m.id.startsWith("testos.")
      ? "本地文件 · 作者未验证"
      : remote.some((b) => b.manifest === m) ||
          slots.some(
            (s) => s.current.manifest === m && "signature" in s.current,
          )
        ? "官方签名"
        : "内置目录";
  const updates = available.filter((m) =>
    slots.some(
      (s) =>
        s.current.manifest.id === m.id &&
        newer(m.version, s.current.manifest.version),
    ),
  );
  const catalog =
    tab === 1
      ? slots.map((s) => s.current.manifest)
      : [
          ...available,
          ...slots
            .map((s) => s.current.manifest)
            .filter((m) => m.id.startsWith("local.")),
        ];
  const installed = (m: Extension) =>
    slots.find((s) => s.current.manifest.id === m.id);
  const items = catalog.filter((m) => {
    const recipes = m.recipes.filter(r => supports(r, index.port.localOnly) &&
      (!operation || r.steps.some(s => s.op === operation)));
    if (!recipes.length) return false;
    const cur = installed(m);
    if (tab === 1 && !cur) return false;
    if (tab === 2 && (!cur || !newer(m.version, cur.current.manifest.version)))
      return false;
    return [
      m.name,
      m.id,
      tr(descriptions[m.id] || "本地扩展"),
      ...recipes.map((r) => r.name + " " + tr(r.name) + " " + routeOf(r)),
    ]
      .join(" ")
      .toLowerCase()
      .includes(query.toLowerCase().trim());
  });
  const m =
    incoming?.manifest ??
    items.find((p) => p.id === focus) ??
    (quick ? items[0] : undefined);
  function dismiss() {
    if (busy) return;
    preview(undefined);
    inspect("");
    quick?.close();
  }
  const opened = !!m;
  useEffect(() => {
    const d = dialog.current;
    if (!opened || !d) return;
    d.showModal();
    return () => d.close();
  }, [opened]);
  const slot = m && installed(m);
  const refs = m
    ? index.rows.filter(
        (row) =>
          (!index.id || index.id === row.project) &&
          (row.version?.nodes ?? row.run?.plan ?? []).some((n) =>
            n.origin?.startsWith(m.id + "@"),
          ),
      )
    : [];
  const Icon = (m && icons[m.id]) ?? Layers;
  async function apply(action: Action, text: string) {
    if (!m) return;
    wait(true);
    say("");
    try {
      const b =
        action === "install"
          ? (incoming ??
            remote.find((b) => b.manifest === m) ??
            (await pack(m)))
          : slot!.current;
      if (
        !(await askConfirm(
          [
            b.manifest.name + " · " + b.manifest.version,
            action === "rollback"
              ? "→ " + slot?.previous?.manifest.version
              : action === "install" && slot
                ? slot.current.manifest.version + " → " + b.manifest.version
                : "",
            tr("仅更改模板库，不执行测试。已生成的工作流保留原步骤。"),
            tr("关联版本与运行") + " · " + refs.length,
            "SHA-256 · " +
              (action === "rollback" ? slot!.previous!.sha256 : b.sha256),
          ]
            .filter(Boolean)
            .join("\n"),
          text,
          action === "remove",
        ))
      )
        return;
      await change(b, action);
      preview(undefined);
      inspect(m.id);
      search("");
      if (!quick) select(action === "remove" ? 0 : 1);
      say(text + " · " + tr("已完成"));
    } catch (e) {
      say(String(e));
    } finally {
      wait(false);
      requestAnimationFrame(() => {
        const d = dialog.current;
        if (d?.open && !d.contains(document.activeElement)) d.focus();
      });
    }
  }
  async function read(file: File) {
    wait(true);
    say("");
    preview(undefined);
    try {
      if (file.size > maxBytes) throw Error("32 KiB");
      const verified = await checked(JSON.parse(await file.text()), true);
      inspect("");
      preview(verified);
    } catch (e) {
      say(tr("扩展校验失败") + " · " + String(e));
    } finally {
      wait(false);
    }
  }
  function download(b: Bundle) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(
      new Blob([JSON.stringify(b)], { type: "application/json" }),
    );
    a.download = b.manifest.id + "-" + b.manifest.version + ".json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1500);
  }
  const message = (notice || error) && (
    <div className="ext-notice" role="status">
      {error || notice}
    </div>
  );
  const detail = m && (
    <dialog
      ref={dialog}
      className="ext-detail"
      aria-labelledby="ext-name"
      onKeyDown={(e) => e.stopPropagation()}
      onCancel={(e) => {
        e.preventDefault();
        dismiss();
      }}
    >
      <header>
        {quick ? (
          <select
            aria-label={tr("选择扩展包")}
            value={m.id}
            disabled={busy}
            onChange={(e) => {
              inspect(e.target.value);
              say("");
            }}
          >
            {items.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </select>
        ) : (
          <strong>{tr("查看扩展")}</strong>
        )}
        <button
          type="button"
          className="button button-secondary"
          disabled={busy}
          aria-label={tr("关闭")}
          onClick={dismiss}
        >
          <X size={16} />
        </button>
      </header>
      {message}
      <article key={m.id + m.version}>
        <div className="ext-brand">
          <Icon />
          <div>
            <h2 id="ext-name">{m.name}</h2>
            <small>
              {tr(publisher(m))} · {m.id} · v{m.version}
            </small>
          </div>
        </div>
        <p>{tr("仅更改模板库，不执行测试。已生成的工作流保留原步骤。")}</p>
        <div className="ext-actions">
          {(!slot ||
            incoming ||
            newer(m.version, slot.current.manifest.version)) && (
            <button
              className="button button-primary"
              disabled={busy || !ready}
              onClick={() => apply("install", tr(slot ? "更新" : "安装"))}
            >
              {tr(slot ? "更新" : "安装")}
            </button>
          )}
          {incoming ? (
            <button
              className="button button-secondary"
              disabled={busy}
              onClick={dismiss}
            >
              {tr("取消")}
            </button>
          ) : (
            slot && (
              <>
                <button
                  className="button button-secondary"
                  disabled={busy}
                  onClick={() =>
                    apply("toggle", tr(slot.enabled ? "停用" : "启用"))
                  }
                >
                  {tr(slot.enabled ? "停用" : "启用")}
                </button>
                {slot.previous && (
                  <button
                    className="button button-secondary"
                    disabled={busy}
                    onClick={() => apply("rollback", tr("切换版本"))}
                  >
                    {tr("切换版本")} · {slot.previous.manifest.version}
                  </button>
                )}
                <button
                  className="button button-secondary"
                  disabled={busy}
                  onClick={() => apply("remove", tr("卸载"))}
                >
                  {tr("卸载")}
                </button>
              </>
            )
          )}
        </div>
        <h4>
          {tr("包含模板")} · {m.recipes.filter(r => supports(r,index.port.localOnly)).length}
        </h4>
        {m.recipes.filter(r => supports(r,index.port.localOnly)).map((r) => (
          <div className="ext-recipe" key={r.id}>
            <span>
              <strong>
                {m.id.startsWith("testos.") ? tr(r.name) : r.name}
              </strong>
              <small>{routeOf(r)}</small>
              <small>{requirements(r)}</small>
            </span>
            {slot?.enabled &&
              !incoming &&
              slot.current.manifest.version === m.version && (
                <button
                  disabled={
                    busy || (index.web && r.steps.some((p) => p.op === "get"))
                  }
                  className="button button-secondary"
                  onClick={() => choose({ bundle: slot.current, recipe: r })}
                >
                  {tr(index.port.page === "new" ? "加入工作流" : "使用模板")}
                  <ArrowRight size={14} />
                </button>
              )}
          </div>
        ))}
        {slot && (
          <details>
            <summary>
              {tr("关联版本与运行")} · {refs.length}
            </summary>
            {refs.map((row) => (
              <p key={row.scope + row.id}>
                {row.name} · {row.id.slice(0, 8)}
              </p>
            ))}
          </details>
        )}
        {(incoming || slot) && (
          <small>SHA-256 · {(incoming ?? slot!.current).sha256}</small>
        )}
      </article>
    </dialog>
  );
  if (quick) return detail;
  return (
    <section
      className="dc ext-center"
      data-page="extensions"
      aria-labelledby="ext-title"
    >
      <header className="dc-header">
        <div>
          <h1 id="ext-title">{tr("扩展中心")}</h1>
          <p>{tr("管理扩展包和工作流模板")}</p>
        </div>
        <div className="dc-actions">
          <button
            className="button button-primary"
            disabled={busy || network === "sync" || !!m}
            onClick={refresh}
          >
            {tr(network === "sync" ? "正在刷新" : "刷新市场")}
          </button>
          <label className="decision-file">
            <PackagePlus size={16} />
            {tr("本地安装")}
            <input
              type="file"
              accept=".json"
              disabled={busy || !ready}
              onChange={(e) => {
                const f = e.target.files?.[0];
                e.target.value = "";
                if (f) void read(f);
              }}
            />
          </label>
        </div>
      </header>
      <nav className="dc-tabs" aria-label={tr("扩展中心")}>
        {["探索市场", "已安装", "更新", "开发者"].map((k, i) => (
          <button
            key={k}
            disabled={busy}
            aria-pressed={i === tab}
            onClick={() => {
              select(i);
              filterBy("");
              inspect("");
              preview(undefined);
              search("");
              say("");
            }}
          >
            {tr(k)}
            {i === 1 && <b>{installedCount}</b>}
            {i === 2 && updates.length > 0 && <b>{updates.length}</b>}
          </button>
        ))}
      </nav>
      {tab !== 3 && (
        <div className="dc-tools">
          <label>
            <Search size={16} />
            <input
              type="search"
              placeholder={tr("搜索扩展或模板")}
              aria-label={tr("搜索扩展或模板")}
              value={query}
              disabled={busy}
              onChange={(e) => search(e.target.value)}
            />
          </label>
          <select aria-label={tr("按测试能力筛选")} value={operation} disabled={busy}
            onChange={e => { filterBy(e.target.value); inspect(""); }}>
            <option value="">{tr("全部测试能力")}</option>
            {kinds.map(op => {
              const count = catalog.filter(m => (tab !== 2 || updates.includes(m)) &&
                m.recipes.some(r => supports(r, index.port.localOnly) && r.steps.some(s => s.op === op))).length;
              return count > 0 && <option key={op} value={op}>
                {op === "get" ? "GET · k6" : tr(capabilities[opKinds[op]].title)} ({count})
              </option>;
            })}
          </select>
        </div>
      )}
      {tab !== 3 && (
        <p className="dc-note" role="status" data-registry={network}>
          {network === "unavailable" &&
            tr("市场不可用或校验失败，保留原目录") + " · "}
          {tr(
            market
              ? network === "online"
                ? "官方市场已同步"
                : "已验证缓存"
              : "内置目录",
          )}
          {market
            ? " · #" +
              market.index.sequence +
              " · " +
              market.bundles.length +
              " " +
              tr("扩展包")
            : " · " + tr("刷新市场获取官方更新")}
        </p>
      )}
      {!m && message}
      {tab === 3 ? (
        <article className="ext-dev dc-list">
          <h3>TestOS SDK · v1</h3>
          <p>
            {tr(
              "离线声明包只描述内置步骤。禁止脚本、凭据、执行授权和自定义判定。",
            )}
          </p>
          <pre>{JSON.stringify(example, null, 2)}</pre>
          <button
            className="button button-secondary"
            onClick={async () => download(await pack(example))}
          >
            <Download size={16} />
            {tr("下载示例包")}
          </button>
        </article>
      ) : (
        <div className="dc-list" aria-busy={!ready && !error}>
          {items.map((item) => {
            const cur = installed(item),
              Mark = icons[item.id] ?? Layers;
            const open = () => {
              inspect(item.id);
              say("");
            };
            return (
              <article className="dc-row" key={item.id} data-package={item.id}>
                <div className="dc-name">
                  <span className="dc-mark">
                    <Mark size={23} />
                  </span>
                  <div>
                    <h2>
                      <button
                        className="ext-open"
                        disabled={busy}
                        onClick={open}
                      >
                        {item.name}
                      </button>
                    </h2>
                    <span>{tr(descriptions[item.id] || "本地扩展")}</span>
                    <p>
                      {item.recipes.length} {tr("模板")} · {tr(publisher(item))}
                    </p>
                  </div>
                </div>
                <div className="dc-meta">
                  <span
                    className="dc-state"
                    data-tone={cur?.enabled ? "good" : "neutral"}
                  >
                    <i />
                    {tr(cur ? (cur.enabled ? "已启用" : "已停用") : "可安装")}
                  </span>
                  <small>
                    v{cur?.current.manifest.version ?? item.version}
                    {cur &&
                      newer(item.version, cur.current.manifest.version) &&
                      " → v" + item.version}
                  </small>
                </div>
                <div className="dc-ops">
                  <button
                    className="button button-secondary dc-manage"
                    disabled={busy}
                    onClick={open}
                  >
                    {tr(cur ? "管理" : "查看详情")}
                    <ChevronRight size={15} />
                  </button>
                </div>
              </article>
            );
          })}
          {!items.length && (
            <div className="dc-empty">
              <Blocks size={26} />
              {tr(
                query.trim()
                  ? "未找到匹配项"
                  : tab === 2
                    ? "暂无可用更新"
                    : tab === 1 && !installedCount
                      ? "请从探索或本地文件安装"
                      : "未找到匹配项",
              )}
            </div>
          )}
        </div>
      )}
      {detail}
    </section>
  );
}
const example = {
  sdk: 1,
  id: "local.demo",
  name: "Responsive UI",
  version: "1.0.0",
  recipes: [
    {
      id: "coverage",
      name: "Mobile coverage",
      steps: [
        { op: "browser", mobile: true },
        { op: "measure", field: "loaded" },
      ],
    },
  ],
};

export function TemplateLibrary({close,personal,append=false}:{
  close:()=>void;
  personal:{id:string;name:string;route:string;time:string;use:()=>void;configured?:()=>void}[];
  append?:boolean;
}){

  const {choices,choose,show}=useExtensions();
  const [market,update]=useState<Market>();
  const [status,state]=useState("idle");
  const [filter,search]=useState("");
  const [tab,switchTab]=useState("official");
  const project=useProjects();
  const key="testos.templates.favorites."+project.key;
  const [stars,favorite]=useState<string[]>(()=>{
    try{const list=JSON.parse(localStorage.getItem(key)||"[]");return Array.isArray(list)?list:[]}catch{return []}
  });
  const revision=useRef(0);
  useEffect(()=>{
    const id=++revision.current;
    void loadMarket().then(cache=>{if(id===revision.current)update(cache)});
    return ()=>{revision.current++};
  },[]);
  async function sync(){
    const id=++revision.current;
    state("sync");
    try{const result=await refreshMarket();if(id===revision.current){update(result);state("online")}}
    catch{if(id===revision.current)state("offline")}
  }
  const available=marketEntries(market?.bundles);
  const entries=available.flatMap(manifest=>manifest.recipes.map(recipe=>({manifest,recipe})));
  const installed=choices.map(c=>({manifest:c.bundle.manifest,recipe:c.recipe}));
  const list=tab==="installed"?installed:tab==="stars"?[...entries,...installed.filter(e=>!available.some(m=>m.id===e.manifest.id))]:entries;
  const items=list.filter(({manifest:m,recipe:r})=>supports(r,project.port.localOnly)&&(tab!=="stars"||stars.includes(m.id+"/"+r.id))&&
    [tr(r.name),m.name,routeOf(r)].join(" ").toLowerCase().includes(filter.trim().toLowerCase()));
  const own=personal.filter(p=>(p.name+" "+p.route).toLowerCase().includes(filter.trim().toLowerCase()));
  return <section className="template-browser" aria-label={tr("模板库")}>
    <div className="wf-bar">
      <h2>{tr("模板库")}</h2>
      {append&&<button className="button button-secondary" onClick={()=>show()}>
        <Blocks size={15}/>{tr("浏览扩展模板")}
      </button>}
      <button className="button button-secondary" disabled={status==="sync"} onClick={()=>void sync()}>{tr("刷新官方模板")}</button>
      <button className="button button-secondary" onClick={close} aria-label={tr("关闭模板库")}><X size={16}/></button>
    </div>
    {append&&<small>{tr("模板会追加到当前工作流，保留已有步骤。插入后仍需确认执行。")}</small>}
    <small role="status">{tr(status==="sync"?"正在验证目录":status==="offline"?"无法更新，保留本机目录":status==="online"?"官方签名":market?"已验证缓存":"内置目录")}</small>
    <div className="wf-bar">
      {["official","installed","personal","stars"].map((id,i)=><button key={id} aria-pressed={tab===id} className={"button "+(tab===id?"button-primary":"button-secondary")} onClick={()=>switchTab(id)}>{tr(["官方模板","已安装","我的模板","已收藏"][i])}</button>)}
      <input type="search" aria-label={tr("搜索模板")} placeholder={tr("搜索模板")} value={filter} onChange={e=>search(e.target.value)}/>
    </div>
    {tab==="personal"?<>
      <small>{tr(append?"插入结构会清除目标和输入。连同配置插入会保留原参数和输入，两者都不会复制执行授权。":"复用已保存的工作流结构，不复制目标、数据和执行授权。")}</small>
      <div className="template-grid">
        {!personal.length&&<p>{tr("保存工作流后，可在这里重新打开任一版本。")}</p>}
        {!!personal.length&&!own.length&&<p>{tr("暂无匹配模板")}</p>}
        {own.map(p=>
          <article key={p.id}><small>{p.time}</small><strong>{p.name}</strong><p>{p.route}</p>
            <div className="wf-bar">
              <button className="button button-primary" onClick={p.use}>{tr(append?"插入结构":"使用模板")}</button>
              {p.configured&&<button className="button button-secondary" onClick={p.configured}>{tr("连同配置插入")}</button>}
            </div>
          </article>)}
      </div>
    </>:<div className="template-grid">
      {!items.length&&<p>{tr("暂无匹配模板")}</p>}
      {items.map(({manifest:m,recipe:r})=>{
        const id=m.id+"/"+r.id,star=stars.includes(id);
        const choice=choices.find(c=>c.bundle.manifest.id===m.id&&c.recipe.id===r.id&&c.bundle.manifest.version===m.version);
        return <article key={id}>
          <small>{m.name} · v{m.version}</small>
          <strong>{tr(r.name)}</strong>
          <p>{routeOf(r)}</p>
          <small>{[...new Set(r.steps.map(p=>capabilities[opKinds[p.op]].driver))].join(" · ")}</small>
          <div className="wf-bar">
            <button className="button button-secondary" aria-pressed={star} onClick={()=>{
              const next=star?stars.filter(v=>v!==id):[...stars,id];
              favorite(next);try{localStorage.setItem(key,JSON.stringify(next))}catch{/* session only */}
            }}>{tr(star?"取消收藏":"收藏")}</button>
            <button className="button button-primary" onClick={()=>{if(choice){choose(choice);close()}else show(m.id)}}>{tr(choice?(append?"插入模板":"使用模板"):"查看与安装")}</button>
          </div>
        </article>
      })}
    </div>}
  </section>
}
export function ExtensionMenu({
  filter = "",
  compact = false,
}: {
  filter?: string;
  compact?: boolean;
}) {
  const { choices, choose, show } = useExtensions();
  const matches = choices.filter((c) =>
    (recipeTitle(c) + " " + c.bundle.manifest.name + " " + routeOf(c.recipe))
      .toLowerCase()
      .includes(filter.toLowerCase().trim()),
  );
  if (!matches.length && filter) return null;
  return (
    <details className="ext-menu" open={filter ? true : undefined}>
      <summary>
        {tr("扩展模板")} · {matches.length}
      </summary>
      <div>
        {matches.map((c) => (
          <button key={c.bundle.sha256 + c.recipe.id} onClick={() => choose(c)}>
            <Layers size={15} />
            <span>
              <strong>{recipeTitle(c)}</strong>
              <small>
                {compact ? c.bundle.manifest.name : routeOf(c.recipe)}
              </small>
            </span>
          </button>
        ))}
      </div>
      <button className="button button-secondary" onClick={() => show()}>
        <Blocks size={15} />
        {tr("浏览扩展模板")}
      </button>
    </details>
  );
}

export function Recommendations({
  steps,
  quick,
  properties,
}: {
  steps: string[];
  quick: boolean;
  properties?: { mobile?: boolean; dark?: boolean; after: number[] }[];
}) {
  const { choices, choose, show } = useExtensions();
  const [catalog,setCatalog]=useState(official);
  const localOnly = useProjects().port.localOnly;
  useEffect(()=>{
    let active=true;
    void loadMarket().then(cache=>{if(active&&cache)setCatalog(marketEntries(cache.bundles))});
    return ()=>{active=false};
  },[]);
  function matches(recipe: Recipe) {
    if (!supports(recipe,localOnly)) return false;
    const list = recipe.steps.filter(
      (p) => p.op !== "assert" && p.op !== "measure",
    );
    return (
      list.length === steps.length &&
      list.every((p, i) => {
        const node = properties?.[i];
        return (
          opKinds[p.op] === steps[i] &&
          (p.op !== "get" || quick) &&
          (!node ||
            ((!node.dark || p.dark) &&
              (!node.mobile || p.mobile) &&
              Array.isArray(node.after) &&
              node.after.join(",") === (i ? String(i - 1) : "")))
        );
      })
    );
  }
  const ready = choices.filter((c) => matches(c.recipe)).slice(0, 3);
  const suggestions = catalog
    .filter(
      (m) =>
        m.recipes.some(matches) &&
        !choices.some((c) => c.bundle.manifest.id === m.id),
    )
    .slice(0, 2);
  if (!ready.length && !suggestions.length) return null;
  return (
    <details className="ext-menu">
      <summary>
        {tr("匹配模板")} · {ready.length + suggestions.length}
      </summary>
      <small>
        {tr("按步骤匹配。选用模板时使用模板参数，请重新核对目标。")}
      </small>
      <div>
        {ready.map((c) => (
          <button
            type="button"
            key={c.bundle.sha256 + c.recipe.id}
            onClick={() => choose(c)}
          >
            <Layers size={14} />
            <span>
              {recipeTitle(c)}
              <small>{routeOf(c.recipe)}</small>
            </span>
          </button>
        ))}
        {suggestions.map((m) => (
          <button type="button" key={m.id} onClick={() => show(m.id)}>
            <Blocks size={14} />
            <span>
              {m.name}
              <small>{tr("查看扩展")} · {m.recipes.filter(matches).map(r=>routeOf(r)).join(" / ")}</small>
            </span>
          </button>
        ))}
      </div>
    </details>
  );
}
export function ExtensionHistory() {
  const c = useProjects();
  const { choices } = useExtensions();
  const history = extensionUsage(c.rows, c.id);
  if (!history.length) return null;
  return (
    <details className="ext-history">
      <summary>
        {tr("扩展使用记录")} · {history.length}
      </summary>
      {history.map(
        ({ id, origin, recent, comparable, blocked, deltas, count }) => {
          const [packName, hash] = origin.split("#");
          const source = choices.find(
            (k) =>
              k.bundle.sha256 === hash && packName.endsWith("/" + k.recipe.id),
          );
          return (
            <div className="ext-recipe" key={id}>
              <span>
                <strong>
                  {recent.name} · {source ? recipeTitle(source) : packName}
                </strong>
                <small>
                  {packName} · {hash.slice(0, 10)} · {tr("运行")} {count} ·{" "}
                  {tr("受阻")} {blocked.length}
                </small>
                {!source && <small>{tr("原模板未启用，保留已编译步骤")}</small>}
                {!!deltas.length && (
                  <small>
                    {tr("近期观察值")} · {deltas.join(" / ")}
                  </small>
                )}
                {!comparable && count > 1 && (
                  <small>{tr("未找到可比运行")}</small>
                )}
              </span>
              <div className="ext-actions">
                {blocked.length > 0 && (
                  <button
                    className="button button-secondary"
                    onClick={() => c.open(blocked[0], "execution")}
                  >
                    {tr("查看最近受阻记录")}
                  </button>
                )}
                {comparable && (
                  <button
                    className="button button-secondary"
                    onClick={() => c.open(comparable, "execution")}
                  >
                    {tr("上次可比运行")}
                  </button>
                )}
                <button
                  className="button button-secondary"
                  onClick={() => c.open(recent, "execution")}
                >
                  {tr("最近一次")}
                </button>
                {!c.current?.archived &&
                  statusOf(recent.run!) !== "running" && (
                    <button
                      className="button button-secondary"
                      onClick={() => c.open(recent, "new")}
                    >
                      {tr("载入原计划复测")}
                    </button>
                  )}
              </div>
            </div>
          );
        },
      )}
    </details>
  );
}
