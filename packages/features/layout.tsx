"use client";
import {PlanContext, type PlanRequest,type PlanningSession,type Turn, AgentButton, AgentPanel, AgentContext, type AgentPage, type AssistantHost} from "./workspace-agent";
import { useEffect,useState,Fragment, type ReactNode, type ComponentType } from "react";
import { ExtensionProvider } from "./extensions";
import { CircleAlert, Clock3, Plus, Search, type LucideIcon } from "lucide-react";
import { translate as tr, useLocale } from "@testos/i18n";
import { ProjectSelector,ProjectDialog,useProjects } from "./project-space";
import { Brand } from "@testos/ui/brand";
import { CommandBar, StatusBar } from "./chrome";

type NavApp = {
  id: string;
  title: string;
  short: string;
  href: string;
  Icon: LucideIcon;
};
type LinkProps = {
  href: string;
  className: string;
  title?: string;
  children: ReactNode;
};
export function Shell({
  agent,
  apps,
  active,
  open,
  status,
  workspace,
  space,
  account,
  commands,
  overlay,
  header,
  windowControls,
  children,
  wide,
  disabled,
  platform,
}: {
  agent?: AssistantHost;
  apps: NavApp[];
  active: (app: NavApp) => boolean;
  open: () => void;
  status: string;
  workspace: string;
  space: ReactNode;
  account: ReactNode;
  commands?: ReactNode;
  overlay: ReactNode;
  header?: ReactNode;
  windowControls?: ReactNode;
  children: ReactNode;
  wide?: boolean;
  disabled?: boolean;
  platform:
    | { kind: "web"; Link: ComponentType<LinkProps> }
    | { kind: "desktop"; visit: (id: string) => void };
}) {
  const {locale}=useLocale();
  const index=useProjects();
  if(agent&&index?.id)agent={...agent,scope:JSON.stringify([agent.scope,index.id]),fallback:undefined};
  const [session,bind]=useState<PlanningSession>();
  const [selection,selectModel]=useState<{thread:string;id:string}>();
  const [history]=useState(()=>new Map<string,Turn[]>());
  useEffect(()=>{history.clear();bind(undefined);selectModel(undefined)},[agent?.scope]);
  const [request, plan] = useState<PlanRequest>();
  useEffect(() => { plan(undefined); }, [agent?.scope]);
  useEffect(() => {
    if (!request) return;
    const expiry = window.setTimeout(() => plan(undefined), 15000);
    return () => window.clearTimeout(expiry);
  }, [request]);
  const [openAgent,setOpenAgent]=useState(false);
  const [started,enable]=useState(false);
  const [context,register]=useState<AgentPage|null>(null);
  function toggleAgent(){enable(true);setOpenAgent(v=>!v)}
  useEffect(()=>{
    function keys(event:KeyboardEvent){
      if(document.querySelector(".ext-detail[open], .os-decision[open]"))return;
      if(event.key==="Escape")setOpenAgent(false);
      if((event.ctrlKey||event.metaKey)&&event.shiftKey&&event.key.toLowerCase()==="j"&&!event.repeat){event.preventDefault();toggleAgent()}
    }
    window.addEventListener("keydown",keys);
    return ()=>window.removeEventListener("keydown",keys)
  },[]);
  const current=apps.find(active);
  const source=context??agent?.fallback??{id:agent?.page||"",title:current?.title||"TestOS",facts:[current?.title||"TestOS"],hint:tr("可以询问 TestOS 的使用方法。打开计划或报告后，我可以结合页面摘要解读。")};
  const local = platform.kind === "desktop";
  const firstSystemApp = ["drivers", "extensions", "integrations", "settings"].find(id =>
    apps.some(app => app.id === id)
  );
  return (
    <div className={local ? "os-shell desktop" : "os-shell"}>
      <header className="os-topbar">
        {header ?? (
          <>
            {platform.kind === "web" ? (
              <platform.Link href="/console" className="os-brand" aria-label="TestOS">
                <Brand />
              </platform.Link>
            ) : (
              <a
                href="#home"
                className="os-brand"
                aria-label="TestOS"
                onClick={() => platform.visit("home")}
              >
                <Brand />
              </a>
            )}
            {space}
            <ProjectSelector disabled={disabled}/>
            <CommandBar open={open} disabled={disabled}>
              {commands}
            </CommandBar>
            {agent&&<AgentButton open={openAgent} toggle={toggleAgent}/>}
            {account && <div className="os-account">{account}</div>}
          </>
        )}
        {windowControls}
      </header>
      <nav className="os-rail" aria-label={tr("应用栏")}>
        {[
          ["home", "首页"], ["new", "新建测试"], ["spaces", "项目"],
          ["ai", "测试任务"], ["execution", "执行中心"], ["assets", "测试资产"],
          ["issues", "问题中心"], ["evidence", "测试报告"], ["drivers", "驱动中心"],
          ["extensions", "扩展中心"], ["integrations", "Agent 集成"], ["settings", "设置"],
        ].map(([id, label]) => {
            const a = apps.find(app => app.id === id);
            if (!a) return null;
            const content = (
              <>
                <a.Icon size={21} />
                <span>{tr(label)}</span>
              </>
            );
            const style = active(a) ? "active" : "";
            return <Fragment key={id}>
              {id === firstSystemApp && <div className="os-system-break" role="separator" aria-label={tr("系统工具")} />}
              {platform.kind === "web" ? (
              <platform.Link
                key={a.id}
                title={a.title}
                className={style}
                href={a.href}
              >
                {content}
              </platform.Link>
            ) : (
              <button
                key={a.id}
                disabled={disabled}
                title={a.title}
                className={style}
                onClick={() => platform.visit(a.id)}
              >
                {content}
              </button>
            )}
            </Fragment>;
          })}
        <button
          disabled={disabled}
          title={tr("全部应用")}
          aria-label={tr("全部应用")}
          onClick={open}
        >
          <Plus size={22} />
          <span>{tr("应用")}</span>
        </button>
      </nav>
      <ExtensionProvider key={index?.key}>
      <PlanContext.Provider value={agent ? {
          request: request?.scope === agent.scope ? request : undefined,
          consume: () => plan(undefined),
          open: () => {enable(true); setOpenAgent(true)},
          session,bind,selection,history,models:agent.models,pick:agent.pick,settings:agent.settings,
          selectModel:id=>{if(session)selectModel({thread:session.thread,id})},
          start: (goal,action="draft",options) => {
            plan({goal, action, options, scope: agent.scope});
            setOpenAgent(false);
            if (action==="draft" || action==="model") agent.newTest();
          },
        } : null}>
      <main className={wide ? "os-main os-main-workspace" : "os-main"}>
        <AgentContext.Provider value={register}>{children}</AgentContext.Provider>
      </main>
      {agent&&started&&<AgentPanel key={JSON.stringify([agent.scope,agent.page,source.id,locale])} page={source} host={agent} close={()=>setOpenAgent(false)} hidden={!openAgent}/>}
      </PlanContext.Provider>
      </ExtensionProvider>
      <ProjectDialog/>
      <StatusBar
        status={status}
        workspace={workspace}
        disabled={disabled}
        open={open}
      />
      {overlay}
    </div>
  );
}
export function Home({
  guide,
  composer,
  quick,
  more,
  recent,
  attention,
  tiles,
}: {
  guide?: ReactNode;
  composer: ReactNode;
  quick: ReactNode;
  more: ReactNode;
  recent: ReactNode;
  attention: ReactNode;
  tiles: ReactNode;
}) {
  useLocale();
  return (
    <div className="os-home">
      <section className="os-home-hero">
        <svg aria-hidden="true" className="os-signal" viewBox="0 0 460 100" fill="none">
          <defs>
            <linearGradient id="os-spectrum">
              <stop stopColor="var(--primary)" stopOpacity="0" />
              <stop offset=".36" stopColor="var(--primary)" />
              <stop offset=".78" stopColor="var(--signal)" />
              <stop offset="1" stopColor="var(--signal)" stopOpacity="0" />
            </linearGradient>
          </defs>
          {Array.from({ length: 24 }, (_, i) => (
            <path key={i} stroke="url(#os-spectrum)" strokeWidth=".85"
              opacity={0.28 + i * 0.022}
              d={`M0 ${55+i} C130 ${110-i*5} 152 ${-95+i*9} 244 ${50+i*.6} S354 ${-45+i*7} 460 ${42+i}`} />
          ))}
        </svg>
        <span className="os-eyebrow">TESTING WORKSPACE</span>
        <h1>{tr("今天，你想验证什么？")}</h1>
        <p>{tr("从业务目标开始，让 AI 规划，让测试留下证据。")}</p>
        {composer}
        <div className="os-quick-actions">{quick}</div>
        {guide}
      </section>
      <div className="os-home-grid">
        <section className="os-panel">
          <div className="os-panel-heading">
            <h2>
              <Clock3 size={18} />
              {tr("继续工作")}
            </h2>
            {more}
          </div>
          {recent}
        </section>
        <section className="os-panel">
          <div className="os-panel-heading">
            <h2><CircleAlert size={17} />{tr("需要你关注")}</h2>
          </div>
          {attention}
        </section>
      </div>
      <section className="os-applications">
        <div className="os-panel-heading">
          <h2>{tr("应用与能力")}</h2>
          <span>{tr("模块化工作空间")}</span>
        </div>
        <div className="os-app-tiles">{tiles}</div>
      </section>
    </div>
  );
}

type Command = {
  id: string;
  title: string;
  Icon: LucideIcon;
  description?: string;
  href: string;
  activate: () => void;
};
export function Launcher({
  commands,
  query,
  search,
  intent,
  children,
  Link = "a",
}: {
  commands: Command[];
  query: string;
  search: (v: string) => void;
  intent: () => void;
  children: ReactNode;
  Link?:
    | "a"
    | ComponentType<{ href: string; children: ReactNode; onClick: () => void }>;
}) {
  useLocale();
  return (
    <div className="modal-body">
      <div className="os-launch-search">
        <Search size={20} />
        <input
          autoFocus
          value={query}
          onChange={(e) => search(e.target.value)}
          placeholder={tr("搜索应用或测试任务")}
          aria-label={tr("搜索应用或测试任务")}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.nativeEvent.isComposing && query.trim())
              intent();
          }}
        />
      </div>
      <div className="os-launch-grid">
        {commands
          .filter((a) =>
            (a.title + (a.description ?? ""))
              .toLowerCase()
              .includes(query.toLowerCase()),
          )
          .map((a) => (
            <Link key={a.id} href={a.href} onClick={a.activate}>
              <a.Icon size={23} />
              <strong>{a.title}</strong>
              {a.description && <span>{a.description}</span>}
            </Link>
          ))}
      </div>
      {children}
      {query.trim() && (
        <button className="button button-primary" onClick={intent}>
          {tr("以“")}
          {query}
          {tr("”创建测试目标")}
        </button>
      )}
    </div>
  );
}
