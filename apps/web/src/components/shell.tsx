"use client";
import { Shell as Workbench, Launcher } from "@testos/features/layout";
import { translate as tr, useLocale } from "@/lib/i18n";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { UserRound, LogOut } from "lucide-react";
import { useAuth, hasRole } from "./providers";
import { Modal } from "./ui";
import { osApps } from "@/lib/os-apps";
import { request } from "@/lib/api";
import { useData } from "@/lib/use-data";
import {localPort} from "@/app/regressions/ui-port";
import {ProjectProvider,ProjectSurface} from "@testos/features/project-space";
import type { AITask, Project, Workspace, Run } from "@/lib/types";
export function Shell({ children }: { children: React.ReactNode }) {
  useLocale();
  const { session, loading, signOut } = useAuth();
  const path = usePathname();
  const router = useRouter();
  const [launcher, setLauncher] = useState(false);
  const [search, setSearch] = useState("");
  const [user, setUser] = useState(false);
  const [error, setError] = useState("");

  const tasks = useData<AITask[]>(
    session && path !== "/" ? "/ai/tasks" : null,
    [],
  );
  const live=session&&path!=="/"&&path!=="/login";
  const history=useData<Run[]>(live&&["/console","/runs","/issues","/execution","/workspaces","/ai-tests"].includes(path)?"/runs":null,[],5000,true)
  const projects=useData<Project[]>(live?"/projects":null,[],undefined,true);
  const spaces=useData<Workspace[]>(live?"/workspaces":null,[]);
  useEffect(()=>{if(path==="/workspaces")projects.reload()},[path]);
  const apps = osApps.filter(
    (a) =>
      !("admin" in a) ||
      !a.admin ||
      hasRole(session?.roles ?? [], ["owner", "admin"]),
  );
  useEffect(() => {
    if (!loading && !session && path !== "/" && path !== "/login")
      router.replace("/login");
  }, [loading, session, path, router]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setLauncher((v) => !v);
      }
      if (e.key === "Escape") setUser(false);
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
  useEffect(() => {
    setUser(false);
    setLauncher(false);
  }, [path]);
  if (path === "/" || path === "/login") return <>{children}</>;
  if (loading || !session) return <p>{tr("正在验证登录状态…")}</p>;
  function intent() {
    sessionStorage.setItem(
      `testos.intent:${session!.tenant_id}:${session!.principal_id}`,
      JSON.stringify({ goal: search }),
    );
    setLauncher(false);
    router.push("/ai-tests");
  }
  return (
    <ProjectProvider key={JSON.stringify([session.tenant_id,session.principal_id])} port={{
      page:apps.find(a=>a.href===path)?.id||"",scope:JSON.stringify(["workflow",session.tenant_id,session.principal_id]),
      evidence:hasRole(session.roles,["owner","admin","operator"])?localPort:undefined,
      records:[
      ...history.data.map(r=>({source:"run" as const,id:r.id,name:r.scenario_id,time:r.started_at||"",end:r.finished_at||undefined,environment:r.environment,status:r.execution_status,result:r.outcome,validity:r.validity,decision:r.release_decision,open:()=>router.push("/runs/"+encodeURIComponent(r.id))})),
      ...tasks.data.map(t=>({source:"ai" as const,id:t.id,name:t.data.request.goal,time:t.created_at,status:t.status,related:t.data.runs.map(r=>r.id),open:()=>router.push("/workspace?task="+encodeURIComponent(t.id))}))],
      recordsError:history.error||tasks.error||"",
      refreshDirectory:()=>{spaces.reload();projects.reload()},
      teams:projects.data,workspaces:spaces.data,manage:hasRole(session.roles,["owner","admin"]),error:projects.error||"",
      create:async (name,workspace_id)=>{
        const result=await request<Project>("/projects",session.access_token,{method:"POST",body:JSON.stringify({id:crypto.randomUUID(),name,workspace_id})});
        projects.reload();return result;
      },
      edit:async p=>{await request("/projects/"+encodeURIComponent(p.id),session.access_token,{method:"PATCH",body:JSON.stringify({name:p.name,status:p.status})});projects.reload()},
      share:row=>request("/project-summaries",session.access_token,{method:"POST",body:JSON.stringify(row)}),
      pull:id=>request("/project-summaries?project_id="+encodeURIComponent(id),session.access_token),
      visit:page=>router.push(apps.find(a=>a.id===page)?.href||"/console")
    }}>
    <Workbench
      key={JSON.stringify([session.tenant_id,session.principal_id])}
      agent={{
        scope:JSON.stringify([session.tenant_id,session.principal_id]),page:path,
        newTest:()=>{if(path!=="/new-test") router.push("/new-test")},
        ask:(payload,digest)=>request("/ai/assistant",session.access_token,{method:"POST",body:JSON.stringify({payload,digest})}),
        settings:hasRole(session.roles,["owner","admin"])?()=>router.push("/ai-settings"):undefined,
      }}
      platform={{ kind: "web", Link }}
      apps={apps}
      active={(a) =>
        (a.href === "/console"
          ? path === "/console"
          : path.startsWith(a.href)) ||
        (a.id === "ai" && path === "/workspace")
      }
      wide={path === "/workspace"}
      open={() => {
        setSearch("");
        setLauncher(true);
      }}
      status={tr("已登录")}
      workspace={session.tenant_id}
      space={
        <span className="os-space">
          {session.tenant_id}
          <small>{tr("测试工作空间")}</small>
        </span>
      }
      account={
        <>
          <button
            onClick={() => setUser((v) => !v)}
            aria-label={tr("个人菜单")}
            aria-expanded={user}
          >
            <span>{session.display_name.slice(0, 1)}</span>
            <strong>{session.display_name}</strong>
          </button>
          {user ? (
            <div className="os-user-menu">
              <Link href="/account">
                <UserRound size={16} />
                {tr("个人中心")}
              </Link>
              <button
                onClick={() => void signOut().catch((e) => setError(String(e)))}
              >
                <LogOut size={16} />
                {tr("退出登录")}
              </button>
              {error ? <p role="alert">{error}</p> : null}
            </div>
          ) : null}
        </>
      }
      overlay={
        <Modal
          open={launcher}
          title={tr("命令与应用")}
          className="os-launcher"
          onClose={() => setLauncher(false)}
        >
          <Launcher
            query={search}
            search={setSearch}
            intent={intent}
            Link={Link}
            commands={apps.map((a) => ({
              ...a,
              activate: () => setLauncher(false),
            }))}
          >
            {search
              ? tasks.data
                  .filter((t) =>
                    (t.data.plan?.title ?? t.data.request.goal).includes(
                      search,
                    ),
                  )
                  .slice(0, 5)
                  .map((t) => (
                    <Link
                      className="os-search-task"
                      key={t.id}
                      href={`/workspace?task=${t.id}`}
                      onClick={() => setLauncher(false)}
                    >
                      {t.data.plan?.title ?? t.data.request.goal}
                    </Link>
                  ))
              : null}
          </Launcher>
        </Modal>
      }
    >
      <ProjectSurface>{children}</ProjectSurface>
    </Workbench>
    </ProjectProvider>
  );
}
