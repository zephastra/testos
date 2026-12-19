import { translate as tr } from "@testos/i18n";
import { TableImport } from "./source-import";
import { readSamples } from "@testos/platform/sample-data";
export function DataEditor({
  value,
  change,
}: {
  value: string;
  change: (v: string) => void;
}) {
  let error = "";
  let count = 0;
  try {
    count = readSamples(value).length;
  } catch {
    if (value.trim()) error = tr("请检查样本格式，其他列名可使用下方映射");
  }
  return (
    <>
      <label>
        {tr("公开边界样本")} · JSON / CSV
        <textarea
          name="value"
          rows={5}
          required
          maxLength={8192}
          value={value}
          spellCheck={false}
          onChange={(e) => {
            change(e.target.value);
          }}
          placeholder={tr("粘贴 JSON 或 CSV，或点击下方填入示例")}
        />
      </label>
      {!value.trim() && (
        <button
          type="button"
          className="button button-secondary"
          onClick={() => {
            change("input,expected\n99,false\n100,false\n101,true");
          }}
        >
          {tr("填入示例")}
        </button>
      )}
      <TableImport kind="samples" change={change} />
      <small>
        {tr("仅支持 1–12 行不重复的整数 input 和布尔 expected")} · {count}/12
      </small>
      <small>
        {tr("仅用于单参数整数比较。公开样本将保存在计划中，请勿导入敏感数据。")}
      </small>
      {error && <small role="alert">{error}</small>}
    </>
  );
}
