export type Row = Record<string, any>;
export const invoke = (window as any).__TAURI__.core.invoke;
export const call = (op: string, args: Row = {}): Promise<any> =>
  invoke("desktop", { request: { ...args, op } });
export const primary = "button button-primary",
  secondary = "button button-secondary";
export function Raw({ data, title }: { data: any; title: string }) {
  return (
    <details>
      <summary>{title}</summary>
      <pre>{JSON.stringify(data, null, 2)}</pre>
    </details>
  );
}

export async function smoke(start: Row) {
  let ok = false;
  try {
    if (start.testPort)
      await invoke("workspace", {
        login: {
          api: "http://127.0.0.1:" + start.testPort + "/api",
          user: { access_token: "fixture-only", display_name: "Trial" },
        },
        server: "http://127.0.0.1:" + start.testPort,
        path: "/console",
      });
    for(const mode of ["light","dark","follow","system","integrate"]){
      const state=await invoke("window_chrome",{action:mode});
      if(typeof state.maximized!=="boolean" || (mode==="system"&&state.integrated) ||
        (mode==="integrate"&&!state.integrated))throw Error("Window frame mismatch");
    }
    const root = start.projects;
    const p = await call("inspect", { root });
    const result = await call("suite", { root, key: p.suite.id });
    const report = await call("report", { root, path: result.path });
    if (start.testPort) {
      await invoke("local_workspace", { disconnect: false });
      await invoke("workspace", {
        server: "http://127.0.0.1:" + start.testPort,
        path: "/console",
      });
      await invoke("local_workspace", { disconnect: true });
    }
    const probe = await call("static", { root: start.probe });
    const bad = await call("lab", { kind: "refund" });
    const good = await call("lab", { kind: "refund", control: true });
    ok =
      report.gate === "BLOCK" &&
      report.cases.length === 2 &&
      report.counts.BLOCK === 1 &&
      report.counts.PASS === 1 &&
      report.cases.some((c: Row) =>
        c.runs[0].observed?.edges?.some((e: string[]) =>
          e[1].startsWith("SQLite/"),
        ),
      ) &&
      report.cases.some((c: Row) =>
        c.runs.every((r: Row) => r.status === "PASS"),
      ) &&
      probe.gate === "PASS" &&
      bad.gate === "BLOCK" &&
      good.gate === "PASS";
  } finally {
    await invoke("finish_smoke", { ok });
  }
}
