"use client";
import { useRouter } from "next/navigation";
import { request } from "@/lib/api";
import { useData } from "@/lib/use-data";
import type { Run } from "@/lib/types";
import type { Asset } from "@testos/platform/workflow";
import { NewTest } from "@testos/features/new-test";
import { hasRole, useAuth } from "@/components/providers";
import { localPort } from "../regressions/ui-port";

export default function NewTestPage() {
  const { session } = useAuth();
  const router = useRouter();
  const allowed = hasRole(session?.roles ?? [], ["owner", "admin", "operator"]);
  const { data } = useData<
    {
      id: string;
      content: { title: string; scenario: Record<string, unknown> };
    }[]
  >(allowed ? "/regressions" : null, []);
  const scope = JSON.stringify([
    "workflow",
    session?.tenant_id,
    session?.principal_id,
  ]);
  const assets: Asset[] = data
    .filter((r) => r.content.scenario)
    .map((r) => ({
      id: r.id,
      name: r.content.title,
      kind:
        r.content.scenario.kind === "performance"
          ? "performance"
          : "regression",
      detail: JSON.stringify(r.content.scenario),
    }));
  return (
    <NewTest
      key={scope}
      scope={scope}
      teamTarget={()=>router.push("/ai-tests")}
      sessionActive={() => {
        const store =
          sessionStorage.getItem("testos.bound") === "1"
            ? sessionStorage
            : localStorage;
        const active = JSON.parse(store.getItem("testos.session") || "null");
        return (
          !!session &&
          active?.access_token === session.access_token &&
          active.tenant_id === session.tenant_id &&
          active.principal_id === session.principal_id
        );
      }}
      assets={assets}
      navigate={(page) =>
        router.push(
          page === "projects"
            ? "/workspaces"
            : page === "reports"
              ? "/runs"
              : "/" + page,
        )
      }
      replay={async (asset, build, commit, id, started) => {
        const path = "/regressions/" + encodeURIComponent(asset.id);
        const live = await request<{ content: { scenario: unknown } }>(
          path,
          session?.access_token,
        );
        if (JSON.stringify(live.content.scenario) !== asset.detail)
          throw Error("Plan changed");
        const { run } = await request<{ run: Run }>(
          path + "/execute",
          session?.access_token,
          {
            method: "POST",
            body: JSON.stringify({
              request_id: id,
              build_ref: build,
              commit_sha: commit,
              confirm_data_effects: true,
            }),
          },
        );
        started(run.id);
        for (let i = 0; i < 120; i++) {
          const result = await request<{
            report?: { run: Run };
            comparison?: { gate: string; comparable: boolean };
          }>(
            path + "/runs/" + encodeURIComponent(run.id) + "/result",
            session?.access_token,
          );
          const r = result.report?.run;
          if (
            r &&
            r.id === run.id &&
            ["COMPLETED", "CANCELLED", "ERROR"].includes(r.execution_status)
          ) {
            return {
              id: r.id,
              hash: r.config_hash,
              business:r.outcome==="FAIL"||r.release_decision==="BLOCK"||result.comparison?.gate==="BLOCK"?"BLOCK":r.outcome==="PASS"?"PASS":undefined,
              note: [
                r.execution_status,
                r.validity,
                r.outcome,
                r.release_decision,
                result.comparison?.gate ?? "INCONCLUSIVE",
              ].join(" · "),
              state:
                r.execution_status === "COMPLETED" &&
                r.validity === "VALID" &&
                r.outcome === "PASS" &&
                r.release_decision === "RELEASE" &&
                result.comparison?.comparable &&
                result.comparison.gate === "PASS"
                  ? "done"
                  : "review",
            };
          }
          await new Promise((resolve) => setTimeout(resolve, 3000));
        }
        return { id: run.id, state: "blocked", note: "Timeout · " + run.id };
      }}
      port={allowed ? localPort : undefined}
      paired
      intent={() => router.push("/ai-tests")}
    />
  );
}
