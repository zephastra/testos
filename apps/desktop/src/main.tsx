import { ProjectProvider, ProjectSurface } from "@testos/features/project-space";
import { localTools, professional } from "./professional";
import { WindowControls } from "./WindowControls";
import { Shell } from "@testos/features/layout";
import { ExtensionCenter } from "@testos/features/extensions";
import { AgentCenter } from "@testos/features/centers";
import {readProject,suiteDetails} from "./workflow-project";
import { NewTest } from "@testos/features/new-test";
import { Live } from "./Personal";
import { Hub } from "./Hub";
import { translate as tr } from "@/lib/i18n";
import { createRoot } from "react-dom/client";
import { Cloud, ChevronDown } from "lucide-react";
import { ThemeController } from "@/components/theme-controller";
import { Loading } from "@/components/ui";
import { call, secondary, type Row } from "./desktopRuntime";
import { DesktopDialog } from "./DesktopDialog";
import { DesktopHome } from "./DesktopHome";
import { AssetsPage } from "./AssetsPage";
import { DriversPage } from "./DriversPage";
import { SettingsPage } from "./SettingsPage";
import { useDesktopUpdates } from "./UpdateCenter";
import { ProjectPage } from "./ProjectPage";
import { TaskPage } from "./TaskPage";
import { IntegrationPage } from "./IntegrationPage";
import { ReportPage } from "./ReportPage";
import { HistoryPage } from "./HistoryPage";
import "@/app/globals.css";
import "@/app/themes.css";
import "./desktop.css";

import { useDesktop } from "./useDesktop";
function App() {
  const ui = useDesktop();
  const updates = useDesktopUpdates();
  const {
    t,
    p,
    ticket,
    tab,
    go,
    busy,
    error,
    remote,
    restore,
    goal,
    server,
    team,
    launch,
    local,
    visit,
    apps,
    root,
    view,
    signedTeam,
    open,
  } = ui;
  return (
    <>
      <ThemeController />
      <ProjectProvider port={{
        localOnly:!ui.teams,
        evidence:req=>call("ui_tour",req),openFolder:()=>void ui.run("pick"),inspectPanel:ui.inspectPanel,
        records:(ui.start.history||[]).map((h:Row)=>({
          source:"desktop",id:String(h.result.path||h.result.report||""),name:h.label,time:h.time,end:h.time,
          result:h.result.gate,status:"COMPLETED",counts:h.result.counts,
          open:()=>h.result.root?void ui.run("report",h.result):ui.show(h.result)
        })),
        scope:"desktop:"+(root||"local"),root,manage:true,pick:()=>call("pick"),visit,page:remote||busy?"":Object.keys(local).find(k=>local[k]===tab)||""}}>
      <Shell windowControls={<>{updates.data?.notify && <button className={secondary}
        disabled={!!busy} onClick={()=>ui.openSettings("updates")}>{t("有新版本","Update available")}</button>}<WindowControls/></>}
        agent={remote?undefined:{
          scope:root||"local",page:String(tab),
          models:ui.models, pick:()=>call("pick"),
          ask:(payload,digest,profile)=>call("workspace_ask",{payload,digest,profile}),
          newTest:()=>{ui.setSetup(false);if(tab!==10) visit("new")},
          settings:()=>ui.openSettings("models"),
          fallback:tab===4&&ui.result?{
            id:String(ui.result.report||"report"),title:tr("运行报告"),
            facts:["Gate · "+String(ui.result.gate??"—"),"Cases · "+(ui.result.cases?.length??0),
              ...(ui.result.cases??[]).slice(0,22).map((c:any,i:number)=>"#"+(i+1)+" · "+String(c.status??"—")+" · "+(c.runs??[]).slice(0,5).map((r:any)=>String(r.status??"—")).join(" / "))],
            hint:ui.result.gate==="BLOCK"?t("这次运行被阻断。先核对失败用例和每轮结果，再决定是否复测。","Blocked. Check failed cases and rounds before replay."):t("摘要保留原始判定。请在报告中核对完整证据。","Check the full evidence before relying on this verdict.")
          }:p?.suitePlan&&[0,1,2].includes(tab)?{
            id:String(p.suite?.id||"plan"),title:t("回归计划","Regression plan"),
            facts:["Cases · "+p.suitePlan.cases.length,"Gaps · "+p.suite.gaps.length,
              ...p.suitePlan.cases.slice(0,22).map((c:any,i:number)=>"#"+(i+1)+" · "+c.driver+" × "+p.suitePlan.repetitions+" · "+(c.timeout_seconds??"—")+" s")],
            hint:t("当前为本地回归计划。仅提供驱动、轮次和未覆盖项数，不发送项目文件。","Local plan summary includes drivers, rounds and gap count, without project files.")
          }:undefined
        }}
        wide={tab === 4 && !busy && !!ui.result}
        platform={{ kind: "desktop", visit }}
        apps={apps}
        active={(a) =>
          ui.setup ? a.id==="settings" : local[a.id] === tab || (tab === 4 && a.id === "evidence")
        }
        open={launch}
        disabled={!!busy}
        status={t("本地模式", "Local mode")}
        workspace={p?.project || "LOCAL"}
        header={
          remote ? (
            <>
              {" "}
              <button className={secondary} onClick={() => restore()}>
                {t("返回本地", "Back to local")}
              </button>
              <strong>{server}</strong>
              <button className={secondary} onClick={() => restore(true)}>
                {t("关闭团队视图", "Close team view")}
              </button>
            </>
          ) : null
        }
        space={ui.teams ?
          <button className="os-space space-switch" onClick={() => team()}>
            {t("本地", "Local")}
            <small>{tr("测试工作空间")}</small>
            <ChevronDown size={14} />
          </button> : <span className="os-space">{t("本地", "Local")}<small>Alpha</small></span>
        }
        commands={ui.teams &&
          <button
            className="button button-secondary syncbutton"
            disabled={!!busy}
            onClick={() => go(9)}
          >
            <Cloud size={15} />
            {t("同步", "Sync")}
          </button>
        }
        account={ui.teams &&
          <button disabled={!!busy} onClick={() => team()}>
            <span>
              <Cloud size={16} />
            </span>
            <strong>{t("团队登录", "Sign in")}</strong>
          </button>
        }
        overlay={<DesktopDialog ui={ui} />}
      >
        {" "}
        {ui.teams && <Hub
          signedTeam={signedTeam}
          active={tab === 9}
          call={call}
          goal={goal}
          openWeb={team}
        />}
        {ui.setup && <div className="model-page"><SettingsPage ui={ui} updates={updates} /></div>}
        <div hidden={ui.setup} style={ui.setup?{display:"none"}:undefined}
          className={
            tab === 4 && !busy && ui.result
              ? "desktop-workspace"
              : [1, 2, 5, 6, 7, 10, 11, 12, 13, 14].includes(tab)
                ? "desktop-page"
                : tab === 0
                  ? "desktop-home"
                  : tab === 8
                    ? "model-page"
                    : "desk"
          }
        >
          {error && (
            <div role="alert" className="notice notice-warning">
              {error}
            </div>
          )}
          <ProjectSurface>
          {tab === 9 ? null : busy === "suite" ? (
            <Live ticket={ticket} t={t} />
          ) : busy ? (
            <Loading
              label={
                busy === "watch"
                  ? t(
                      "等待修改并复测，最多等待 120 秒…",
                      "Watching for changes for up to 120 seconds…",
                    )
                  : t("正在处理", "Working") + " · " + busy
              }
            />
          ) : tab === 0 ? (
            <DesktopHome ui={ui} />
          ) : tab === 10 ? (
            <NewTest key={JSON.stringify([root,ui.taskGoal])} initialGoal={ui.taskGoal}
              projectName={p?.project} projectRoot={root}
              localTools={localTools}
              measure={async(n,approved,projectRoot)=>{
                if(n.quick?.profile||n.kind==="verification")return professional(n,approved,projectRoot);
                const r=await call(approved?"quick_run":"quick_preview",{url:n.url,quick:n.quick,approved});
                if(!approved)return r;
                if(r.plan!==approved||!r.id||!r.sha)throw Error("Invalid measurement");
                const verdict=r.validity==="VALID"&&["PASS","FAIL"].includes(r.outcome)?r.outcome:"INCONCLUSIVE";
                return {digest:approved,version:"",proof:{state:verdict==="PASS"?"done":"review",verdict,
                  note:verdict,id:r.id,hash:r.sha,detail:JSON.stringify({metrics:r.observations.metrics,reasons:r.reasons})}};
              }}
              reviewProject={async (current,path,watch)=>{
                const selected=path||(current?root:await call("pick"));
                if(!selected) return;
                return readProject(selected,selected===root?p?.python_override||"":"",watch);
              }}
              teamTarget={ui.teams?()=>team("/ai-tests"):undefined} scope={"desktop:"+(root||"local")} port={req => call("ui_tour", req.action.startsWith("job_") ? {...req,project:root} : req)} intent={() => visit("ai")}
              navigate={page=>page==="regressions"&&ui.teams?team("/regressions"):visit(page==="projects"?"spaces":page==="reports"?"evidence":page)}
              suite={p?.suitePlan && p.suite?.id?{
                title:p.project+" · "+p.suite.id.slice(0,10),id:p.suite.id,
                detail:p.suitePlan.cases.map((c:any)=>[
                  c.tests?.join(", ") || c.test,
                  c.driver+" × "+p.suitePlan.repetitions,
                  c.timeout_seconds && c.timeout_seconds+" s / "+t("轮","round"),
                  c.resources?.join(", "),
                ].filter(Boolean).join(" · ")).join("\n"),
                run:async()=>{
                  const r=await call("suite",{root,key:p.suite.id});
                  if(r.plan!==p.suite.id || !r.report) throw Error("INCONCLUSIVE");
                  return {state:r.gate==="PASS"?"done":"review",business:r.gate==="PASS"||r.gate==="BLOCK"?r.gate:undefined,note:r.gate,id:r.path||r.report,hash:r.plan,detail:suiteDetails(r)};
                }
              }:undefined} />
          ) : tab === 14 ? (
            <ExtensionCenter />
          ) : tab === 13 ? (
            <AgentCenter key={root||"local"} project={root} open={()=>void ui.run("pick")} team={ui.teams?()=>team("/integrations"):undefined} port={req=>call("agent_link",{...req,root})}/>
          ) : tab === 6 ? (
            <AssetsPage ui={ui} />
          ) : tab === 7 ? (
            <DriversPage ui={ui} />
          ) : tab === 8 ? (
            <SettingsPage ui={ui} updates={updates} />
          ) : tab === 1 || (tab === 2 && !p) ? (
            <ProjectPage ui={ui} />
          ) : tab === 2 && p ? (
            <TaskPage ui={ui} />
          ) : tab === 3 ? (
            <IntegrationPage ui={ui} />
          ) : tab === 4 ? (
            <ReportPage key={ui.result?.report} ui={ui} />
          ) : (
            <HistoryPage ui={ui} />
          )}
          </ProjectSurface>
        </div>
      </Shell>
      </ProjectProvider>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
