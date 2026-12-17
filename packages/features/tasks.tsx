"use client";
import { type ReactNode as Node, type FormEventHandler } from "react";
import { ArrowRight, Server, Sparkles, type LucideIcon } from "lucide-react";
import { useLocale, translate as tr } from "@testos/i18n";
import { SectionHeader, TaskCard, TaskGoal } from "./panels";
import { Loading } from "@testos/ui";
export function HomeItem({
  Icon,
  title,
  description,
  badge,
  recent = false,
}: {
  Icon: LucideIcon;
  title: Node;
  description: Node;
  badge?: Node;
  recent?: boolean;
}) {
  const icon = <Icon size={recent ? 22 : 20} />;
  return (
    <>
      {recent ? <div className="os-app-icon">{icon}</div> : icon}
      <div>
        <strong>{title}</strong>
        <p>{description}</p>
      </div>
      {badge}
      {recent && <ArrowRight size={17} />}
    </>
  );
}
export function FirstTask({
  hint,
  children,
}: {
  hint: string;
  children: Node;
}) {
  useLocale();
  return (
    <div className="os-home-empty">
      <Sparkles size={25} />
      <h3>{tr("你的第一个测试任务，从这里开始")}</h3>
      <p>{hint}</p>
      {children}
    </div>
  );
}
export function Resources({ label, hint }: { label: Node; hint: Node }) {
  return (
    <div className="os-resource-summary">
      <Server size={17} />
      <span>{label}</span>
      <small>{hint}</small>
    </div>
  );
}
export function Tasks({
  description,
  actions,
  notice,
  goal,
  change,
  limit,
  required,
  label,
  source,
  submit,
  children,
  review,
  history,
  loading,
}: {
  description: string;
  actions?: Node;
  notice?: Node;
  goal: string;
  change: (s: string) => void;
  limit: number;
  required?: boolean;
  label?: string;
  source?: Node;
  submit?: FormEventHandler<HTMLFormElement>;
  children: Node;
  review?: Node;
  history: {
    id: string;
    title: string;
    detail: string;
    association?:Node;
    state: string;
    selected?: boolean;
    open: () => void;
  }[];
  loading?: boolean;
}) {
  useLocale();
  const contents = (
    <>
      <TaskGoal
        value={goal}
        change={change}
        label={label}
        limit={limit}
        required={required}
      >
        {source}
      </TaskGoal>
      {children}
    </>
  );
  return (
    <div data-page="tasks">
      <SectionHeader
        area="ai"
        title={tr("AI 测试")}
        description={description}
        actions={actions}
      />
      {notice}
      <div className="ai-workbench ai-guide">
        <TaskCard>
          {submit ? (
            <form className="card-body" onSubmit={submit}>
              {contents}
            </form>
          ) : (
            <div className="card-body">{contents}</div>
          )}
        </TaskCard>
        <section className="ai-task-area">
          {review}
          <section className="card" style={{ marginTop: 20 }}>
            <div className="card-header">
              <h2>{tr("任务记录")}</h2>
              <span>
                {history.length}
                {tr("个任务")}
              </span>
            </div>
            <div className="card-body">
              {loading ? (
                <Loading />
              ) : !history.length ? (
                <p className="cell-muted">{tr("尚未提交 AI 任务。")}</p>
              ) : (
                history.map((t) => (
                  <div key={t.id}><button
                    className={`ai-task-row ${t.selected ? "selected" : ""}`}
                    key={t.id}
                    onClick={t.open}
                  >
                    <div>
                      <strong>{t.title}</strong>
                      <p>{t.detail}</p>
                    </div>
                    <span>{t.state}</span>
                  </button>{t.association}</div>
                ))
              )}
            </div>
          </section>
        </section>
      </div>
    </div>
  );
}
