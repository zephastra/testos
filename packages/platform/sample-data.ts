/** Only these public values can cross the boundary-example input. Never store file contents. */
export type Sample = { input: number; expected: boolean|number };
export function readSamples(raw: string): Sample[] {
  const error = () =>
    new Error("请输入 1–12 行不重复的整数 input，expected 统一为整数或布尔值");
  if (raw.length > 8192) throw error();
  const text = raw.trim();
  let data: unknown;
  if (text.startsWith("[")) {
    try {
      data = JSON.parse(text);
    } catch {
      throw error();
    }
    if (
      !Array.isArray(data) ||
      text.match(/"input"\s*:/g)?.length !== data.length ||
      text.match(/"expected"\s*:/g)?.length !== data.length
    )
      throw error();
  } else {
    const [header, ...rows] = text.split(/\r?\n/);
    if (header.trim() !== "input,expected") throw error();
    data = rows.map((row) => {
      const m = /^(-?\d+),(true|false|-?\d+)$/i.exec(row.trim());
      if (!m) throw error();
      return { input: Number(m[1]), expected: /^-?\d+$/.test(m[2]) ? Number(m[2]) : m[2].toLowerCase() === "true" };
    });
  }
  if (!Array.isArray(data) || !data.length || data.length > 12) throw error();
  const seen = new Set<number>();
  const resultType=typeof data[0]?.expected;
  return data.map((v) => {
    if (
      !v ||
      Object.keys(v).length !== 2 ||
      !Number.isSafeInteger(v.input) ||
      Math.abs(v.input) > 1e15 + 1 ||
      typeof v.expected !== resultType ||
      (resultType!=="boolean" && (!Number.isSafeInteger(v.expected)||Math.abs(v.expected)>1e15+1)) ||
      seen.has(v.input)
    )
      throw error();
    seen.add(v.input);
    return { input: v.input, expected: v.expected };
  });
}
export function sampleKey(rows: Sample[]) {
  return JSON.stringify(
    rows.map(({ input, expected }) => ({ input, expected })),
  );
}
