import { useEffect, useRef, useState } from "react";
import { readSamples } from "@testos/platform/sample-data";
import { translate as tr } from "@testos/i18n";
import { readRequirementFile, readTableFile } from "@testos/platform/office";
import {
  parseTable,
  projectTable,
  requirementCandidates,
  type Projection,
  type Table,
} from "@testos/platform/table-import";

function message(e: unknown) {
  const [key, row] = (e as Error).message.split(" · ");
  return tr(key) + (row ? " · " + tr("数据行") + " " + row : "");
}
const secondary = "button button-secondary";
type Edit = { value: string; change: (text: string) => void };

export function TableImport({
  kind,
  change,
}: {
  kind: Projection["kind"];
  change: Edit["change"];
}) {
  const [table, setTable] = useState<Table>();
  const [fields, setFields] = useState<Projection>({
    kind,
    start: 1,
    count: 1,
    field: -1,
    expected: -1,
  });
  const [busy, setBusy] = useState(false),
    [error, warn] = useState("");
  const [paste, showPaste] = useState(false);
  const limit = kind === "samples" ? 12 : 7;
  const mapping = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (table) mapping.current?.scrollIntoView({ block: "nearest" });
  }, [table]);
  function stage(t: Table) {
    const index = (name: string) => t.headers.findIndex((h) => h === name);
    setFields({
      kind,
      field: index(kind === "samples" ? "input" : "path"),
      expected: index("expected"),
      start: 1,
      count: t.rows.length > limit ? 0 : t.rows.length,
    });
    setTable(t);
    warn("");
    showPaste(false);
  }
  let preview = "",
    issue = "";
  if (table)
    try {
      preview = projectTable(table, fields);
    } catch (e) {
      issue = message(e);
    }
  const column = (key: "field" | "expected", name: string) => (
    <label>
      {name}
      <select
        data-column={key}
        value={fields[key]}
        onChange={(e) =>
          setFields({ ...fields, [key]: Number(e.target.value) })
        }
      >
        <option value={-1}>{tr("选择列")}</option>
        {table?.headers.map((h, i) => (
          <option key={h} value={i}>
            {h}
          </option>
        ))}
      </select>
    </label>
  );
  return (
    <div className="source-import">
      <strong>{tr("映射数据列")} · CSV / TSV / JSON / XLSX</strong>
      <small>
        {tr("本机预览，最多 500 行、32 列、1 MB。仅采用选中的公开值。")}
      </small>
      <label className="import-file button button-secondary">
        {tr("选择表格文件")}
        <input
          type="file"
          data-loading={busy}
          disabled={busy}
          aria-label={tr(kind === "samples" ? "导入样本文件" : "导入路径文件")}
          accept=".csv,.tsv,.json,.xlsx"
          onChange={async (e) => {
            const f = e.currentTarget.files?.[0];
            e.currentTarget.value = "";
            if (!f) return;
            setTable(undefined);
            warn("");
            setBusy(true);
            try {
              stage(await readTableFile(f));
            } catch (err) {
              warn(message(err));
            } finally {
              setBusy(false);
            }
          }}
        />
      </label>
      <details open={paste} onToggle={(e) => showPaste(e.currentTarget.open)}>
        <summary>{tr("粘贴表格或 JSON")}</summary>
        {paste && (
          <PasteTable
            stage={stage}
            fail={(e) => {
              setTable(undefined);
              warn(message(e));
            }}
          />
        )}
      </details>
      {busy && <small role="status">{tr("读取中")}</small>}
      {error && <small role="alert">{error}</small>}
      {table && (
        <div className="mapping-grid" ref={mapping}>
          <strong>
            {tr("数据行")} · {table.rows.length} × {table.headers.length}
          </strong>
          <small>
            {tr("空值")} · {table.rows.flat().filter((v) => !v.trim()).length}　
            {tr("重复行")} ·{" "}
            {table.rows.length -
              new Set(table.rows.map((r) => JSON.stringify(r))).size}
          </small>
          {column("field", kind === "samples" ? "input" : tr("页面路径"))}
          {kind === "samples" && column("expected", "expected")}
          <label>
            {tr("起始数据行")}
            <input
              type="number"
              min={1}
              max={table.rows.length}
              value={fields.start || ""}
              onChange={(e) =>
                setFields({ ...fields, start: Number(e.target.value) })
              }
            />
          </label>
          <label>
            {tr("导入行数")} ≤ {limit}
            <input
              type="number"
              min={1}
              max={limit}
              value={fields.count || ""}
              onChange={(e) =>
                setFields({ ...fields, count: Number(e.target.value) })
              }
            />
          </label>
          {issue ? (
            <small role="alert">{issue}</small>
          ) : (
            <pre>
              {kind === "samples"
                ? readSamples(preview)
                    .map((r) => r.input + " → " + r.expected)
                    .join("\n")
                : preview}
            </pre>
          )}
          <button
            type="button"
            className={secondary}
            onClick={() => setTable(undefined)}
          >
            {tr("取消")}
          </button>
          <button
            type="button"
            className="button button-primary"
            disabled={!preview}
            onClick={() => {
              change(preview);
              setTable(undefined);
            }}
          >
            {tr("应用映射")}
          </button>
        </div>
      )}
      {(table || busy) && <small>{tr("应用映射后才会替换编辑框的内容")}</small>}
    </div>
  );
}
function PasteTable({
  stage,
  fail,
}: {
  stage: (t: Table) => void;
  fail: (e: unknown) => void;
}) {
  const [raw, set] = useState("");
  return (
    <>
      <textarea
        aria-label={tr("粘贴表格或 JSON")}
        maxLength={1048576}
        value={raw}
        onChange={(e) => set(e.target.value)}
      />
      <button
        type="button"
        className={secondary}
        onClick={() => {
          try {
            stage(
              parseTable(
                raw,
                raw.trimStart().startsWith("[")
                  ? "json"
                  : raw.includes("\t")
                    ? "tsv"
                    : "csv",
              ),
            );
          } catch (e) {
            fail(e);
          }
        }}
      >
        {tr("预览数据")}
      </button>
    </>
  );
}
export function PageDataEditor({ value, change }: Edit) {
  return (
    <>
      <label>
        {tr("附加页面路径，每行一个")}
        <textarea
          required
          name="value"
          rows={3}
          value={value}
          onChange={(e) => change(e.target.value)}
          placeholder={"/orders\n/cart"}
        />
      </label>
      <small>{tr("同源路径，最多 7 条。不会提交表单或导入账号。")}</small>
      <TableImport kind="dataset" change={change} />
    </>
  );
}
export function RequirementEditor({ value, change }: Edit) {
  const source = useRef<HTMLTextAreaElement>(null);
  const [options, set] = useState<string[]>([]),
    [error, warn] = useState("");
  const [busy, setBusy] = useState(false),
    [paste, showPaste] = useState(false);
  function review(text: string) {
    const candidates = requirementCandidates(text);
    set(candidates);
    warn(
      candidates.length ? "" : tr("未找到可用的公开条款，请手动填写需求简述"),
    );
    showPaste(false);
  }
  return (
    <>
      <label>
        {tr("公开需求简述")}
        <textarea
          data-missing
          required
          name="description"
          rows={4}
          maxLength={180}
          value={value}
          placeholder={tr("例如，订单提交后库存只扣减一次")}
          onChange={(e) => change(e.target.value)}
        />
      </label>
      <small>{tr("需求用于追溯，不会自动变成判据。请勿填写敏感信息。")}</small>
      <div className="source-import">
        <strong>{tr("提取候选验收条款")} · TXT / MD / DOCX</strong>
        <small>
          {tr("本机按句筛选，最多 30 条。点选一条替换简述，核对后再保存。")}
        </small>
        <label className="import-file button button-secondary">
          {tr("导入需求文档")}
          <input
            type="file"
            data-loading={busy}
            aria-label={tr("导入需求文档")}
            disabled={busy}
            accept=".txt,.md,.docx"
            onChange={async (e) => {
              const f = e.currentTarget.files?.[0];
              e.currentTarget.value = "";
              if (!f) return;
              setBusy(true);
              set([]);
              warn("");
              try {
                review(await readRequirementFile(f));
              } catch (err) {
                warn(message(err));
              } finally {
                setBusy(false);
              }
            }}
          />
        </label>
        <details open={paste} onToggle={(e) => showPaste(e.currentTarget.open)}>
          <summary>{tr("粘贴需求原文")}</summary>
          {paste && (
            <>
              <textarea ref={source} maxLength={1048576} aria-label={tr("粘贴需求原文")} />
              <button
                type="button"
                disabled={busy}
                className={secondary}
                onClick={() => review(source.current?.value || "")}
              >
                {tr("提取候选验收条款")}
              </button>
            </>
          )}
        </details>
        {error && <small role="alert">{error}</small>}
        {options.map((v) => (
          <button
            type="button"
            className="input-port-row"
            key={v}
            onClick={() => {
              change(v);
              set([]);
            }}
          >
            {v}
          </button>
        ))}
      </div>
    </>
  );
}
