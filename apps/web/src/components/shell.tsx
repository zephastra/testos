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
import type { AITask } from "@/lib/types";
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
      {children}
    </Workbench>
  );
}
