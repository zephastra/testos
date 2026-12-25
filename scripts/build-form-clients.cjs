// Only bundle the repository's synthetic clients with the operator's local framework copies.
const path = require("node:path");
const fs = require("node:fs");
const esbuild = require("../apps/desktop/node_modules/esbuild");
const vue = path.resolve(process.argv[3]);
const modules = path.resolve(__dirname, "../apps/web/node_modules");
const dest = path.resolve(process.argv[2]);
fs.mkdirSync(dest);
const versions = {
  react: require(path.join(modules, "react/package.json")).version,
  reactDom: require(path.join(modules, "react-dom/package.json")).version,
  vue: require(path.join(vue, "package.json")).version,
  esbuild: esbuild.version,
};
for (const [name, entry] of [["react", "react.jsx"], ["vue", "vue.js"]]) {
  for (const fault of ["wrong", "repeat", "stale", "fixed"]) {
    esbuild.buildSync({
      entryPoints: [path.resolve(__dirname, "../testing/form_example", entry)],
      nodePaths: [modules],
      alias: { vue: path.join(vue, "dist/vue.runtime.esm.js") },
      bundle: true, minify: true, platform: "browser", charset: "ascii",
      define: { FAULT: JSON.stringify(fault), "process.env.NODE_ENV": '"production"' },
      outfile: path.join(dest, name + "-" + fault + ".js"),
    });
  }
}
fs.writeFileSync(path.join(dest, "versions.json"), JSON.stringify(versions, null, 2));
console.log(versions);
