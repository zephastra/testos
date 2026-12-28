const assert = require("node:assert/strict");
const { buildSync } = require("esbuild");
const path = require("node:path");
const bundle = buildSync({
  stdin: {
    contents: `export * from "./extension-sdk";export * from "./extensions";export * from "./workflow";export * from "./inputs";export * from "./projects";export * from "./registry";`,
    resolveDir: path.resolve(__dirname, "../../packages/platform"),
  },
  bundle: true,
  write: false,
  format: "cjs",
  platform: "node",
});
const api = { exports: {} };
new Function("module", "exports", bundle.outputFiles[0].text)(api, api.exports);
const sdk = api.exports;
async function market() {
  const fs = require("node:fs");
  const files = name => fs.readFileSync(path.resolve(__dirname,"../../registry", name),"utf8");
  const store = new Map();
  Object.defineProperty(globalThis,"localStorage",{configurable:true,writable:true,value:{
    getItem:k=>store.get(k)??null,setItem:(k,v)=>store.set(k,v)
  }});
  let failure="", downloads=0;
  globalThis.fetch=async (url,opts)=>{
    assert.equal(opts.credentials,"omit");
    assert.equal(opts.redirect,"error");
    const base="https://testos.zephastra.com/registry/";
    assert.ok(url.startsWith(base));
    const file=url.slice(base.length);
    if(file!=="index.json")downloads++;
    if(failure==="offline")throw Error("offline");
    const data=files(file==="index.json"?(failure==="old"?"releases/1.json":"releases/2.json"):file);
    return Response.json(failure==="big"?"a".repeat(40000):
      JSON.parse(failure==="changed"?data.replace('"sequence":2','"sequence":99'):
        failure==="package"?data.replace("Browser Toolkit","Wrong name"):data));
  };
  const release = await sdk.refreshMarket();
  const browser = release.bundles.find(p=>p.manifest.id==="testos.browser");
  const slots=sdk.update([],browser,"install");
  assert.equal((await sdk.readSlots(JSON.stringify(slots)))[0].current.sha256,browser.sha256);
  for(failure of ["offline","old","big","changed"]){
    await assert.rejects(sdk.refreshMarket(),undefined,failure);
    assert.deepEqual(await sdk.loadMarket(),release);
  }
  store.set("testos.market.1",JSON.stringify(release).replace("Browser Toolkit","Corrupt"));
  assert.equal(await sdk.loadMarket(),undefined);
  failure="package";
  const corrupt=store.get("testos.market.1");
  await assert.rejects(sdk.refreshMarket());
  assert.equal(store.get("testos.market.1"),corrupt);
  failure="old";
  await assert.rejects(sdk.refreshMarket(),/Stale index/);
  failure="";
  downloads=0;
  assert.deepEqual(await sdk.refreshMarket(),release);
  assert.equal(downloads,1);
  assert.deepEqual(await sdk.loadMarket(),release);
  store.set("testos.market.1",JSON.stringify({...release,index:{...release.index,sequence:99}}));
  await assert.rejects(sdk.refreshMarket());
  assert.equal(await sdk.loadMarket(),undefined);
  assert.equal((await sdk.readSlots(JSON.stringify(slots)))[0].current.sha256,browser.sha256);
  console.log("Registry cache, interrupted refresh, stale index and damaged packages OK");
}
async function check() {
  await market();
  let count = 0;
  for (const p of sdk.official) {
    const bundle = await sdk.pack(p);
    await sdk.checked(bundle);
    await assert.rejects(sdk.checked(bundle, true));
    for (const recipe of p.recipes) {
      const plan = sdk.compile(
        { bundle, recipe },
        { users: 1, seconds: 5, p95: 500, errors: 0, contains: "" },
      );
      count++;
      assert.equal(plan.at(-1).kind, "report");
      assert(plan.every((n) => !n.url && !n.ref && !n.inputs && !n.sample));
      const steps = sdk.executionPlan(plan);
      recipe.steps.forEach((s, i) => {
        assert(steps[i].origin.endsWith(bundle.sha256));
        if (s.input) assert(sdk.accepts(steps[i], s.input));
      });
    }
  }
  assert.equal(count, 17);
  const quality = sdk.official.find(m=>m.id==="testos.quality");
  assert.equal(sdk.marketEntries([{manifest:quality}]).length,1);
  assert.equal(sdk.marketEntries([{manifest:sdk.official[0]}]).length,2);
  for (const id of ["release-smoke", "interaction-audit"]) {
    const manifest = require(`../../examples/extensions/${id}.json`);
    const local = await sdk.pack(manifest);
    await sdk.checked(local, true);
    const slots = await sdk.readSlots(JSON.stringify(sdk.update([], local, "install")));
    assert.equal(slots[0].current.sha256, local.sha256);
    for (const recipe of local.manifest.recipes) {
      const plan = sdk.compile(
        { bundle: slots[0].current, recipe },
        { users: 1, seconds: 5, p95: 500, errors: 0, contains: "" },
      );
      assert.equal(plan.at(-1).kind, "report");
      assert(plan.every((n) => !n.url && !n.ref && !n.inputs && !n.sample));
      const steps = sdk.executionPlan(plan);
      recipe.steps.forEach((s, i) => {
        assert(steps[i].origin.endsWith(local.sha256));
        if (s.input) assert(sdk.accepts(steps[i], s.input));
      });
    }
    assert.deepEqual(sdk.update(slots, local, "remove", local.sha256), []);
  }
  console.log("Local release and interaction extensions installed, compiled and removed");
  const input = { ...sdk.official[0], id: "local.alpha" };
  const v1 = await sdk.pack(input),
    v2 = await sdk.pack({ ...input, version: "1.1.0" });
  for (const bad of [
    { sdk: 2 },
    { id: "local../bad" },
    { version: "-2" },
    { script: "x" },
    { recipes: [] },
    { recipes: [input.recipes[0], input.recipes[0]] },
    ...[
      [{ op: "browser", url: "http://example.com" }],
      [{ op: "measure", field: "loaded" }],
      [{ op: "browser" }, { op: "measure", field: "secret" }],
      [{ op: "get", input: "samples" }],
      [{ op: "assert", minimum: 0 }],
      [{ op: "shell" }],
      [{ op: "source", permissions: ["run"] }],
    ].map((steps) => ({ recipes: [{ name: "Bad", id: "bad", steps }] })),
  ])
    assert.throws(() => sdk.validate({ ...input, ...bad }));
  await assert.rejects(sdk.checked({ ...v2, sha256: v1.sha256 }));
  let slots = sdk.update([], v1, "install");
  assert.throws(() => sdk.update(slots, v1, "install", v1.sha256));
  assert.throws(() => sdk.update(slots, v2, "install", "stale"));
  slots = sdk.update(slots, v2, "install", v1.sha256);
  slots = await sdk.readSlots(JSON.stringify(slots));
  slots = sdk.update(slots, v2, "rollback", v2.sha256);
  assert.equal(slots[0].current.sha256, v1.sha256);
  assert.equal(sdk.update(slots, v1, "toggle", v1.sha256)[0].enabled, false);
  assert.deepEqual(sdk.update(slots, v1, "remove", v1.sha256), []);
  const hash = "0".repeat(64),
    proof = {
      state: "done",
      id: "ui-run",
      hash,
      output: {
        type: "ui.v1",
        registered: 1,
        loaded: 1,
        verified: 3,
        gaps: 0,
        failed: 0,
        findings: 1,
        expected: 3,
        sample: false,
        images: [{ key: "1", sha256: hash }],
      },
    };
  const m = sdk.extractMetric(proof, "verified");
  assert.equal(m.measurement.value, 3);
  assert.equal(m.verdict, undefined);
  for (const change of [
    { gaps: 1 },
    { loaded: 0 },
    { verified: -1 },
    { images: [] },
    { sample: true },
    { type: "unknown" },
  ]) {
    assert.equal(
      sdk.extractMetric(
        { ...proof, output: { ...proof.output, ...change } },
        "verified",
      ).state,
      "review",
    );
  }
  assert.equal(sdk.extractMetric(undefined, "verified").state, "review");
  assert.throws(() => sdk.executionPlan(sdk.chain(["suite", "metric"])));
  assert.throws(() => sdk.executionPlan(sdk.chain(["metric"])));
  const plan = sdk.chain(["ui", "metric"]);
  const record = {
    id: "demo",
    time: new Date().toISOString(),
    plan,
    items: { [plan[0].id]: proof, [plan[1].id]: m },
    labels: Object.fromEntries(plan.map((n) => [n.id, n.kind])),
  };
  global.localStorage = {
    getItem: (key) =>
      key.endsWith(".proofs") ? JSON.stringify([record]) : null,
  };
  assert.equal(sdk.collect("web", { assigned: {} }).rows.length, 1);
  const origin = "local.alpha@1.0.0/demo#" + hash;
  const trace = (time, value, project = "p", summary = "same") => ({
    scope: "fixture",
    project,
    task: "A",
    time,
    run: {
      summary,
      labels: { x: "metric" },
      plan: [{ id: "x", origin, kind: "metric", metric: "verified" }],
      items: {
        x: { state: "done", measurement: { field: "verified", value } },
      },
    },
  });
  const rows = [
    trace("1", 2),
    trace("2", 5, "other"),
    trace("3", 4, "p", "changed"),
    trace("4", 3),
  ];
  const stats = sdk.extensionUsage(rows, "p");
  assert.equal(stats.length, 1);
  assert.equal(stats[0].count, 3);
  assert.deepEqual(stats[0].deltas, ["verified 2 → 3"]);
  assert.equal(sdk.extensionUsage(rows, "").length, 0);
  assert.equal(sdk.extensionUsage(rows.slice(1), "p")[0].deltas.length, 0);
  m.measurement.value++;
  assert.equal(sdk.collect("web", { assigned: {} }).broken, 1);
  console.log(
    "Extensions OK:",
    count,
    "templates, package integrity, lifecycle, port and history controls",
  );
}
check().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
