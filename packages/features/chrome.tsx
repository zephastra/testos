"use client";
import { Command, Search } from "lucide-react";
import { translate as tr, useLocale } from "@testos/i18n";
import { ThemeSwitch } from "@testos/ui/theme-switch";
import { LanguageSwitch } from "@testos/ui/language-switch";

type Launcher = { open: () => void; disabled?: boolean };
export function Brand() {
  return (
    <>
      <svg aria-hidden="true" width="28" height="28" viewBox="0 0 32 32" fill="none">
        <path d="M3 9 16 2l13 7-13 7z" fill="currentColor" />
        <path d="m3 15 13 7 13-7M3 22l13 7 13-7" stroke="var(--signal)" strokeWidth="2.7" strokeLinejoin="round" />
      </svg>
      <strong>TestOS</strong>
    </>
  );
}
export function CommandBar({
  open,
  disabled,
  children,
}: Launcher & { children?: React.ReactNode }) {
  useLocale();
  return (
    <>
      <button
        type="button"
        className="os-command"
        onClick={open}
        disabled={disabled}
      >
        <Search size={16} />
        <span>{tr("搜索任务、应用，或描述测试目标…")}</span>
        <kbd>Ctrl K</kbd>
      </button>
      {children}
      <div className="os-preferences">
        <ThemeSwitch />
        <LanguageSwitch />
      </div>
    </>
  );
}
export function StatusBar({
  status,
  workspace,
  open,
  disabled,
}: Launcher & { status: string; workspace: string }) {
  useLocale();
  return (
    <footer className="os-statusbar">
      <span>
        <span className="os-dot" />
        {status}
      </span>
      <span>{workspace}</span>
      <span>{tr("证据优先 · 人类裁决")}</span>
      <button type="button" disabled={disabled} onClick={open}>
        <Command size={13} />
        {tr("命令与应用")}
      </button>
    </footer>
  );
}
