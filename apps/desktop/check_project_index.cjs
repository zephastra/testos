// Exercise the production project index in memory, without a WebView or user state.
const assert = require("node:assert/strict");
const path = require("node:path");
const { buildSync } = require("esbuild");
const out = buildSync({
  entryPoints: [path.resolve(__dirname, "../../packages/platform/projects.ts")],
  bundle: true, write: false, format: "cjs", platform: "node"
});
const lib = { exports: {} };
const storage = new Map();
const local = {
  get length() { return storage.size; },
  key: i => [...storage.keys()][i],
  getItem: k => storage.get(k) || null
};
require("node:vm").runInNewContext(out.outputFiles[0].text, {
  module: lib, exports: lib.exports, localStorage: local, URL
});
const { collect, blank, findings, targetValue, summaryOf, ref } = lib.exports;
const scope = "desktop:first";
const book = blank();
const failure = {
  id:"first", taskId:"task", suiteId:"pinned", time:"2026-12-18T00:00:00Z",
  summary:"original", digest:"a".repeat(64), labels:{a:"suite"},
  items:{a:{state:"review",note:"BLOCK",detail:"private",id:"C:/private"}}
};
storage.set(scope+".proofs", JSON.stringify([failure]));
storage.set("desktop:second.proofs", JSON.stringify([{...failure,id:"second"}]));
storage.set("other.proofs", JSON.stringify([{...failure,id:"other"}]));
book.assigned[ref(scope,failure)] = "ERP";
const rows = collect(scope,book).rows;
assert.equal(rows.length,2);
const first=rows.find(r=>r.project==="ERP");
assert.equal(first.id,"first");
assert.equal(rows.find(r=>r.id==="second").project,"");
const summary = summaryOf(first,first.project);
assert.equal(summary.state,"blocked");
assert.equal(JSON.stringify(summary).includes("private"),false);
const issue=findings([first],book)[0];
const done={...failure,id:"again",time:"2026-12-18T01:00:00Z",retestOf:"first",
  items:{a:{state:"done",business:"PASS",id:"input",hash:"sha"}}};
const replay={...first,id:done.id,time:done.time,run:done};
assert.equal(findings([replay,first],book)[0].verified,undefined);
book.reviewed[issue.id]={run:"again",note:"reviewed"};
assert.equal(findings([replay,first],book)[0].verified,replay);
for(const change of [{debug:"a"},{retestOf:"other"},{summary:"new"},{suiteId:"changed"},
    {items:{a:{state:"done",business:"PASS"}}},{owner:{targets:[{environment:"prod"}]}}]) {
  const candidate={...replay,run:{...done,...change}};
  assert.equal(findings([candidate,first],book)[0].verified,undefined);
}
const again={...first,id:"third",time:"2026-12-18T02:00:00Z"};
const reopened=findings([again,replay,first],book)[0];
assert.equal(reopened.verified,undefined);
assert.equal(reopened.events.length,2);
for(const address of ["https://user:pw@host/","https://example.org/?token=x","file:///path"])
  assert.equal(targetValue("web",address),"");
const {directRows,inspectResults,compareRuns}=lib.exports;
assert.equal(directRows([first],[{source:"desktop",id:"C:/private"},{source:"desktop",id:"other"}]).length,1);
assert.equal(directRows([first],[{source:"ai",id:"C:/private"}]).length,1);
assert.equal(inspectResults(first).fail,1);
assert.equal(inspectResults(replay).pass,1);
const incomplete={...first,run:{...failure,items:{},labels:{a:"suite",b:"report"}}};
assert.equal(inspectResults(incomplete).unknown,1);
assert.equal(inspectResults(incomplete).pass,0);
assert.equal(compareRuns(first,replay),true);
assert.equal(compareRuns(first,{...replay,project:"other"}),false);
assert.equal(compareRuns(first,{...replay,run:{...done,summary:"changed"}}),false);
console.log("Scope, ownership, evidence, retest, review, recurrence and metadata boundaries OK");
