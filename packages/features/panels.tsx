"use client";
import type { ReactNode, ComponentProps } from "react";
import { PageHeader } from "@testos/ui";
import { translate as tr, useLocale } from "@testos/i18n";
import { Sparkles } from "lucide-react";
const sections = {
  assets: "TEST DESIGN",
  drivers: "DRIVERS",
  projects: "PROJECTS",
  history: "EXECUTION HISTORY",
  settings: "AI SETTINGS",
  ai: "AI TASKS",
  regression: "REGRESSION",
};
export function SectionHeader({
  area,
  ...props
}: ComponentProps<typeof PageHeader> & { area: keyof typeof sections }) {
  return <PageHeader {...props} eyebrow={sections[area]} />;
}
export function Records({
  columns,
  children,
}: {
  columns: string[];
  children: ReactNode;
}) {
  return (
    <div className="table-wrap shared-records">
      <table>
        <thead>
          <tr>
            {columns.map((label, i) => (
              <th key={i} scope="col">
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}
export function TaskCard({
  children,
  action,
}: {
  children: ReactNode;
  action?: ReactNode;
}) {
  useLocale();
  return (
    <section className="card ai-intent">
      <div className="card-header">
        <h2>
          <Sparkles size={18} />
          {tr("创建测试任务")}
        </h2>
        {action}
      </div>
      {children}
    </section>
  );
}
export function TaskGoal({
  value,
  change,
  limit,
  required = false,
  label,
  children,
}: {
  value: string;
  change: (s: string) => void;
  limit: number;
  required?: boolean;
  label?: string;
  children?: ReactNode;
}) {
  useLocale();
  return (
    <div className="form-field">
      <label htmlFor="ai-goal">{label || tr("你想验证什么？")}</label>
      {children}
      <textarea
        id="ai-goal"
        value={value}
        onChange={(e) => change(e.target.value)}
        maxLength={limit}
        minLength={required ? 3 : undefined}
        rows={3}
        placeholder={tr("描述需要验证的业务流程和主要风险")}
        required={required}
      />
    </div>
  );
}
export function RunHeader({
  title,
  task,
  meta,
  actions,
}: {
  title: ReactNode;
  task?: boolean;
  meta: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="ws-toolbar">
      <div>
        <span className="os-eyebrow">
          {task ? "AI TEST WORKSPACE" : "RUN WORKSPACE"}
        </span>
        <h1>{title}</h1>
        <p>{meta}</p>
      </div>
      {actions}
    </div>
  );
}
export function ReportSummary({
  action,
  states,
  children,
}: {
  action?: ReactNode;
  states: string[];
  children: ReactNode;
}) {
  useLocale();
  return (
    <>
      <div className="ws-section-head">
        <h2>{tr("运行报告")}</h2>
        {action}
      </div>
      <div className="ws-verdict">
        {states.map((s, i) => (
          <span
            className={
              "os-pill " +
              (["FAIL", "ERROR", "INVALID", "BLOCK"].includes(s)
                ? "danger"
                : ["PASS", "VALID", "RELEASE", "COMPLETED"].includes(s)
                  ? "success"
                  : "")
            }
            key={i}
          >
            {s}
          </span>
        ))}
      </div>
      <dl className="ws-report-fields">{children}</dl>
    </>
  );
}
