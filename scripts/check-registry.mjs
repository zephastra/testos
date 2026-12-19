import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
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
const value = read(packagePath(browser));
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
