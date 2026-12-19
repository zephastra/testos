"use client";
import { useSyncExternalStore } from "react";

export type ThemePreference = "system" | "light" | "dark";
const eventName = "testos-theme";
export function storedTheme(): ThemePreference {
  try {
    const value = localStorage.getItem("testos.theme");
    return value === "light" || value === "dark" ? value : "system";
  } catch { return "system"; }
}
export function applyTheme(preference: ThemePreference) {
  const resolved = preference === "system"
    ? (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light")
    : preference;
  const root = document.documentElement;
  root.dataset.themePreference = preference;
  root.dataset.theme = resolved;
  root.style.colorScheme = resolved;
  window.dispatchEvent(new Event(eventName));
}
export function setTheme(preference: ThemePreference) {
  try { localStorage.setItem("testos.theme", preference); } catch { /* Keep the choice for this page. */ }
  applyTheme(preference);
}
function subscribe(listener: () => void) {
  window.addEventListener(eventName, listener);
  return () => window.removeEventListener(eventName, listener);
}
function snapshot(): ThemePreference {
  const value = document.documentElement.dataset.themePreference;
  return value === "light" || value === "dark" ? value : "system";
}
export function useTheme() {
  const preference = useSyncExternalStore(subscribe, snapshot, () => "system" as ThemePreference);
  return { preference, setTheme };
}
