// Execute the same input contract and report classification shipped in both clients.
const assert = require("node:assert/strict");
const { buildSync } = require("esbuild");
const path = require("node:path");
const bundle = buildSync({
  stdin: {
    contents: `
export * from "./inputs";
export * from "./agent-plan";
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
{
  const check = {path:"/orders",kind:"button",ordinal:0,test_id:"button-0",digest:"a".repeat(64),
    repeat:2,expect:"disabled",cents:100002};
  const plan = (list) => api.exports.parseSteps([{kind:"ui",id:"a".repeat(36),after:[],x:0,y:0,
    url:"http://127.0.0.1/",pages:["/orders"],ref:"",dark:false,mobile:false,sample:false,
    actions:list.map(t=>JSON.stringify(t))}]);
  assert.deepEqual(plan([check])[0].actions,[JSON.stringify(check)]);
  for(const patch of [{kind:"password"},{path:"/other"},{ordinal:1},{repeat:6},{script:"no"},
    {digest:"invalid"},{expect:"restore"},{cents:0}]) assert.throws(()=>plan([{...check,...patch}]));
  assert.throws(()=>plan([check,check]));
  const watch={slot:1,digest:"b".repeat(64),relation:"delta",value:"-2"};
  const observed={...check,cents:undefined,watch};
  assert.equal(plan([observed])[0].actions.length,1);
  for(const patch of [{slot:-1},{value:"0"},{value:"text"},{selector:"*"}])
    assert.throws(()=>plan([{...observed,watch:{...watch,...patch}}]));
}
const opt={kind:"samples",field:1,expected:2,count:2,start:1};
assert.deepEqual(JSON.parse(projectTable(parseTable("x,a,b\nz,3,12\nz,4,16","csv"),opt)),
  [{input:3,expected:12},{input:4,expected:16}]);
assert.throws(()=>api.exports.readSamples("input,expected\n1,0\n2,true"));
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

{
  const {graphContext,applyProposal,chain,localAttachment,proofSummary} = api.exports;
  const plan = chain(["ui","suite"]);
  plan[0].mobile = true;
  plan[0].alias = "Private label";
  plan[0].url = "http://127.0.0.1:5000/hidden";
  const old = JSON.stringify(plan);
  const anonymous = graphContext(plan);
  assert.deepEqual(anonymous, {steps:["ui","suite"],nodes:[{after:[],mobile:true,dark:false},{after:[0]}]});
  const revised = applyProposal(plan, {steps:["ui","suite","regression"],nodes:[
    {after:[],dark:true},{after:[0]},{after:[0,1]}]});
  assert.equal(JSON.stringify(plan),old);
  assert.equal(revised[0].url,plan[0].url);
  assert.equal(revised[0].alias,plan[0].alias);
  assert.equal(revised[0].mobile && revised[0].dark,true);
  assert.deepEqual(revised[2].after,plan.slice(0,2).map(n=>n.id));
  assert.throws(()=>applyProposal(plan,{steps:["ui"]}));
  for(const nodes of [[{after:[]},{after:[]}],[{after:[1]},{after:[0]}],
      [{after:[],ref:"x"},{after:[0]}],[{after:[],mobile:false},{after:[0]}],
      [{after:[]},{after:[0,0]}],[{after:[]},{after:[0],mobile:true}]])
    assert.throws(()=>applyProposal(plan,{steps:anonymous.steps,nodes}));
  assert.throws(()=>graphContext(chain(["ui","assertion"])));
  assert.equal(localAttachment("input,expected\n1,true")[0].count,1);
  assert.deepEqual(localAttachment("input,expected\n1,true\n1,false"),[]);
  assert.deepEqual(localAttachment("Must pass\ntoken=must hide").map(v=>v.value),["Must pass"]);
  assert.equal(proofSummary(undefined),"NOT_RUN");
  assert.equal(proofSummary({state:"review",note:"hidden",detail:"hidden",id:"private",
    verdict:"INCONCLUSIVE", output:{verified:2,expected:5,failed:1,gaps:2,findings:0,images:[]}}),
    "review · INCONCLUSIVE · verified=2/5 failed=1 gaps=2 findings=0 images=0");
  console.log("Anonymous plan edits, evidence and local attachment checks OK");
}

{
  const {discoveryScope, changedSteps, assessUI, extractMetric, nextCheck, executionPlan} = api.exports;
  const plan = chain(["ui","suite","assertion"]);
  const [ui, suite, check, report] = plan;
  ui.url = "http://127.0.0.1:8081/";
  ui.sample = false;
  suite.after = [];
  check.after = [ui.id];
  report.after = [suite.id, check.id];
  const stored = executionPlan(plan);
  const changed = patch => plan.map(n => n.id === ui.id ? {...n, ...patch} : n);
  assert.equal(changedSteps(stored, changed({alias:"Page", x:99})).size, 0);
  assert.deepEqual(changedSteps(stored, changed({mobile:!ui.mobile})), new Set([ui.id,check.id,report.id]));
  assert.deepEqual(changedSteps(stored, plan, true), new Set([suite.id,report.id]));
  for (const patch of [{pages:["/next"]},{resources:"/style.css"},{url:"https://other.invalid/"}])
    assert.notEqual(discoveryScope(ui), discoveryScope({...ui,...patch}));
  assert.throws(() => executionPlan(chain(["suite","assertion"])), /UI/);
  const hash = "a".repeat(64);
  const output = {type:"ui.v1",sample:false,registered:1,loaded:1,verified:1,expected:1,
    failed:0,findings:0,gaps:0,images:[{key:"page",sha256:hash}]};
  const proof = {state:"done",id:"source",hash,output};
  assert.equal(assessUI(proof,1).verdict,"PASS");
  assert.equal(extractMetric(proof,"loaded").measurement.value,1);
  for (const patch of [{sample:undefined},{sample:true},{expected:2},{images:[null]},
      {images:undefined},{gaps:1},{loaded:0}]) {
    const broken = {...proof,output:{...output,...patch}};
    assert.equal(assessUI(broken,1).verdict,"INCONCLUSIVE");
    assert.equal(extractMetric(broken,"loaded").measurement,undefined);
  }
  assert.match(nextCheck({...proof,business:"BLOCK"}),/复测/);
  assert.equal(nextCheck(proof),"");
  console.log("Discovery scope, dependency impact, evidence completeness and retest guidance OK");
}

{
  const {chain, parseSteps, planSummary, graphContext, proofSummary, applyProposal}=api.exports;
  const plan=chain(["performance"]);
  const step=plan[0];
  step.url="http://127.0.0.1:8787/probe";
  step.quick={users:2,seconds:15,p95:500,errors:1,contains:"ok"};
  assert.deepEqual(parseSteps(plan)[0].quick, step.quick);
  const legacy=planSummary(plan);
  step.quick={...step.quick,profile:"soak",segments:3,p95:0,errors:0};
  assert.deepEqual(parseSteps(plan)[0].quick,step.quick);
  assert.notDeepEqual(planSummary(plan),legacy);
  assert(!JSON.stringify(graphContext(plan)).includes("probe"));
  for(const patch of [{profile:"unknown"},{segments:5},{profile:"steady"},{errors:2}]){
    assert.throws(()=>parseSteps([{...step,quick:{...step.quick,...patch}}]));
  }
  const joint=chain(["verification"]);
  Object.assign(joint[0],{url:"http://127.0.0.1:8787",ref:"a".repeat(64)});
  assert.equal(parseSteps(joint)[0].ref,joint[0].ref);
  assert.throws(()=>graphContext(joint));
  assert.throws(()=>applyProposal([], {steps:["verification"]}));
  assert.throws(()=>parseSteps([{...joint[0],ref:"bad"}]));
  assert.throws(()=>parseSteps([{...joint[0],sample:true}]));
  const facts=proofSummary({state:"review",detail:"private",professional:{kind:"load",plan:"private",measuredOnly:true}});
  assert(facts.includes("latency=observation") && !facts.includes("private"));
  console.log("Legacy and segmented profiles, pinned plans and Agent context OK");
}

{
  const ui={kind:"ui",id:"b".repeat(36),after:[],x:0,y:0,url:"http://127.0.0.1/",
    ref:"",dark:false,mobile:false,sample:false,explore:"state-v1",
    pages:Array.from({length:100},(_,i)=>"/page"+i)};
  const draw=patch=>api.exports.parseSteps([{...ui,...patch}])[0];
  const checks=ui.pages.map(path=>JSON.stringify({kind:"tab",test_id:"tab-1",path,ordinal:1,
    expect:"restore",repeat:1,digest:"e".repeat(64)}));
  assert.equal(draw({actions:checks}).actions.length,100);
  assert.equal(draw({}).explore,"state-v1");
  for(const changes of [{explore:undefined},{sample:true},{dark:true},{explore:"all"},
    {actions:[checks[0].replace("restore","change")]},
    {pages:["/page0"],explore:undefined,actions:checks.slice(0,1)}]){
    assert.throws(()=>draw(changes));
  }
}
