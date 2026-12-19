// Execute the same input contract and report classification shipped in both clients.
const assert = require("node:assert/strict");
const { buildSync } = require("esbuild");
const path = require("node:path");
const bundle = buildSync({
  stdin: {
    contents: `
export * from "./inputs";
export * from "./sample-data";
export * from "./table-import";
export * from "./workflow";
export * from "./report";
`,
    resolveDir: path.resolve(__dirname, "../../packages/platform"),
  },
  bundle: true,
  write: false,
  format: "cjs",
  platform: "node",
});
const api = { exports: {} };
new Function("module", "exports", bundle.outputFiles[0].text)(api, api.exports);
const {parseTable,projectTable,requirementCandidates}=api.exports;
const opt={kind:"samples",field:1,expected:2,count:2,start:1};
const table=parseTable('Note,A,B\r\n"foo,\n""bar""",99,false\r\nx,101,TRUE\r\n','csv');
assert.deepEqual(JSON.parse(projectTable(table,opt)),[{input:99,expected:false},{input:101,expected:true}]);
assert.equal(projectTable(parseTable('path\tlabel\n/orders\tA\n/cart\tB',"tsv"),
  {...opt,kind:"dataset",field:0}),"/orders\n/cart");
assert.throws(()=>projectTable(table,{...opt,expected:1}));
assert.throws(()=>projectTable(table,{...opt,start:2}));
for(const raw of ["a,a\n1,1","a,b\n1","a\n\"foo","a\n1\n".repeat(501)])assert.throws(()=>parseTable(raw,"csv"));
for(const raw of ['[{"x":1,"x":2}]','[{"a":[]}]','[{"a":true},{"b":false}]'])assert.throws(()=>parseTable(raw,"json"));
for(const path of ["https://example.com","/../x","//x","/x?q=y","/x#f"])assert.throws(()=>
  projectTable(parseTable("path\n"+path,"csv"),{...opt,kind:"dataset",field:0,count:1}));
for(const input of ["1.5","=1","-0",""])assert.throws(()=>projectTable(
  parseTable("x,a,b\nz,0,false\nz,"+input+",true","csv"),opt));
const long=parseTable("x,a,b\n"+Array.from({length:13},(_,i)=>"x,"+i+",true").join("\n"),"csv");
assert.throws(()=>projectTable(long,{...opt,count:13}));
assert.equal(JSON.parse(projectTable(long,{...opt,start:13,count:1}))[0].input,12);
assert.deepEqual(requirementCandidates("# Header\n库存只能扣减一次。库存只能扣减一次。\nMust hide token\nThen show the result"),
  ["库存只能扣减一次。","Then show the result"]);
const {
  chain,
  parseSteps,
  executionPlan,
  planSummary,
  editInputs,
  bindInput,
  tally,
  validateInputs,
  detach,
} = api.exports;
const uuid = require("node:crypto").randomUUID;
const { readSamples, sampleKey } = api.exports;
const cases = readSamples("input,expected\r\n100,false\r\n101,true");
assert.deepEqual(readSamples(sampleKey(cases)), cases);
for (const raw of [
  "input,expected\n=1,true",
  "input,expected\n2,true\n2,false",
  '[{"input":3,"expected":true,"password":"bad"}]',
  '[{"input":0,"expected":"false"}]',
])
  assert.throws(() => readSamples(raw));
const exampleRef = {
  kind: "samples",
  version: 1,
  id: uuid(),
  code: sampleKey(cases),
};
const folderRef = {
  kind: "project",
  version: 1,
  id: uuid(),
  code: "a".repeat(64),
};
const demo = chain(["suite", "suite"]);
demo[0].inputs = [exampleRef, folderRef];
demo[1].inputs = [folderRef];
assert.equal(parseSteps(demo)[0].inputs.length, 2);
assert.throws(() => parseSteps([{ ...demo[0], kind: "ui" }]));
assert.throws(() =>
  parseSteps([
    demo[0],
    { ...demo[1], inputs: [{ ...folderRef, code: "b".repeat(64) }] },
  ]),
);
assert.throws(() =>
  parseSteps([
    { ...demo[0], inputs: [{ ...exampleRef, code: "not samples" }] },
  ]),
);
const target = { kind: "target", version: 1, id: uuid() };
const goal = {
  kind: "requirement",
  version: 1,
  id: uuid(),
  code: "REQ-23",
  description: "Order page",
};
const paths = { kind: "dataset", version: 1, id: uuid() };
const [a, b, last] = chain(["ui", "ui"]);
a.url = "http://127.0.0.1:8080/";
a.pages = ["/orders"];
const list = [a, b]
  .map((n) => bindInput(bindInput(bindInput(n, target, a), paths, a), goal, a))
  .concat(last);
assert.equal(executionPlan(list).length, 3);
const changed = editInputs(list, a.id, { url: "http://127.0.0.1:8081/" });
assert.notDeepEqual(planSummary(list), planSummary(changed));
assert.equal(list[1].pages[0], "/orders");
for (const n of changed.slice(0, 2)) {
  assert.equal(n.url, "http://127.0.0.1:8081/");
  assert.equal(n.inputs.find((r) => r.kind === "target").version, 2);
  assert.equal(n.pages, undefined);
  assert.ok(!n.inputs.some((r) => r.kind === "dataset"));
}
assert.equal(detach(list[0], "target").url, a.url);
for (const patch of [
  { url: "http://127.0.0.1:9999/" },
  { url: "http://host/path" },
  { url: "http://127.0.0.1/?q=a" },
  { pages: ["/different"] },
  { sample: true },
  { inputs: [{ ...goal, description: "token: abc" }] },
  { inputs: [{ ...goal, key: "secret" }] },
  { inputs: [{ ...goal, kind: "criterion" }] },
  { inputs: [{ ...goal, version: 0 }] },
  { inputs: [goal, goal] },
]) {
  assert.throws(() => parseSteps([{ ...list[0], ...patch }, ...list.slice(1)]));
}
assert.throws(() => validateInputs({ ...last, inputs: [target] }, new Map()));
assert.deepEqual(
  tally(
    [
      "PASS",
      "NOT_RUN",
      "SKIPPED",
      "FAIL",
      "BLOCK",
      "INCONCLUSIVE",
      "done",
      "NOT_ASSESSED",
    ].map((status) => ({ status })),
  ),
  { pass: 1, fail: 2, skip: 2, unknown: 3 },
);
console.log(
  "Shared inputs, source mismatch, unsupported kinds, stale scope, secrets and report categories OK",
);
