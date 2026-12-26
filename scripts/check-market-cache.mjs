// Use the same signed fixtures as check-registry. Do not access a real client cache.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
const require = createRequire(new URL("../apps/desktop/package.json", import.meta.url));
const build = require("esbuild").buildSync({
  entryPoints: ["packages/platform/registry.ts"],
  bundle: true, write: false, format: "esm",
});
const {refreshMarket, loadMarket} = await import("data:text/javascript;base64," +
  Buffer.from(build.outputFiles[0].contents).toString("base64"));
const cache = new Map();
Object.defineProperty(globalThis, "localStorage", {
  value: {getItem: k => cache.get(k) ?? null, setItem: (k,v) => cache.set(k,v)},
});
const real = globalThis.fetch;
let sequence = 1;
const calls = [];
globalThis.fetch = async (url, options) => {
  assert.equal(options.credentials, "omit");
  assert.equal(options.redirect, "error");
  const path = url.split("/registry/")[1];
  calls.push(path);
  if (process.argv.includes("--online")) return real(url, options);
  const file = path === "index.json" ? "releases/" + sequence + ".json" : path;
  return Response.json(JSON.parse(readFileSync("registry/" + file)));
};
const first = await refreshMarket();
assert.equal(calls.length, 1 + first.bundles.length);
calls.length = 0;
await refreshMarket();
assert.deepEqual(calls, ["index.json"]);
if (!process.argv.includes("--online")) {
  sequence = 2;
  calls.length = 0;
  const newer = await refreshMarket();
  assert.equal(newer.index.sequence, 2);
  const missing = newer.bundles.filter(b => !first.bundles.some(old => old.sha256===b.sha256));
  assert.equal(calls.length, 1 + missing.length);
  sequence = 1;
  await assert.rejects(refreshMarket(), /Stale index/);
  assert.equal((await loadMarket()).index.sequence, 2);
  const key = [...cache.keys()][0];
  const broken = JSON.parse(cache.get(key));
  broken.bundles[0].manifest.version = "0.0.0";
  cache.set(key, JSON.stringify(broken));
  assert.equal(await loadMarket(), undefined);
  sequence = 2;
  await refreshMarket();
  assert.equal((await loadMarket()).index.sequence, 2);
}
console.log("Signed market refresh verified", (await loadMarket()).index.sequence);
