import { useState, useRef, useEffect } from "react";
import { Minus, Square, Copy, X } from "lucide-react";
import { translate as tr, useLocale } from "@testos/i18n";
import { invoke } from "./desktopRuntime";

type Frame = { maximized: boolean };
const command = (action: string): Promise<Frame> =>
  invoke("window_chrome", { action });
const native = !!(window as any).__TAURI_INTERNALS__;

export function WindowControls() {
  useLocale();
  const root = useRef<HTMLDivElement>(null);
  const [frame, update] = useState<Frame>();
  const [fault, warn] = useState(false);
  async function run(action: string) {
    try {
      const state = await command(action);
      if (!state || typeof state.maximized !== "boolean") return;
      update(state);
      warn(false);
    } catch {
      warn(true);
    }
  }
  useEffect(() => {
    if (!native) return;
    const theme = () =>
      command(
        document.documentElement.dataset.themePreference === "system"
          ? "follow"
          : document.documentElement.dataset.theme === "dark"
            ? "dark"
            : "light",
      ).catch(() => undefined);
    void theme();
    void run("state");
    let raf = 0;
    const resize = () => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => void run("state"));
    };
    window.addEventListener("testos-theme", theme);
    window.addEventListener("resize", resize);
    return () => {
      window.removeEventListener("testos-theme", theme);
      window.removeEventListener("resize", resize);
      cancelAnimationFrame(raf);
    };
  }, []);
  useEffect(() => {
    const bar = root.current?.parentElement;
    if (!bar) return;
    let start: { x: number; y: number } | null = null;
    const release = () => {
      start = null;
    };
    const move = (e: MouseEvent) => {
      if (!(e.buttons & 1)) return release();
      if (!start || Math.hypot(e.clientX - start.x, e.clientY - start.y) < 3)
        return;
      release();
      void run("drag");
    };
    const press = (e: MouseEvent) => {
      release();
      if (
        e.button !== 0 ||
        !(e.target instanceof Element) ||
        (e.target !== bar && !e.target.closest(".os-drag-region"))
      )
        return;
      e.preventDefault();
      if (e.detail === 2) void run("maximize");
      else start = { x: e.clientX, y: e.clientY };
    };
    bar.addEventListener("mousedown", press);
    window.addEventListener("mousemove", move);
    window.addEventListener("mouseup", release);
    window.addEventListener("blur", release);
    return () => {
      bar.removeEventListener("mousedown", press);
      window.removeEventListener("mousemove", move);
      window.removeEventListener("mouseup", release);
      window.removeEventListener("blur", release);
    };
  }, []);
  if (!native) return null;
  const full = frame?.maximized;
  const control = (name: string, action: string, Icon: typeof X) => (
    <button
      type="button"
      title={tr(name)}
      aria-label={tr(name)}
      data-action={action}
      onClick={() => void run(action)}
    >
      <Icon size={15} strokeWidth={1.7} />
    </button>
  );
  return (
    <div className="os-frame" ref={root}>
      <span className="os-drag-region" title={tr("拖动窗口，双击切换最大化")} />
      {fault && <span role="status">{tr("窗口操作失败")}</span>}
      {control("最小化", "minimize", Minus)}
      {control(full ? "还原窗口" : "最大化", "maximize", full ? Copy : Square)}
      {control("关闭窗口", "close", X)}
    </div>
  );
}
