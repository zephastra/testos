"use client";
import {
  Activity,
  FileCheck2,
  FileText,
  Image,
  ArrowRight,
  type LucideIcon,
} from "lucide-react";
import { translate as tr, useLocale } from "@testos/i18n";

export function IntentComposer({
  goal,
  change,
  start,
  limit,
  hint,
}: {
  goal: string;
  change: (goal: string) => void;
  start: () => void;
  limit: number;
  hint: string;
}) {
  useLocale();
  return (
    <form
      className="os-intent-composer"
      onSubmit={(e) => {
        e.preventDefault();
        start();
      }}
    >
      <textarea
        aria-label={tr("测试目标")}
        value={goal}
        onChange={(e) => change(e.target.value)}
        placeholder={tr("例如：检查本次更新是否影响优惠券下单…")}
        maxLength={limit}
      />
      <div>
        <span>
          <FileCheck2 size={15} />
          {hint}
        </span>
        <button className="button button-primary">
          <ArrowRight size={16} />
          {tr("创建测试任务")}
        </button>
      </div>
    </form>
  );
}

export function AppTile({
  Icon,
  title,
  description,
}: {
  Icon: LucideIcon;
  title: string;
  description: string;
}) {
  return (
    <>
      <div className="os-app-icon">
        <Icon size={24} />
      </div>
      <div>
        <strong>{title}</strong>
        <p>{description}</p>
      </div>
    </>
  );
}

const tabs = [
  ["plan", "测试计划", FileText],
  ["evidence", "检查与证据", Image],
  ["report", "运行报告", Activity],
] as const;
export function EvidenceTabs({
  value,
  onChange,
  children,
}: {
  value: string;
  onChange: (id: string) => void;
  children: React.ReactNode;
}) {
  useLocale();
  return (
    <div className="ws-tabs" role="tablist" aria-label={tr("工作区内容")}>
      {tabs.map(([id, label, Icon]) => (
        <button
          type="button"
          role="tab"
          aria-selected={value === id}
          key={id}
          onClick={() => onChange(id)}
        >
          <Icon size={15} />
          {tr(label)}
        </button>
      ))}
      {children}
    </div>
  );
}
