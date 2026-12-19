"use client";
import { translate as tr, useLocale } from "@testos/i18n";
import { AlertCircle, Inbox, LoaderCircle, X } from "lucide-react";
import { useEffect } from "react";
export function Badge({ children, tone = "neutral", }: {
    children: React.ReactNode;
    tone?: "neutral" | "success" | "danger" | "warning" | "info" | "purple";
}) {
    useLocale();
    return <span className={`badge badge-${tone}`}>{children}</span>;
}
export function StatusBadge({ status }: {
    status: string;
}) {
    useLocale();
    const tone = status === "PASS" || status === "RELEASE" || status === "COMPLETED" || status === "ACTIVE"
        ? "success"
        : status === "FAIL" || status === "BLOCK" || status === "ERROR" || status === "DENY"
            ? "danger"
            : status === "RUNNING" || status === "PENDING"
                ? "info"
                : status === "UNKNOWN" || status === "INVALID"
                    ? "warning"
                    : "neutral";
    return <Badge tone={tone}>{status}</Badge>;
}
export function PageHeader({ eyebrow, title, description, actions, }: {
    eyebrow?: string;
    title: string;
    description: string;
    actions?: React.ReactNode;
}) {
    useLocale();
    return (<header className="page-header">
      <div>
        {eyebrow ? <p className="eyebrow">{eyebrow}</p> : null}
        <h1>{title}</h1>
        <p className="page-description">{description}</p>
      </div>
      {actions ? <div className="page-actions">{actions}</div> : null}
    </header>);
}
export function EmptyState({ title, description, action, }: {
    title: string;
    description: string;
    action?: React.ReactNode;
}) {
    useLocale();
    return (<div className="empty-state">
      <span className="empty-icon"><Inbox size={24}/></span>
      <h3>{title}</h3>
      <p>{description}</p>
      {action}
    </div>);
}
export function ErrorState({ message, retry }: {
    message: string;
    retry?: () => void;
}) {
    useLocale();
    return (<div className="error-state" role="alert">
      <AlertCircle size={20}/>
      <div><strong>{tr("无法加载数据")}</strong><p>{message}</p></div>
      {retry ? <button className="button button-secondary" onClick={retry}>{tr("重试")}</button> : null}
    </div>);
}
export function Loading({ label = tr("正在加载") }: {
    label?: string;
}) {
    useLocale();
    return <div className="loading"><LoaderCircle className="spin" size={20}/>{label}</div>;
}
export function Modal({ open, title, className = "", onClose, children, }: {
    open: boolean;
    title: string;
    className?: string;
    onClose: () => void;
    children: React.ReactNode;
}) {
    useLocale();
    useEffect(() => {
        if (!open)
            return;
        const handler = (event: KeyboardEvent) => {
            if (event.key === "Escape")
                onClose();
        };
        window.addEventListener("keydown", handler);
        return () => window.removeEventListener("keydown", handler);
    }, [open, onClose]);
    if (!open)
        return null;
    return (<div className="modal-backdrop" role="presentation" onMouseDown={onClose}>
      <section className={`modal ${className}`} role="dialog" aria-modal="true" aria-label={title} onMouseDown={(event) => event.stopPropagation()}>
        <div className="modal-header"><h2>{title}</h2><button className="icon-button" onClick={onClose} aria-label={tr("关闭")}><X size={18}/></button></div>
        {children}
      </section>
    </div>);
}
export function formatTime(value: string | null): string {
    if (!value)
        return "—";
    return new Intl.DateTimeFormat("zh-CN", {
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hour12: false,
    }).format(new Date(value));
}
