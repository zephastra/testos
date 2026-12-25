"use client";
import { Monitor, Moon, Sun } from "lucide-react";
import { translate as tr, useLocale } from "@testos/i18n";
import { useTheme, type ThemePreference } from "@testos/ui/theme";

export function ThemeSwitch() {
  useLocale();
  const { preference, setTheme } = useTheme();
  const Icon = preference === "system" ? Monitor : preference === "dark" ? Moon : Sun;
  return <label className="os-theme" title={tr("主题")}>
    <Icon size={16}/>
    <select aria-label={tr("主题")} value={preference} onChange={event => setTheme(event.target.value as ThemePreference)}>
      <option value="system">{tr("跟随系统")}</option>
      <option value="light">{tr("浅色")}</option>
      <option value="dark">{tr("深色")}</option>
    </select>
  </label>;
}
