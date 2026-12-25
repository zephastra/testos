"use client";
import { useEffect } from "react";
import { applyTheme, storedTheme } from "@testos/ui/theme";

export function ThemeController() {
  useEffect(() => {
    applyTheme(storedTheme());
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const systemChanged = () => {
      if (document.documentElement.dataset.themePreference === "system") applyTheme("system");
    };
    const storageChanged = (event: StorageEvent) => {
      if (event.key === "testos.theme" || event.key === null) applyTheme(storedTheme());
    };
    media.addEventListener("change", systemChanged);
    window.addEventListener("storage", storageChanged);
    return () => {
      media.removeEventListener("change", systemChanged);
      window.removeEventListener("storage", storageChanged);
    };
  }, []);
  return null;
}
