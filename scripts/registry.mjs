import { readFileSync, writeFileSync, mkdirSync, existsSync } from "node:fs";
import { createPrivateKey, sign } from "node:crypto";
import {
  catalogChanges,
  pack,
  ensure,
  directory,
  published,
  entry,
  signingBytes,
  packagePath,
  maxBytes,
} from "../packages/platform/extension-sdk.ts";
import { resolve, dirname } from "node:path";
import { draft, read, review } from "./registry-review.mjs";
const [command, source = "registry", dest] = process.argv.slice(2);
function put(f, value) {
  const data = JSON.stringify(value);
  ensure(Buffer.byteLength(data) <= maxBytes);
  mkdirSync(dirname(f), { recursive: true });
  writeFileSync(f, data, { flag: "wx" });
}
if (command === "audit") {
  // Verify an already downloaded public mirror. No writes or publisher key required.
  const next = await directory(read(resolve(source, "index.json")));
  const { readdirSync } = await import("node:fs");
  const releases = resolve(dest || "registry", "releases");
  const baseline = Math.max(...readdirSync(releases)
    .filter((name) => /^\d+\.json$/.test(name)).map((name) => parseInt(name)));
  const old = await directory(read(resolve(releases, baseline + ".json")));
  ensure(old.sequence === baseline);
  const changes = catalogChanges(old, next);
  for (const p of next.packages)
    await published(read(resolve(source, packagePath(p))), p);
  console.log(JSON.stringify({ sequence: next.sequence, verified: next.packages.length, changes }));
} else if (command === "draft") {
  ensure(dest, "Expected a new candidate file");
  put(dest, await draft(source));
} else if (command === "review") {
  console.log(
    JSON.stringify(await review(read(source), dest || "registry"), null, 2),
  );
} else if (command === "sign") {
  const input = read(source);
  const report = await review(input, dest);
  ensure(
    process.argv[5] === report.digest,
    "Review the current release before signing",
  );
  const { sequence, manifests } = input;
  const key = createPrivateKey({
    key: Buffer.from(readFileSync(0, "utf8").trim(), "base64"),
    type: "pkcs8",
    format: "der",
  });
  const signature = (kind, obj) =>
    sign("sha256", signingBytes(kind, obj), {
      key,
      dsaEncoding: "ieee-p1363",
    }).toString("base64");
  const packages = [];
  for (const m of manifests) {
    const b = await pack(m),
      e = entry(b);
    const file = resolve(dest, packagePath(e));
    ensure(e.id.startsWith("testos."));
    if (existsSync(file)) await published(read(file), e);
    else
      put(file, await published({ ...b, signature: signature("bundle", e) }));
    packages.push(e);
  }
  const data = { schema: 1, sequence, packages };
  const index = await directory({
    ...data,
    signature: signature("index", data),
  });
  put(resolve(dest, "releases", sequence + ".json"), index);
  console.log("Signed", sequence, packages.length);
} else {
  ensure(
    command === "build" && dest,
    "node scripts/registry.mjs build registry output [sequence]",
  );
  const { readdirSync } = await import("node:fs");
  let latest;
  const seen = new Map();
  for (const file of readdirSync(resolve(source, "releases"))
    .filter((x) => /^\d+\.json$/.test(x))
    .sort((a, b) => parseInt(a) - parseInt(b))) {
    const d = await directory(read(resolve(source, "releases", file)));
    ensure(file === d.sequence + ".json");
    for (const p of d.packages) {
      const path = packagePath(p);
      const b = await published(read(resolve(source, path)), p);
      if (!seen.has(path)) put(resolve(dest, path), b);
      ensure(!seen.has(path) || seen.get(path) === b.sha256);
      seen.set(path, b.sha256);
    }
    latest = d;
    if (String(d.sequence) === process.argv[5]) break;
  }
  ensure(
    latest && (!process.argv[5] || String(latest.sequence) === process.argv[5]),
  );
  put(resolve(dest, "index.json"), latest);
  const packs = latest.packages.map(
    (p) => read(resolve(dest, packagePath(p))).manifest,
  );
  const cards = packs
    .map((m, i) => {
      const p = latest.packages[i];
      const labels = {
        browser: "浏览器",
        source: "源码",
        get: "读取接口",
        load: "负载测试",
        replay: "回放",
        assert: "断言",
        measure: "测量",
      };
      const inputs = {
        requirement: "测试需求",
        samples: "样本",
        dataset: "数据集",
        target: "目标",
      };
      const recipes = m.recipes
        .map((r) => {
          const steps = r.steps
            .map((s) => labels[s.op] + (s.input ? " · " + inputs[s.input] : ""))
            .join(" → ");
          return `<li>${r.name}<br><small>${steps}</small></li>`;
        })
        .join("");
      const load = m.recipes.some((r) => r.steps.some((s) => s.op === "load"));
      return `<article><header><h2>${m.name}</h2><code>v${m.version} · SDK ${m.sdk}</code></header><ul>${recipes}</ul>${load ? "<p>含负载测试，执行前请核对授权、目标和上限。</p>" : ""}<details><summary>核对签名包</summary><a href="${packagePath(p)}">${p.id}</a><br>SHA-256 <code>${p.sha256}</code></details></article>`;
    })
    .join("");
  writeFileSync(
    resolve(dest, "index.html"),
    `<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>扩展目录 · TestOS</title><style>
*{box-sizing:border-box}body{margin:auto;max-width:1050px;padding:clamp(20px,6vw,64px);background:#0c1019;color:#ebefff;font:15px/1.7 system-ui,sans-serif}
header{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}a,code{color:#a9b7ff;text-decoration:none}a:hover{text-decoration:underline}b{color:#60e3ca}
h1{margin:52px 0 6px;font-size:34px}p,li{color:#afbed6}main{margin:32px 0;display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,350px),1fr));gap:16px}article{padding:22px;background:#151c2b;border-radius:14px;border:1px solid #2a354d;overflow-wrap:anywhere}h2{font-size:18px;margin:0}ul{margin:16px 0 0;padding-left:20px}li::marker{color:#61dac7}
</style><header><a href="/">TestOS ↗</a><b>官方签名目录 · #${latest.sequence}</b></header>
<h1>扩展市场</h1><p>${packs.length} 个扩展包 · ${packs.reduce((n, p) => n + p.recipes.length, 0)} 个工作流模板</p>
<p>在支持在线市场的 TestOS 客户端打开「扩展中心」，点击「刷新市场」，选择扩展并查看详情，确认安装后即可使用模板。</p>
<main>${cards}</main><a href="index.json">查看签名清单 ↗</a></html>`,
    { flag: "wx" },
  );
  console.log(
    "Verified",
    latest.sequence,
    latest.packages.length,
    "packages,",
    seen.size,
    "versions",
  );
}
