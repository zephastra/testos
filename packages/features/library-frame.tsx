"use client";
import {
  createContext,
  useContext,
  useState,
  useRef,
  useEffect,
  type ReactNode,
  type CSSProperties,
} from "react";
import { createPortal } from "react-dom";
import {
  ChevronsDownUp,
  ChevronsUpDown,
  ChevronDown,
  ChevronRight,
  Box,
  Database,
  Globe,
  NotebookPen,
  FileText,
  Workflow,
  ListChecks,
  FolderCode,
  Layers,
  X,
  PanelLeft,
  Search,
} from "lucide-react";
import { translate as tr } from "@testos/i18n";
import type { Profile } from "@testos/platform/projects";

function usePreference<T>(key: string, initial: T) {
  const [value, set] = useState<T>(() => {
    try {
      const result = JSON.parse(localStorage.getItem(key) ?? "null");
      if (Array.isArray(initial))
        return Array.isArray(result) &&
          result.every((v) => typeof v === "string")
          ? result
          : initial;
      return typeof result === typeof initial ? result : initial;
    } catch {
      return initial;
    }
  });
  return [
    value,
    (next: T) => {
      set(next);
      try {
        localStorage.setItem(key, JSON.stringify(next));
      } catch {
        /* Keep session state. */
      }
    },
  ] as const;
}

export function ResizeHandle({
  value,
  change,
  min,
  max,
  label,
  reverse = false,
  reset,
}: {
  value: number;
  change: (w: number) => void;
  min: number;
  max: number;
  label: string;
  reverse?: boolean;
  reset: number;
}) {
  const origin = useRef<{ x: number; width: number; id: number } | undefined>(
    undefined,
  );
  const direction = reverse ? -1 : 1;
  const clamp = (x: number) => Math.max(min, Math.min(max, Math.round(x)));
  return (
    <div
      className="os-split-handle"
      role="separator"
      tabIndex={0}
      aria-orientation="vertical"
      aria-label={tr(label)}
      aria-valuenow={clamp(value)}
      aria-valuemin={min}
      aria-valuemax={max}
      onPointerDown={(e) => {
        if (e.button !== 0) return;
        e.preventDefault();
        e.currentTarget.setPointerCapture(e.pointerId);
        origin.current = { x: e.clientX, width: clamp(value), id: e.pointerId };
      }}
      onPointerMove={(e) => {
        const start = origin.current;
        if (start?.id === e.pointerId)
          change(clamp(start.width + direction * (e.clientX - start.x)));
      }}
      onLostPointerCapture={() => (origin.current = undefined)}
      onDoubleClick={() => change(clamp(reset))}
      onKeyDown={(e) => {
        const dest = (
          {
            ArrowLeft: value - 16 * direction,
            ArrowRight: value + 16 * direction,
            Home: min,
            End: max,
            Enter: reset,
          } as Record<string, number>
        )[e.key];
        if (typeof dest === "number") {
          e.preventDefault();
          change(clamp(dest));
        }
      }}
    />
  );
}
type Selection = {
  pick: (id: string) => void;
  id: string;
  host: HTMLDivElement | null;
  counts: (counts: Record<string, number>) => void;
};
const Details = createContext<Selection | null>(null);
export const useAssetSelection = () => useContext(Details);
export function AssetDetail({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  const ctx = useAssetSelection();
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (ctx?.id && ctx.host) button.current?.focus({ preventScroll: true });
  }, [ctx?.id, ctx?.host]);
  if (!ctx?.host || !ctx.id) return null;
  return createPortal(
    <aside
      className="lib-detail"
      aria-label={tr("资产详情")}
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          e.stopPropagation();
          ctx.pick("");
        }
      }}
    >
      <header>
        <Layers />
        <strong>{tr("资产详情")}</strong>
        <button
          ref={button}
          className="pc-icon"
          aria-label={tr("关闭详情")}
          onClick={() => ctx.pick("")}
        >
          <X />
        </button>
      </header>
      <h3>{title}</h3>
      {children}
    </aside>,
    ctx.host,
  );
}
const icons: Record<string, typeof FileText> = {
  targets: Globe,
  rules: FileText,
  tests: FolderCode,
  templates: Workflow,
  inputs: Database,
  goals: ListChecks,
  notes: NotebookPen,
  datasets: Database,
  requirements: FileText,
  "test-cases": ListChecks,
};
export function LibraryFrame({
  storage,
  projects,
  project,
  options,
  type,
  choose,
  open,
  children,
  counts,
  extra,
  query,
}: {
  storage: string;
  projects: Profile[];
  project: Profile;
  options: Record<string, string>;
  type: string;
  choose: (type: string) => void;
  open: (project: string) => void;
  children: ReactNode;
  counts: (p: Profile) => Record<string, number>;
  extra: ReactNode;
  query: string;
}) {
  const [expanded, expand] = usePreference<string[]>(storage + ".expanded", [
    project.id,
  ]);
  const [treeWidth, setTree] = usePreference(storage + ".width", 260);
  const [detailWidth, setDetail] = usePreference(storage + ".details", 320);
  const [hidden, toggle] = usePreference(storage + ".hidden", false);
  const [search, find] = useState("");
  const [host, mount] = useState<HTMLDivElement | null>(null);
  const [selection, setSelection] = useState({ scope: "", id: "" });
  const [sizes, measure] = useState<Record<string, number>>({});
  const scope = JSON.stringify([project.id, type, query]);
  const id = selection.scope === scope ? selection.id : "";
  const pick = (id: string) => setSelection({ scope, id });
  const tree = Math.max(190, Math.min(390, treeWidth)),
    detail = Math.max(248, Math.min(480, detailWidth));
  const flip = (pid: string) =>
    expand(
      expanded.includes(pid)
        ? expanded.filter((a) => a !== pid)
        : [...expanded, pid],
    );
  const selected = (pid: string, category?: string) => {
    if (pid !== project.id) open(pid);
    if (category) choose(category);
    if (!expanded.includes(pid)) expand([...expanded, pid]);
    pick("");
  };
  const Category = icons[type] || FileText;
  const visible = projects.filter((p) =>
    p.name.toLowerCase().includes(search.trim().toLowerCase()),
  );
  const countMap = (item: Profile) => ({
    ...counts(item),
    ...Object.fromEntries(
      Object.entries(sizes)
        .filter(([key]) => key.startsWith(item.id + "|"))
        .map(([key, n]) => [key.slice(item.id.length + 1), n]),
    ),
  });
  function update(data: Record<string, number>) {
    measure((s) => ({
      ...s,
      ...Object.fromEntries(
        Object.entries(data).map(([k, n]) => [project.id + "|" + k, n]),
      ),
    }));
  }
  return (
    <Details.Provider value={{ pick, id, host, counts: update }}>
      <div
        className="pc-library"
        data-hidden={hidden}
        data-detail={!!id}
        style={
          {
            "--tree-width": tree + "px",
            "--detail-width": detail + "px",
          } as CSSProperties
        }
      >
        <nav aria-label={tr("资源目录")} hidden={hidden}>
          <header>
            <strong>{tr("资源目录")}</strong>
            <button
              className="pc-icon"
              title={tr("全部展开")}
              aria-label={tr("全部展开")}
              onClick={() => expand(projects.map((p) => p.id))}
            >
              <ChevronsUpDown />
            </button>
            <button
              className="pc-icon"
              title={tr("全部折叠")}
              aria-label={tr("全部折叠")}
              onClick={() => expand([])}
            >
              <ChevronsDownUp />
            </button>
          </header>
          {projects.length > 1 && (
            <label className="lib-search">
              <Search />
              <input
                value={search}
                onChange={(e) => find(e.target.value)}
                placeholder={tr("查找项目")}
                aria-label={tr("查找项目")}
              />
            </label>
          )}
          {extra}
          {!visible.length && <p>{tr("没有匹配的记录")}</p>}
          {visible.map((item) => {
            const active = project.id === item.id,
              unfolded = expanded.includes(item.id),
              data = countMap(item);
            return (
              <section key={item.id}>
                <div className="lib-project" data-active={active}>
                  <button
                    className="pc-branch"
                    aria-label={item.name}
                    aria-expanded={unfolded}
                    onClick={() => flip(item.id)}
                  >
                    {unfolded ? <ChevronDown /> : <ChevronRight />}
                  </button>
                  <button
                    className="lib-project-name"
                    aria-pressed={active}
                    onClick={() => selected(item.id)}
                    title={item.name}
                  >
                    <Box />
                    <span>{item.name}</span>
                    {item.archived && <small>{tr("已归档")}</small>}
                    {projects.some(
                      (p) => p.id !== item.id && p.name === item.name,
                    ) && <small>{item.id.slice(0, 8)}</small>}
                  </button>
                </div>
                {unfolded && (
                  <div className="lib-branches">
                    {Object.entries(options).map(([k, name]) => {
                      const Icon = icons[k] || FileText;
                      return (
                        <button
                          key={k}
                          aria-pressed={active && type === k}
                          onClick={() => selected(item.id, k)}
                        >
                          <Icon />
                          <span>{tr(name)}</span>
                          {data[k] !== undefined && <small>{data[k]}</small>}
                        </button>
                      );
                    })}
                  </div>
                )}
              </section>
            );
          })}
        </nav>
        {!hidden && (
          <ResizeHandle
            value={tree}
            change={setTree}
            min={190}
            max={390}
            reset={260}
            label="调整目录宽度"
          />
        )}
        <section className="pc-resources">
          <header className="lib-heading">
            <button
              className="pc-icon"
              aria-label={tr("切换资源目录")}
              title={tr("切换资源目录")}
              aria-expanded={!hidden}
              onClick={() => toggle(!hidden)}
            >
              <PanelLeft />
            </button>
            <span title={project.name}>{project.name}</span>
            <ChevronRight />
            <Category />
            <h2>{tr(options[type])}</h2>
          </header>
          {children}
        </section>
        <div className="lib-side">
          <div ref={mount} style={{ display: "contents" }} />
          {id && (
            <ResizeHandle
              value={detail}
              change={setDetail}
              min={248}
              max={480}
              reset={320}
              reverse
              label="调整详情宽度"
            />
          )}
        </div>
      </div>
    </Details.Provider>
  );
}
