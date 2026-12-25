// Display-only contract. Never derive a release decision or rule from a measurement.
export type CheckLine = {
  id: number;
  label: string;
  status: string;
  expected?: string;
  observed?: string;
  source?: string;
  note?: string;
  raw?: unknown;
};
export type ReportV1 = {
  schema: "testos.report.v1";
  id: string;
  title: string;
  states: string[];
  rows: CheckLine[];
  gaps: string[];
  scope: [string, string][];
  measurements: [string, string][];
  analysis?: string[];
};
export function displayValue(x: unknown) {
  return (typeof x === "number" && Number.isFinite(x)) ||
    typeof x === "boolean" ||
    (typeof x === "string" && x.trim())
    ? String(x)
    : undefined;
}
export function measures(value: unknown) {
  const fields: [string, string][] = [];
  function walk(x: unknown, key: string, depth: number) {
    if (depth > 4 || fields.length >= 100) return;
    if (x && typeof x === "object") {
      for (const [k, v] of Object.entries(x)) {
        if (
          /password|secret|token|credential|authorization|cookie|key/i.test(k)
        )
          continue;
        walk(v, key ? key + " / " + k : k, depth + 1);
      }
    } else if (typeof x === "number" && Number.isFinite(x))
      fields.push([key, String(x)]);
  }
  walk(value, "", 0);
  return fields;
}
export function category(status: string) {
  if (status === "PASS") return "pass";
  if (["BLOCK", "FAIL", "ASSERTION", "ERROR", "INVALID"].includes(status))
    return "fail";
  if (["NOT_RUN", "SKIPPED"].includes(status)) return "skip";
  return "unknown";
}
export function tally(rows: CheckLine[]) {
  const count = { pass: 0, fail: 0, skip: 0, unknown: 0 };
  for (const row of rows) count[category(row.status)]++;
  return count;
}
