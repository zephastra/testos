import { Diagnosis } from "@testos/features/workbench";
import { useEffect, useState } from "react";
type Row = Record<string, any>;
type Lang = (zh: string, en: string) => string;
const call = (op: string, data: Row = {}) =>
  (window as any).__TAURI__.core.invoke("desktop", {
    request: { op, ...data },
  });
const primary = "button button-primary",
  secondary = "button button-secondary";
export function Advice({
  models,
  t,
  task,
  data,
  onFinding,
  open,
}: {
  models: Row;
  t: Lang;
  task: string;
  data: Row;
  onFinding?: (lines:string[])=>void;
  open: () => void;
}) {
  const [draft, set] = useState<Row>({}),
    [err, fail] = useState(""),
    [busy, wait] = useState(false);
  const model = models.items.find((m: Row) => m.id === models.active);
  const title =
    task === "plan"
      ? t("AI 规划", "AI planning")
      : t("AI 诊断", "AI diagnosis");
  async function send() {
    wait(true);
    fail("");
    try {
      const reply=await call("assistant", {
        id:model.id,task,payload:data,digest:draft.digest,
      });
      set(reply);
      if(reply.evidence)onFinding?.([reply.observation,reply.evidence,reply.next].filter(v=>typeof v==="string"));
    } catch (e) {
      fail(String(e));
      set({});
    } finally {
      wait(false);
    }
  }
  return (
    <div className={draft.evidence ? "advice-result" : "advice"}>
      {!draft.evidence && (
        <strong>
          {title} · {model?.model || t("可选", "Optional")}
        </strong>
      )}
      {!model ? (
        <button className={secondary} onClick={open}>
          {t("配置个人模型", "Configure model")}
        </button>
      ) : (
        <>
          {draft.digest && (
            <>
              <p>
                {draft.endpoint} ·{" "}
                {t(
                  "确认后只发送以下内容，请检查敏感信息。",
                  "Review the data below before sending.",
                )}
              </p>
              <pre>{JSON.stringify(draft.payload, null, 2)}</pre>
            </>
          )}
          {draft.steps && (
            <>
              <p>
                {t(
                  "待人工核对，以下建议不会自动执行",
                  "Proposed steps only. Review before use.",
                )}
              </p>
              <blockquote>{draft.basis}</blockquote>
              <ol>
                {draft.steps.map((x: string, i: number) => (
                  <li key={i}>{x}</li>
                ))}
              </ol>
              {draft.gaps.map((x: string, i: number) => (
                <p key={i}>
                  {t("缺口", "Gap")} · {x}
                </p>
              ))}
            </>
          )}
          {draft.evidence && (
            <Diagnosis
              model={model.model}
              findings={[
                {
                  observation: draft.observation,
                  evidence: (
                    <small>
                      {t(
                        "模型推断，请核对证据",
                        "Hypothesis · verify against evidence",
                      )}{" "}
                      {draft.evidence}
                    </small>
                  ),
                },
              ]}
              next={[draft.next]}
            />
          )}
          <button
            className={draft.digest ? primary : secondary}
            disabled={busy || (task === "plan" && !data.goal.trim())}
            onClick={send}
          >
            {busy
              ? t("处理中…", "Working…")
              : draft.digest
                ? t("确认发送", "Confirm & send")
                : t("预览发送内容", "Preview request")}
          </button>
          {draft.digest && (
            <button
              className={secondary}
              disabled={busy}
              onClick={() => set({})}
            >
              {t("取消", "Cancel")}
            </button>
          )}
          {err && <p role="alert">{err}</p>}
        </>
      )}
    </div>
  );
}

export function Live({ ticket, t }: { ticket: string; t: Lang }) {
  const [event, set] = useState<Row>({}),
    [elapsed, tick] = useState(0);
  useEffect(() => {
    let active = true;
    const start = Date.now();
    async function poll() {
      if (!active) return;
      try {
        const e = await call("progress", { ticket });
        if (active && e.total) set(e);
      } catch {
      } finally {
        if (active) {
          tick(Math.floor((Date.now() - start) / 1000));
          setTimeout(poll, 700);
        }
      }
    }
    void poll();
    return () => {
      active = false;
    };
  }, [ticket]);
  return (
    <section aria-live="polite">
      <span className="os-eyebrow">LIVE · {elapsed}s</span>
      <h2>{t("正在执行回归", "Running regression")}</h2>
      <progress
        style={{ width: "100%" }}
        max={event.total || 1}
        value={event.total ? event.done : undefined}
      />
      <p>
        {event.total
          ? event.done +
            " / " +
            event.total +
            " · " +
            event.driver +
            " · " +
            event.test +
            " · " +
            t("第", "Round ") +
            event.round +
            t(" 轮", "")
          : t("核对计划、环境和文件…", "Verifying scope and environment…")}
      </p>
      {event.results?.map((r: Row) => (
        <p key={r.test}>
          {r.status} · {r.test}
        </p>
      ))}
    </section>
  );
}
