import { createHash } from "node:crypto";
import { readdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import {
  pack,
  entry,
  newer,
  ensure,
  maxBytes,
  directory,
  published,
  packagePath,
} from "../packages/platform/extension-sdk.ts";

export function read(file) {
  const data = readFileSync(file);
  ensure(data.length <= maxBytes);
  return JSON.parse(data.toString("utf8").replace(/^\uFEFF/, ""));
}

async function history(registry) {
  const high = new Map();
  const previous = new Map();
  let base = 0;
  const releases = resolve(registry, "releases");
  for (const file of readdirSync(releases)
    .filter((name) => /^\d+\.json$/.test(name))
    .sort((a, b) => parseInt(a) - parseInt(b))) {
    const index = await directory(read(resolve(releases, file)));
    ensure(file === index.sequence + ".json" && index.sequence > base);
    base = index.sequence;
    previous.clear();
    for (const p of index.packages) {
      const b = await published(read(resolve(registry, packagePath(p))), p);
      const old = high.get(p.id);
      ensure(
        !old ||
          newer(p.version, old.version) ||
          (p.version === old.version && p.sha256 === old.sha256),
        "Conflicting release history",
      );
      high.set(p.id, p);
      previous.set(p.id, b);
    }
  }
  ensure(base > 0, "No signed baseline");
  return { base, previous, high };
}

export async function draft(registry) {
  const { base, previous } = await history(registry);
  ensure(Number.isSafeInteger(base + 1));
  return {
    sequence: base + 1,
    manifests: [...previous.values()].map((b) => b.manifest),
  };
}

export async function review(input, registry) {
  ensure(input && Object.keys(input).sort().join(",") === "manifests,sequence");
  const { sequence, manifests } = input;
  ensure(
    Array.isArray(manifests) && manifests.length >= 1 && manifests.length <= 32,
  );
  const { base, previous, high } = await history(registry);
  ensure(
    Number.isSafeInteger(sequence) && sequence > base,
    "Expected a higher release sequence",
  );
  const changes = [];
  const ids = new Set();
  for (const raw of manifests) {
    const b = await pack(raw);
    const p = entry(b);
    ensure(
      p.id.startsWith("testos.") && !ids.has(p.id),
      "Expected distinct official IDs",
    );
    ids.add(p.id);
    const old = high.get(p.id);
    ensure(
      !old ||
        newer(p.version, old.version) ||
        (p.version === old.version && p.sha256 === old.sha256),
      "Version rollback or changed content without a version bump",
    );
    const prior = previous.get(p.id);
    previous.delete(p.id);
    changes.push({
      ...p,
      action: !prior ? "add" : prior.sha256 === p.sha256 ? "retain" : "update",
      before: prior?.manifest ?? null,
      after: b.manifest,
      includesLoad: b.manifest.recipes.some((r) =>
        r.steps.some((s) => s.op === "load"),
      ),
    });
  }
  for (const b of previous.values())
    changes.push({
      ...entry(b),
      action: "remove",
      before: b.manifest,
      after: null,
    });
  const report = { format: "market-review/1", base, sequence, changes };
  return {
    ...report,
    digest: createHash("sha256").update(JSON.stringify(report)).digest("hex"),
  };
}
