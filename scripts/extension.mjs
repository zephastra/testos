// Node 22.18+ can load the exact same dependency-free typescript contract as the UI.
import { readFileSync, statSync, writeFileSync } from "node:fs";
import {
  pack,
  verify,
  ensure,
  maxBytes,
} from "../packages/platform/extension-sdk.ts";
const [, , command, path, out] = process.argv;
try {
  ensure(
    path &&
      ["check", "pack", "verify"].includes(command) &&
      (command === "pack" ? !!out : !out),
    "Usage: node scripts/extension.mjs check manifest.json | pack manifest.json package.json | verify package.json",
  );
  ensure(statSync(path).size <= maxBytes, "32 KiB maximum");
  const data = JSON.parse(readFileSync(path, "utf8").replace(/^\uFEFF/, ""));
  const bundle = await (command === "verify" ? verify(data) : pack(data));
  ensure(bundle.manifest.id.startsWith("local."), "Reserved ID");
  if (command === "pack")
    writeFileSync(out, JSON.stringify(bundle), { flag: "wx" });
  console.log(
    bundle.manifest.id + "@" + bundle.manifest.version,
    bundle.sha256,
  );
  for (const recipe of bundle.manifest.recipes)
    console.log(
      recipe.id,
      recipe.steps
        .map(
          (p) =>
            p.op +
            (p.input ? " [" + p.input + "]" : "") +
            (p.field ? "." + p.field : ""),
        )
        .join(" -> "),
      "-> report",
    );
} catch (e) {
  console.error(e.message);
  process.exitCode = 1;
}
