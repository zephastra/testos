import assert from "node:assert/strict";
import { draft, review } from "./registry-review.mjs";
import { readFileSync } from "node:fs";
import {
  catalogChanges,
  directory,
  published,
  packagePath,
  pack,
} from "../packages/platform/extension-sdk.ts";

const read = (path) => JSON.parse(readFileSync("registry/" + path, "utf8"));
const d = await directory(read("releases/2.json"));
const first = await directory(read("releases/1.json"));
assert.equal(d.packages.length, 5);
const browser = d.packages.find((p) => p.id === "testos.browser");
const old = first.packages.find((p) => p.id === browser.id);
const changes = catalogChanges(first, d);
assert.deepEqual(changes.updated, [browser.id]);
assert.throws(() => catalogChanges(d, first), /Stale index/);
assert.throws(() => catalogChanges(d, { ...first, sequence: 3 }), /rollback/);
assert.throws(() =>
  catalogChanges(d, { ...d, sequence: 3, packages: [{ ...browser, sha256: "0".repeat(64) }] }),
);
const value = read(packagePath(browser));
const candidate = await draft("registry");
const { manifests } = candidate;
const latest = await directory(
  read("releases/" + (candidate.sequence - 1) + ".json"),
);
assert.deepEqual(
  manifests,
  latest.packages.map((p) => read(packagePath(p)).manifest),
);
const test = (list, sequence = candidate.sequence) =>
  review({ sequence, manifests: list }, "registry");
const baseline = await test(manifests);
assert.ok(baseline.changes.every((x) => x.action === "retain"));
const revised = {
  ...manifests[0],
  version: "99999.99999.99999",
  recipes: [{ id: "load", name: "Load", steps: [{ op: "load" }] }],
};
const diff = await test([revised]);
assert.equal(diff.changes[0].action, "update");
assert.equal(diff.changes[0].includesLoad, true);
assert.equal(
  diff.changes.filter((x) => x.action === "remove").length,
  manifests.length - 1,
);
assert.notEqual(
  diff.digest,
  (await test([{ ...revised, name: "Changed" }])).digest,
);
await assert.rejects(test([read(packagePath(old)).manifest]));
await assert.rejects(
  test([{ ...manifests[0], name: manifests[0].name + "a" }]),
);
await assert.rejects(test(manifests, latest.sequence));
await assert.rejects(test([revised, revised]));
await assert.rejects(test([{ ...revised, sdk: 2 }]));
await assert.rejects(test([{ ...revised, id: "local.mock" }]));
const b = await published(value, browser);
assert.equal(b.manifest.version, "1.1.0");
assert.equal(
  (await published(read(packagePath(old)), old)).manifest.version,
  "1.0.0",
);
await assert.rejects(directory({ ...d, sequence: 99 }));
await assert.rejects(directory({ ...d, packages: d.packages.slice(1) }));
await assert.rejects(published(value, old));
await assert.rejects(published({ ...value, script: "no" }));
await assert.rejects(published({ ...value, signature: undefined }));
await assert.rejects(
  published({ ...value, manifest: { ...b.manifest, name: "Edited" } }),
);
const rehashed = await pack({ ...b.manifest, name: "Edited" });
await assert.rejects(published({ ...rehashed, signature: value.signature }));
console.log(
  "Catalog signature, release binding, publisher identity and modified files checked",
);
