import { translate as tr } from "@testos/i18n";
import type {
  ProjectRead,
  ScanWatch,
  ProjectChecks,
  LocalCheck,
  Proof,
} from "@testos/platform/workflow";
import { call } from "./desktopRuntime";

import { sampleKey } from "@testos/platform/sample-data";
function scope(check: LocalCheck) {
  if (check.method === "logic")
    return [tr("函数逻辑检查")+" · "+check.target.source+" · "+check.target.function+
      "("+check.target.params.join(", ")+")",check.requirement,check.raw,
      tr("range 可选，按参数下标、起点、终点展开，同一预期，最多 32 组。"),
      tr("仅解释受支持的表达式，不运行项目。请按独立需求填写预期。")].join("\n");
  if (check.method === "analysis")
    return tr("语法、Python 静态提示与路由声明。不会运行源码或调用接口。");
  if (check.method === "syntax")
    return tr("仅检查 Python 与 JSON 语法，不验证业务行为。");
  if (check.method === "saved") {
    const { source, rule, probes } = check.saved;
    return [
      tr("本地独立规则") + " · " + source + " · " + rule.function,
      rule.criterion,
      "x " +
        rule.comparison +
        " " +
        rule.threshold +
        " · " +
        tr("输入") +
        " " +
        probes.join(", "),
    ].join("\n");
  }
  return [
    tr("补充样本") +
      " · " +
      check.target.source +
      " · " +
      check.target.function,
    check.requirement,
    ...check.cases.map(
      (c) => c.input + " → " + String(c.expected) + " · " + c.basis,
    ),
  ].join("\n");
}
// Use the runner's fixed diagnostic categories. Keep paths, stdout and command lines
// out of workflow summaries, including summaries the assistant may be asked to explain.
export function suiteDetails(report: {
  counts: Record<string, number>;
  cases?: Array<{ status: string; runs?: Array<{ reason?: string }> }>;
}): string {
  const reasons = new Map<string, number>();
  for (const item of report.cases || []) {
    if (item.status !== "INCONCLUSIVE") continue;
    const hints = new Set<string>();
    for (const run of item.runs || []) {
      if (!run.reason) continue;
      const hint = run.reason;
      if (hint.startsWith("PackageNotFoundError ·"))
        hints.add(tr("缺少包的安装信息，请核对项目解释器和安装方式"));
      else if (hint.startsWith("ModuleNotFoundError ·"))
        hints.add(tr("缺少 Python 模块，请核对项目解释器和依赖"));
      else if (hint.startsWith("缺少辅助脚本"))
        hints.add(tr("缺少辅助脚本，请核对测试计划中的脚本路径和资源清单"));
      else if (hint.startsWith("CalledProcessError ·"))
        hints.add(tr("子进程运行失败，请核对命令依赖和执行环境"));
      else if (hint.startsWith("FileNotFoundError ·"))
        hints.add(tr("缺少文件，请检查测试数据及隔离目录中的项目资源"));
      else if (hint.startsWith("有测试被跳过"))
        hints.add(tr("有测试被跳过，请核对运行条件"));
    }
    for (const hint of hints) reasons.set(hint, (reasons.get(hint) || 0) + 1);
  }
  if (!reasons.size) return JSON.stringify(report.counts);
  return [
    Object.entries(report.counts).map(([key, n]) => key + " × " + n).join("  ·  "),
    ...Array.from(reasons, ([hint, n]) => hint + " × " + n),
  ].join("\n");
}

export async function readProject(
  root: string,
  python: string,
  watch?: ScanWatch,
): Promise<ProjectRead> {
  const token = crypto.randomUUID().replaceAll("-", "");
  watch?.signal.throwIfAborted();
  watch?.progress("files", 0, 0);
  let ended = false;
  let timer: number | undefined;
  const poll = async () => {
    if (ended) return;
    try {
      const r = await call("scan_status", {
        token,
        stop: watch?.signal.aborted,
      });
      if (!ended && r.stage) watch?.progress(r.stage, r.count, r.skipped);
    } catch {
      /* Elapsed time stays visible on older hosts. */
    }
    if (!ended) timer = window.setTimeout(poll, 850);
  };
  if (watch) timer = window.setTimeout(poll, 650);
  const data = await call("inspect", {
    root,
    review: true,
    python,
    scanId: token,
  }).finally(() => {
    ended = true;
    window.clearTimeout(timer);
  });
  watch?.signal.throwIfAborted();
  if (!data.review) throw Error(tr("请使用源码项目，演示目录请从项目页打开。"));
  const fixed = data.suite.id;
  const checks: ProjectChecks = data.workflowChecks;
  return {
    name: data.project,
    root,
    summary: data.review,
    files: data.files,
    checks,
    incomplete: data.incomplete,
    limits: data.limits,
    gaps: data.suite.gaps,
    rescan: (next) => readProject(root, python, next),
    suggest: (target, requirement, digest) =>
      call("workflow_check", {
        root,
        action: "draft",
        method: "examples",
        snapshot: checks.snapshot,
        target,
        requirement,
        digest,
      }),
    prepare: async (check) => {
      const args = { root, snapshot: checks.snapshot, ...check };
      const { key } = await call("workflow_check", {
        ...args,
        action: "preview",
      });
      const label = tr(
        check.method === "logic" ? "函数逻辑检查" :
        check.method === "analysis"
          ? "源码分析"
          : check.method === "syntax"
            ? "仅检查语法"
            : check.method === "saved"
              ? "本地独立规则"
              : "补充样本",
      );
      return {
        id: key,
        ...(check.method==="logic"?{examples:{samples:"",requirement:check.requirement}}:{}),
        ...(check.method === "examples"
          ? {
              examples: {
                samples: sampleKey(check.cases),
                requirement: check.requirement,
              },
            }
          : {}),
        title: data.project + " · " + label,
        method: check.method,
        detail: scope(check),
        run: async (): Promise<Proof> => {
          const r = await call("workflow_check", {
            ...args,
            action: "run",
            approved: key,
          });
          if (r.plan !== key || !r.path || !r.syntax || !Array.isArray(r.rows))
            throw Error("INCONCLUSIVE");
          const failures = r.rows.filter(
            (row: any) => row.expected !== row.actual,
          );
          if (check.method === "analysis" && !r.analysis)
            throw Error("INCONCLUSIVE");
          const hasRows =
            check.method === "analysis" ||
            check.method === "syntax" ||
            r.rows.length > 0;
          const blocked = r.gate === "BLOCK";
          const state = blocked
            ? "blocked"
            : hasRows && ["PASS", "CHECKED"].includes(r.gate)
              ? "done"
              : "review";
          const lines = [
            tr("语法检查") +
              " " +
              r.syntax.checked +
              " · " +
              tr("发现问题") +
              " " +
              r.syntax.total,
            ...r.syntax.issues.map(
              (i: any) => i.file + ":" + (i.line ?? "—") + " " + i.kind,
            ),
          ];
          if (check.method === "analysis") {
            lines.push(
              scope(check),
              tr("API 路由声明") + " · " + r.analysis.total,
              tr("Python 静态提示") + " · " + r.analysis.count,
              ...r.analysis.hints.map(
                (v: any) => v.file + ":" + v.line + " · " + v.kind,
              ),
              ...r.analysis.routes.map(
                (v: any) =>
                  v.method +
                  " " +
                  (v.path || "…") +
                  " · " +
                  v.file +
                  ":" +
                  v.line,
              ),
            );
          } else if (check.method === "logic") {
            if (!r.logic || !r.rows.length) throw Error("INCONCLUSIVE");
            const stats=r.logic;
            const misses=r.rows.filter((row:any)=>row.result==="MISMATCH");
            const unknown=r.rows.filter((row:any)=>row.result==="UNVERIFIED");
            lines.push(check.target.function+" · "+tr("公开样本")+" "+r.rows.length+
              " · "+tr("反例")+" "+misses.length+" · "+tr("未验证")+" "+unknown.length,
              tr("已观察分支")+" "+stats.observed+"/"+stats.branches,
              tr("检出的变异")+" "+(stats.killed??0)+"/"+stats.mutations+
              " · "+tr("未检出的变异")+" "+(stats.survived??0)+
              " · "+tr("未验证")+" "+(stats.mutations-(stats.killed??0)-(stats.survived??0)),
              ...[...misses,...unknown].slice(0,5).map((c:any)=>tr("输入")+" "+JSON.stringify(c.input)+
                " · "+tr("预期")+" "+JSON.stringify(c.expected)+" · "+tr("实际")+" "+
                (c.result==="UNVERIFIED"?tr("未验证"):JSON.stringify(c.actual))));
            if(!blocked)lines.push(tr("样本未发现反例，不能据此判定业务通过。"));
          } else if (check.method !== "syntax")
            lines.push(
              tr("边界样本") +
                " " +
                r.rows.length +
                " · " +
                tr("反例") +
                " " +
                failures.length,
              ...failures
                .slice(0, 5)
                .map(
                  (c: any) =>
                    tr("输入") +
                    " " +
                    c.input +
                    " · " +
                    tr("预期") +
                    " " +
                    c.expected +
                    " · " +
                    tr("实际") +
                    " " +
                    c.actual,
                ),
            );
          if (r.incomplete) lines.push(tr("扫描不完整"));
          if (check.method === "examples" && !blocked)
            lines.push(tr("样本未发现反例，不能据此判定业务通过。"));
          if (check.method === "syntax") lines.push(scope(check));
          return {
            id: r.path,
            hash: key,
            state,
            business:
              r.gate === "PASS" || r.gate === "BLOCK" ? r.gate : undefined,
            note: label + " · " + r.gate,
            detail: lines.join("\n"),
          };
        },
      };
    },
    document: data.examplePlan?.cases?.length
      ? {
          id: data.exampleKey,
          title: data.project + " · " + tr("回放文档示例"),
          method: "document",
          detail: data.examplePlan.cases
            .map((c: any) =>
              [
                c.source,
                c.function,
                c.basis,
                JSON.stringify(c.args),
                "→",
                c.expected,
              ].join(" "),
            )
            .join("\n"),
          run: async () => {
            const r = await call("examples", {
              root,
              key: data.exampleKey,
              snapshot: data.snapshot,
            });
            if (r.verification?.plan?.plan_ref !== data.exampleKey || !r.path)
              throw Error("INCONCLUSIVE");
            return {
              state: r.gate === "BLOCK" ? "blocked" : "review",
              note: tr("回放文档示例") + " · " + r.gate,
              id: r.path,
              hash: data.exampleKey,
              detail: JSON.stringify(r.counts),
            };
          },
        }
      : undefined,
    suite: data.suitePlan?.cases.length
      ? {
          title: data.project + " · " + fixed.slice(0, 10),
          id: fixed,
          detail: data.suitePlan.cases
            .map((c: any) =>
              [
                c.tests?.join(", ") || c.test,
                c.driver + " × " + data.suitePlan.repetitions,
                c.timeout_seconds + " s",
                c.resources?.join(", "),
              ]
                .filter(Boolean)
                .join(" · "),
            )
            .join("\n"),
          run: async () => {
            const r = await call("suite", { root, key: fixed });
            if (r.plan !== fixed || !r.report) throw Error("INCONCLUSIVE");
            return {
              state: r.gate === "PASS" ? "done" : "review",
              business:
                r.gate === "PASS" || r.gate === "BLOCK" ? r.gate : undefined,
              note: r.gate,
              id: r.path || r.report,
              hash: r.plan,
              detail: suiteDetails(r),
            };
          },
        }
      : undefined,
  };
}
