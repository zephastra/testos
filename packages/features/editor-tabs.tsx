import { useRef, useState, type ComponentType } from "react";
import { Workflow, Plus, X, LoaderCircle } from "lucide-react";
import { translate as tr } from "@testos/i18n";
import type { StudioHost } from "@testos/platform/workflow";

type Info = {
  name: string;
  busy: boolean;
  documentId: string;
  editing: boolean;
};
export type DocumentProps = {
  host: StudioHost;
  visible: boolean;
  initial: boolean;
  opened: string[];
  publish: (info: Info) => void;
};
const blank = (id: number) => ({
  id,
  name: "",
  busy: false,
  documentId: "",
  editing: false,
});
export function EditorTabs({
  host,
  Editor,
}: {
  host: StudioHost;
  Editor: ComponentType<DocumentProps>;
}) {
  const [items, set] = useState([blank(0)]),
    [active, select] = useState(0);
  const counter = useRef(0);
  const show = items.length > 1 || items[0].editing;
  function add() {
    const id = ++counter.current;
    set((rows) => [...rows, blank(id)]);
    select(id);
  }
  function close(id: number) {
    const row = items.find((t) => t.id === id);
    if (!row || row.busy || items.length < 2) return;
    const next = items.filter((t) => t.id !== id);
    set(next);
    if (active === id) select(next[next.length - 1].id);
  }
  return (
    <div className="wf-tabs" data-tabs={show}>
      {show && (
        <nav aria-label={tr("工作流标签")} className="wf-tabstrip">
          {items.map((t, i) => (
            <div key={t.id} data-active={t.id === active}>
              <button
                aria-current={t.id === active ? "page" : undefined}
                title={t.name}
                onClick={() => select(t.id)}
              >
                {t.busy ? <LoaderCircle size={14} /> : <Workflow size={14} />}
                <span>{t.name || tr("新建测试")}</span>
              </button>
              {items.length > 1 && (
                <button
                  aria-label={tr("关闭标签") + " " + (i + 1)}
                  disabled={t.busy}
                  onClick={() => close(t.id)}
                >
                  <X size={13} />
                </button>
              )}
            </div>
          ))}
          <button
            disabled={items.length >= 8}
            aria-label={tr("新建工作流标签")}
            title={tr("新建工作流标签")}
            onClick={add}
          >
            <Plus size={16} />
          </button>
        </nav>
      )}
      {items.map((t) => (
        <div key={t.id} className="wf-document" hidden={active !== t.id}>
          <Editor
            host={host}
            initial={t.id === 0}
            visible={t.id === active}
            opened={items
              .filter((v) => v.id !== t.id && v.editing)
              .map((v) => v.documentId)}
            publish={(info) =>
              set((rows) =>
                rows.map((r) => (r.id === t.id ? { ...r, ...info } : r)),
              )
            }
          />
        </div>
      ))}
    </div>
  );
}
