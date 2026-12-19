"use client";
import type { ReactNode as Node } from "react";
import { Modal } from "@testos/ui";
import { translate as tr, useLocale } from "@testos/i18n";
import { Layers, ShieldCheck, type LucideIcon } from "lucide-react";
export function DriverDialog({
  icon,
  name,
  state,
  description,
  summary,
  tabs,
  tab,
  onChange,
  onClose,
  children,
}: {
  icon?: Node;
  name: string;
  state: Node;
  description: Node;
  summary: [string, Node][];
  tabs: { id: string; label: string; Icon: LucideIcon }[];
  tab: string;
  onChange: (key: string) => void;
  onClose: () => void;
  children: Node;
}) {
  useLocale();
  return (
    <Modal
      open
      title={tr("驱动详情")}
      className="driver-detail-modal dc-drawer"
      onClose={onClose}
    >
      <div className="driver-detail-hero">
        {icon ?? (
          <div className="driver-detail-icon">
            <Layers size={26} />
          </div>
        )}
        <div className="driver-detail-heading">
          <div>
            <h2>{name}</h2>
            {state}
          </div>
          <p>{description}</p>
        </div>
      </div>
      {summary.length > 0 && (
        <div className="driver-detail-summary">
          {summary.map(([label, value]) => (
            <div key={label}>
              <span>{label}</span>
              <strong className="driver-detail-kind">{value}</strong>
            </div>
          ))}
        </div>
      )}
      <div
        className="driver-detail-tabs"
        role="tablist"
        aria-label={tr("驱动详情分类")}
      >
        {tabs.map(({ id, label, Icon }) => (
          <button
            key={id}
            id={`driver-tab-${id}`}
            role="tab"
            aria-selected={tab === id}
            aria-controls="driver-detail-panel"
            className={tab === id ? "active" : ""}
            onClick={() => onChange(id)}
          >
            <Icon size={16} />
            {label}
          </button>
        ))}
      </div>
      <div
        className="driver-detail-content"
        id="driver-detail-panel"
        role="tabpanel"
        aria-labelledby={`driver-tab-${tab}`}
      >
        {children}
      </div>
      <div className="driver-detail-footer">
        <span>
          <ShieldCheck size={14} />
          {tr("历史报告与证据始终保留")}
        </span>
        <button className="button button-secondary" onClick={onClose}>
          {tr("关闭")}
        </button>
      </div>
    </Modal>
  );
}
