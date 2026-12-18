import { Unzip, UnzipInflate } from "fflate";
import { parseTable, tableFromRows } from "./table-import";

const invalid = () =>
  new Error("请使用单工作表、无公式的 XLSX 或纯文本 DOCX，或另存为 CSV 或 TXT");
async function bytes(file: File) {
  if (!file.size || file.size > 1048576)
    throw Error("请选择不超过 1 MB 的非空文件");
  return new Uint8Array(await file.arrayBuffer());
}
const decode = (data: Uint8Array) =>
  new TextDecoder("utf-8", { fatal: true }).decode(data);
const children = (el: Document | Element, name: string) =>
  Array.from(el.getElementsByTagNameNS("*", name));

function documents(data: Uint8Array, word: boolean) {
  const parts = new Map<string, Document>(),
    seen = new Set<string>();
  let size = 0,
    pending = 0,
    sheets = 0;
  const zip = new Unzip((entry) => {
    const key = entry.name;
    if (
      seen.size >= 256 ||
      seen.has(key) ||
      /vbaProject|externalLinks|\.bin$/i.test(key)
    )
      throw invalid();
    seen.add(key);
    const sheet = /^xl\/worksheets\/[^/]+\.xml$/.test(key);
    if (sheet && ++sheets > 1) throw invalid();
    if (
      word
        ? key !== "word/document.xml"
        : !sheet && key !== "xl/sharedStrings.xml"
    )
      return;
    if ((entry.originalSize ?? 0) > 4194304) throw invalid();
    pending++;
    const decoder = new TextDecoder("utf-8", { fatal: true });
    let text = "";
    entry.ondata = (err, chunk, last) => {
      if (err || (size += chunk.length) > 4194304) throw invalid();
      text += decoder.decode(chunk, { stream: !last });
      if (!last) return;
      if (/<!DOCTYPE|<!ENTITY/i.test(text)) throw invalid();
      const doc = new DOMParser().parseFromString(text, "application/xml");
      if (children(doc, "parsererror").length || children(doc, "f").length)
        throw invalid();
      parts.set(sheet ? "sheet" : key, doc);
      pending--;
    };
    entry.start();
  });
  zip.register(UnzipInflate);
  for (let i = 0; i < data.length; i += 2048)
    zip.push(data.subarray(i, i + 2048), i + 2048 >= data.length);
  if (pending || !parts.has(word ? "word/document.xml" : "sheet"))
    throw invalid();
  return parts;
}
const content = (el: Element) =>
  children(el, "t")
    .map((t) => t.textContent)
    .join("");
function worksheet(data: Uint8Array) {
  const parts = documents(data, false),
    sheet = parts.get("sheet")!,
    dictionary = parts.get("xl/sharedStrings.xml");
  const strings = dictionary ? children(dictionary, "si").map(content) : [];
  const rows = children(sheet, "row");
  if (rows.length < 2 || rows.length > 501) throw invalid();
  let width = 0,
    expanded = 0;
  const matrix = rows.map((r, i) => {
    const values: string[] = Array(width).fill("");
    let prev = -1;
    for (const cell of children(r, "c")) {
      const ref = /^([A-Z]{1,2})\d+$/.exec(cell.getAttribute("r") || "");
      if (!ref) throw invalid();
      const col =
        [...ref[1]].reduce((acc, c) => acc * 26 + c.charCodeAt(0) - 64, 0) - 1;
      if (col <= prev || col >= 32 || (i > 0 && col >= width)) throw invalid();
      prev = col;
      const t = cell.getAttribute("t") || "n",
        raw = children(cell, "v")[0]?.textContent || "";
      let value = raw;
      if (t === "s") {
        if (!/^\d+$/.test(raw) || strings[Number(raw)] === undefined)
          throw invalid();
        value = strings[Number(raw)];
      } else if (t === "inlineStr") value = content(cell);
      else if (t === "b" && /^[01]$/.test(raw)) value = String(raw === "1");
      else if (t !== "n" && t !== "str") throw invalid();
      if ((expanded += value.length) > 1048576) throw invalid();
      values[col] = value;
    }
    if (!i) width = values.length;
    return Array.from(values, (v) => v ?? "");
  });
  return tableFromRows(matrix);
}
export async function readTableFile(file: File) {
  const data = await bytes(file),
    format = file.name.split(".").pop()?.toLowerCase();
  if (format === "xlsx") return worksheet(data);
  if (!format || !["csv", "tsv", "json"].includes(format)) throw invalid();
  return parseTable(decode(data), format);
}
export async function readRequirementFile(file: File) {
  const data = await bytes(file);
  if (/\.(md|txt)$/i.test(file.name)) return decode(data);
  if (!/\.docx$/i.test(file.name)) throw invalid();
  return children(documents(data, true).get("word/document.xml")!, "p")
    .map(content)
    .join("\n");
}
