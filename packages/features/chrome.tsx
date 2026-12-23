"use client";
import { Command, Search } from "lucide-react";
import { translate as tr, useLocale } from "@testos/i18n";
import { ThemeSwitch } from "@testos/ui/theme-switch";
import { LanguageSwitch } from "@testos/ui/language-switch";

type Launcher = { open: () => void; disabled?: boolean };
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
