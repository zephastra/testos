import http from "k6/http";
import { check } from "k6";
import exec from "k6/execution";
export const options = {
  scenarios: { orders: {executor:"shared-iterations", vus:4, iterations:24, maxDuration:"45s"} },
  thresholds: {checks:["rate==1"]},
};
export default function () {
  const id = exec.scenario.iterationInTest;
  const url = "http://127.0.0.1:" + __ENV.LAB_PORT + "/";
  function send(action) {
    const r = http.post(url+action+"/K-"+id, null,{redirects:0, timeout:"5s"});
    check(r, {"acknowledged": res=>res.status===200});
  }
  send("buy");
  if (id%3===0) send("cancel");
  send("deliver");
  if (id%3===1) send("cancel");
  send("deliver");
}
export function handleSummary(data) {
  return {"stats.json":JSON.stringify({
    requests:data.metrics.http_reqs.values.count,
    p95:data.metrics.http_req_duration.values["p(95)"],
    failed:data.metrics.checks.values.fails,
    iterations:data.metrics.iterations.values.count,
  })};
}
