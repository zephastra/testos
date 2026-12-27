// Dependency-free SDK. Shared by the two clients and the offline packager.
export const metrics = [
  "loaded",
  "verified",
  "failed",
  "findings",
  "gaps",
  "registered",
] as const;
export type Metric = (typeof metrics)[number];
export const operations = [
  "browser",
  "source",
  "get",
  "load",
  "replay",
  "assert",
  "measure",
] as const;
export type Operation = (typeof operations)[number];
export type Preset = {
  op: Operation;
  mobile?: boolean;
  dark?: boolean;
  field?: Metric;
  input?: "requirement" | "samples" | "dataset" | "target";
};
export type Recipe = { id: string; name: string; steps: Preset[] };
export type Extension = {
  sdk: 1;
  id: string;
  version: string;
  name: string;
  recipes: Recipe[];
};
export type Bundle = { manifest: Extension; sha256: string };
export const maxBytes = 32768;
export const revision =
  /^(0|[1-9]\d{0,4})\.(0|[1-9]\d{0,4})\.(0|[1-9]\d{0,4})$/;
export function newer(a: string, b: string) {
  const parts = b.split(".");
  for (const [i, v] of a.split(".").entries()) {
    const delta = Number(v) - Number(parts[i]);
    if (delta) return delta > 0;
  }
  return false;
}
export function ensure(ok: unknown, reason = "Invalid extension"): asserts ok {
  if (!ok) throw Error(reason);
}
function keys(
  input: unknown,
  allowed: string[],
): asserts input is Record<string, unknown> {
  ensure(
    input &&
      typeof input === "object" &&
      !Array.isArray(input) &&
      Object.keys(input).every((k) => allowed.includes(k)),
    "Unsupported field",
  );
}
function label(v: unknown): string {
  ensure(
    typeof v === "string" &&
      /^[\p{L}\p{N}][\p{L}\p{N} _+·.-]{0,39}$/u.test(v) &&
      v === v.trim(),
    "Invalid name",
  );
  return v;
}
function preset(v: unknown, previous?: Preset): Preset {
  keys(v, ["op", "mobile", "dark", "input", "field"]);
  const op = v.op as Operation;
  ensure(operations.includes(op), "Unsupported operation");
  const p: Preset = { op };
  for (const k of ["mobile", "dark"] as const)
    if (k in v) {
      ensure(op === "browser" && typeof v[k] === "boolean");
      p[k] = v[k];
    }
  if (op === "assert" || op === "measure")
    ensure(previous?.op === "browser", "Expected ui.v1");
  if (op === "measure") {
    ensure(metrics.includes(v.field as Metric), "Unknown metric");
    p.field = v.field as Metric;
  } else ensure(!("field" in v));
  if ("input" in v) {
    const k = v.input;
    ensure(
      (k === "samples" && op === "source") ||
        (k === "dataset" && op === "browser") ||
        (k === "target" && (op === "get" || op === "browser")) ||
        (k === "requirement" && op !== "measure"),
      "Incompatible input",
    );
    p.input = k;
  }
  return p;
}
export function validate(v: unknown): Extension {
  keys(v, ["sdk", "id", "version", "name", "recipes"]);
  ensure(v.sdk === 1, "Expected SDK 1");
  ensure(
    typeof v.id === "string" &&
      /^(testos|local)\.[a-z][a-z0-9-]{1,31}$/.test(v.id),
    "Invalid ID",
  );
  ensure(
    typeof v.version === "string" && revision.test(v.version),
    "Expected x.y.z",
  );
  ensure(
    Array.isArray(v.recipes) && v.recipes.length >= 1 && v.recipes.length <= 16,
  );
  const ids = new Set<string>();
  const recipes = v.recipes.map((item: unknown) => {
    keys(item, ["id", "name", "steps"]);
    ensure(
      typeof item.id === "string" &&
        /^[a-z][a-z0-9-]{0,29}$/.test(item.id) &&
        !ids.has(item.id),
      "Invalid recipe ID",
    );
    ids.add(item.id);
    ensure(
      Array.isArray(item.steps) &&
        item.steps.length >= 1 &&
        item.steps.length <= 8,
    );
    const steps: Preset[] = [];
    for (const s of item.steps) steps.push(preset(s, steps[steps.length - 1]));
    return { id: item.id, name: label(item.name), steps };
  });
  const result: Extension = {
    sdk: 1,
    id: v.id,
    version: v.version,
    name: label(v.name),
    recipes,
  };
  ensure(
    new TextEncoder().encode(JSON.stringify(result)).length <= maxBytes - 128,
  );
  return result;
}
export async function pack(input: unknown): Promise<Bundle> {
  const manifest = validate(input);
  const data = new TextEncoder().encode(JSON.stringify(manifest));
  const hash = await crypto.subtle.digest("SHA-256", data);
  return {
    manifest,
    sha256: Array.from(new Uint8Array(hash), (n) =>
      n.toString(16).padStart(2, "0"),
    ).join(""),
  };
}
export async function verify(v: unknown): Promise<Bundle> {
  keys(v, ["manifest", "sha256"]);
  const result = await pack(v.manifest);
  ensure(result.sha256 === v.sha256, "SHA-256 mismatch");
  return result;
}

// The key belongs to the offline publisher. Only signed testos.* bundles can
// extend the official namespace independently of the client release.
export const registryKey =
  "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEeeW4fCF9CNno+2hcGRKZmY+5T3Ehch6PEhqk/nf+TVnb/bE1W4g1bnmLxE0DA4O5cauTZOJMvKn/YHiLi0HHJw==";
export type Published = Bundle & { signature: string };
export type Entry = { id: string; version: string; sha256: string };
export type Directory = {
  schema: 1;
  sequence: number;
  packages: Entry[];
  signature: string;
};
// Call only with directories returned by directory(). A higher sequence
// cannot silently downgrade an extension already in the cached catalog.
export function catalogChanges(previous: Directory, next: Directory) {
  ensure(
    next.sequence > previous.sequence || next.signature === previous.signature,
    "Stale index",
  );
  const old = new Map(previous.packages.map((p) => [p.id, p]));
  const added: string[] = [];
  const updated: string[] = [];
  for (const p of next.packages) {
    const before = old.get(p.id);
    if (!before) added.push(p.id);
    else if (before.version === p.version)
      ensure(before.sha256 === p.sha256, "Version changed");
    else {
      ensure(newer(p.version, before.version), "Version rollback");
      updated.push(p.id);
    }
    old.delete(p.id);
  }
  return { added, updated, removed: [...old.keys()] };
}
const bytes = (v: string) => Uint8Array.from(atob(v), (c) => c.charCodeAt(0));
export function signingBytes(
  kind: "index" | "bundle",
  value: Entry | Omit<Directory, "signature">,
) {
  return new TextEncoder().encode(
    "TestOS.registry.v1/" + kind + "\n" + JSON.stringify(value),
  );
}
async function authentic(data: Uint8Array<ArrayBuffer>, signature: unknown) {
  ensure(
    typeof signature === "string" && /^[A-Za-z0-9+/]{86}==$/.test(signature),
    "Missing signature",
  );
  const key = await crypto.subtle.importKey(
    "spki",
    bytes(registryKey),
    { name: "ECDSA", namedCurve: "P-256" },
    false,
    ["verify"],
  );
  ensure(
    await crypto.subtle.verify(
      { name: "ECDSA", hash: "SHA-256" },
      key,
      bytes(signature),
      data,
    ),
    "Invalid publisher signature",
  );
  return signature;
}
export function entry(b: Bundle): Entry {
  return { id: b.manifest.id, version: b.manifest.version, sha256: b.sha256 };
}
export async function published(
  v: unknown,
  expected?: Entry,
): Promise<Published> {
  keys(v, ["manifest", "sha256", "signature"]);
  const b = await verify({ manifest: v.manifest, sha256: v.sha256 });
  const e = entry(b);
  ensure(
    e.id.startsWith("testos.") &&
      (!expected ||
        (e.id === expected.id &&
          e.version === expected.version &&
          e.sha256 === expected.sha256)),
    "Package mismatch",
  );
  const signature = await authentic(signingBytes("bundle", e), v.signature);
  return { ...b, signature };
}
export async function directory(v: unknown): Promise<Directory> {
  keys(v, ["schema", "sequence", "packages", "signature"]);
  const sequence = v.sequence;
  ensure(
    v.schema === 1 &&
      typeof sequence === "number" &&
      Number.isSafeInteger(sequence) &&
      sequence > 0,
  );
  ensure(
    Array.isArray(v.packages) &&
      v.packages.length > 0 &&
      v.packages.length <= 32,
  );
  const seen = new Set<string>();
  const packages = v.packages.map((p: unknown) => {
    keys(p, ["id", "version", "sha256"]);
    const { id, version, sha256 } = p;
    ensure(
      typeof id === "string" &&
        /^testos\.[a-z][a-z0-9-]{1,31}$/.test(id) &&
        !seen.has(id),
    );
    ensure(
      typeof version === "string" &&
        revision.test(version) &&
        typeof sha256 === "string" &&
        /^[a-f0-9]{64}$/.test(sha256),
    );
    seen.add(id);
    return { id, version, sha256 };
  });
  const index = { schema: 1 as const, sequence, packages };
  const signature = await authentic(signingBytes("index", index), v.signature);
  return { ...index, signature };
}
export const packagePath = (p: Entry) =>
  p.id.slice(7) + "/" + p.version + ".json";
