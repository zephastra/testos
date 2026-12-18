import { useState, useRef, useEffect } from "react";
import { Minus, Square, Copy, X, PanelTop } from "lucide-react";
import { translate as tr, useLocale } from "@testos/i18n";
import { invoke } from "./desktopRuntime";

type Frame = { integrated: boolean; maximized: boolean };
const command = (action: string): Promise<Frame> =>
  invoke("window_chrome", { action });
const pref = "testos.window.frame";

export function WindowControls() {
  useLocale();
  const root = useRef<HTMLDivElement>(null);
  const [frame, update] = useState<Frame>();
  const [fault, warn] = useState(false);
  async function run(action: string) {
    try {
      const state = await command(action);
      if (!state || typeof state.integrated !== "boolean") return;
      update(state);
      warn(false);
      if (action === "integrate" || action === "system") {
        try {
          localStorage.setItem(pref, state.integrated ? "integrate" : "system");
        } catch {
          /* session only */
        }
      }
    } catch {
      warn(true);
      try {
        update(await command("system"));
      } catch {
        /* keep existing controls */
      }
    }
  }
  useEffect(() => {
    if (!(window as any).__TAURI_INTERNALS__) return;
    const theme = () =>
      command(
        document.documentElement.dataset.themePreference === "system"
          ? "follow"
          : document.documentElement.dataset.theme === "dark"
            ? "dark"
            : "light",
      ).catch(() => undefined);
    let mode = "integrate";
    try {
      if (localStorage.getItem(pref) === "system") mode = "system";
    } catch {
      /* defaults */
    }
    void theme().then(() => run(mode));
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
    if (!bar || !frame?.integrated) return;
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
  }, [frame?.integrated]);
  if (!frame) return null;
  const full = frame.maximized;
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
    <div className="os-frame" data-integrated={frame.integrated} ref={root}>
      {frame.integrated && (
        <span
          className="os-drag-region"
          title={tr("拖动窗口，双击切换最大化")}
        />
      )}
      {fault && <span role="status">{tr("窗口操作失败")}</span>}
      {control(
        frame.integrated ? "使用系统标题栏" : "合并标题栏",
        frame.integrated ? "system" : "integrate",
        PanelTop,
      )}
      {frame.integrated && (
        <>
          {control("最小化", "minimize", Minus)}
          {control(
            full ? "还原窗口" : "最大化",
            "maximize",
            full ? Copy : Square,
          )}
          {control("关闭窗口", "close", X)}
        </>
      )}
    </div>
  );
}
