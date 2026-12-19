import { readSamples, sampleKey } from "./sample-data";

export type Table = { headers: string[]; rows: string[][] };
export type Projection = {
  kind: "samples" | "dataset";
  field: number;
  expected: number;
  start: number;
  count: number;
};
const invalid = () =>
  new Error("请提供表头和 1–500 行数据，列名唯一，最多 32 列");
export function tableFromRows(matrix: string[][]): Table {
  const [head, ...rows] = matrix;
  const headers = head?.map((v) => v.trim());
  if (
    !headers?.length ||
    headers.length > 32 ||
    !rows.length ||
    rows.length > 500 ||
    headers.some((h) => !h || h.length > 80) ||
    new Set(headers).size !== headers.length ||
    rows.some((r) => r.length !== headers.length)
  )
    throw invalid();
  return { headers, rows };
}

export function parseTable(raw: string, format: string): Table {
  const text = raw.replace(/^\uFEFF/, "").replace(/[\r\n]+$/, "");
  if (text.length > 1048576) throw invalid();
  if (format === "json") {
    let data: unknown;
    try {
      data = JSON.parse(text);
    } catch {
      throw invalid();
    }
    if (
      !Array.isArray(data) ||
      !data.length ||
      data.length > 500 ||
      !data[0] ||
      typeof data[0] !== "object"
    )
      throw invalid();
    const keys = Object.keys(data[0]);
    if (keys.length > 32) throw invalid();
    // Reject duplicate JSON properties instead of silently using the last value.
    if (
      text.match(/"(?:[^"\\]|\\.)*"\s*:/g)?.length !==
      keys.length * data.length
    )
      throw invalid();
    const rows = data.map((row) => {
      if (
        !row ||
        typeof row !== "object" ||
        Array.isArray(row) ||
        Object.keys(row).length !== keys.length
      )
        throw invalid();
      return keys.map((k) => {
        if (
          !Object.hasOwn(row, k) ||
          (typeof row[k] === "object" && row[k] !== null)
        )
          throw invalid();
        return String(row[k] ?? "");
      });
    });
    return tableFromRows([keys, ...rows]);
  }
  const sep = format === "tsv" ? "\t" : ",",
    rows: string[][] = [];
  let row: string[] = [],
    cell = "",
    quoted = false,
    closed = false;
  for (let i = 0; i <= text.length; i++) {
    const c = text[i] ?? "\n";
    if (quoted) {
      if (c !== '"') cell += c;
      else if (text[i + 1] === '"') {
        cell += '"';
        i++;
      } else {
        quoted = false;
        closed = true;
      }
    } else if (c === sep || c === "\n" || c === "\r") {
      row.push(cell);
      cell = "";
      closed = false;
      if (row.length > 32 || rows.length > 500) throw invalid();
      if (c !== sep) {
        rows.push(row);
        row = [];
        if (c === "\r" && text[i + 1] === "\n") i++;
      }
    } else if (closed) throw invalid();
    else if (c === '"' && !cell) quoted = true;
    else if (c === '"') throw invalid();
    else cell += c;
  }
  if (quoted) throw invalid();
  return tableFromRows(rows);
}

export function projectTable(table: Table, p: Projection) {
  const { field, expected, start, count, kind } = p;
  const valid = (i: number) =>
    Number.isInteger(i) && i >= 0 && i < table.headers.length;
  if (
    !valid(field) ||
    (kind === "samples" && (!valid(expected) || expected === field))
  )
    throw Error("请为每个输入选择不同的列");
  if (
    !Number.isInteger(start) ||
    !Number.isInteger(count) ||
    start < 1 ||
    count < 1 ||
    count > (kind === "samples" ? 12 : 7) ||
    start + count - 1 > table.rows.length
  )
    throw Error("请调整起始行和导入行数");
  const rows = table.rows.slice(start - 1, start + count - 1),
    seen = new Set<string>();
  const values = rows.map((r, i) => {
    const value = r[field].trim();
    if (kind === "samples") {
      if (
        !/^-?\d+$/.test(value) ||
        Math.abs(Number(value)) > 1e15 + 1 ||
        !/^(true|false|-?\d+)$/i.test(r[expected].trim())
      )
        throw Error("预期结果应为整数或布尔值 · " + (start + i));
    } else if (
      value.length > 160 ||
      !/^\/(?:[a-zA-Z0-9_-][a-zA-Z0-9_.-]*(?:\/[a-zA-Z0-9_-][a-zA-Z0-9_.-]*)*\/?)?$/.test(
        value,
      )
    )
      throw Error("需要不带查询参数的站内路径 · " + (start + i));
    const key = kind === "samples" ? String(Number(value)) : value;
    if (seen.has(key)) throw Error("输入重复 · " + (start + i));
    seen.add(key);
    return kind === "samples"
      ? key + "," + r[expected].trim().toLowerCase()
      : key;
  });
  return kind === "samples"
    ? sampleKey(readSamples("input,expected\n" + values.join("\n")))
    : values.join("\n");
}

export function requirementCandidates(text: string) {
  // Only suggest verbatim fragments. Selection never writes a rule or an approval.
  const unique = new Set<string>();
  for (const line of text.split(/[\r\n]+|(?<=[。！？])|(?<=[.!?])\s+/)) {
    const v = line.replace(/^\s*(?:[-*#]+|\d+[.)、])\s*/, "").trim();
    if (
      !v ||
      v.length > 180 ||
      /[\x00-\x1f@\\/:=]|password|token|secret|bearer|密码|密钥/i.test(v)
    )
      continue;
    if (
      /必须|应当|应该|应能|不得|不能|禁止|只能|需要|当.+时|预期|验收|至少|最多|超过|应返回|应显示|\b(?:shall|must|should|then|expected|given|when)\b/i.test(
        v,
      )
    )
      unique.add(v);
    if (unique.size === 30) break;
  }
  return [...unique];
}
