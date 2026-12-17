// Run from the repository root after installing the Web dependencies.
const ts = require("../apps/web/node_modules/typescript");
const fs = require("node:fs");
const path = require("node:path");
function sources(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const file = path.join(dir, entry.name);
    return entry.isDirectory()
      ? sources(file)
      : /\.tsx?$/.test(file)
        ? [file]
        : [];
  });
}
function scan(dir) {
  const files = sources(dir);
  const trees = new Map(),
    classes = new Set(),
    imports = new Set();
  for (const file of files) {
    const src = fs.readFileSync(file, "utf8");
    const ast = ts.createSourceFile(file, src, ts.ScriptTarget.Latest, true);
    function visit(node) {
      if (ts.isJsxElement(node)) {
        const key = node.getText(ast).replace(/\s+/g, " ");
        if (key.length >= 120) trees.set(key, file);
      }
      if (
        ts.isJsxAttribute(node) &&
        node.name.getText(ast) === "className" &&
        node.initializer &&
        ts.isStringLiteral(node.initializer)
      )
        node.initializer.text.split(/\s+/).forEach((name) => classes.add(name));
      if (
        ts.isImportDeclaration(node) &&
        node.moduleSpecifier.text.startsWith("@testos/features/")
      ) {
        const bindings = node.importClause?.namedBindings;
        if (bindings && ts.isNamedImports(bindings))
          for (const item of bindings.elements) {
            const used = new RegExp("<" + item.name.text + "[\\s/<>]").test(
              src,
            );
            if (used) imports.add(item.propertyName?.text ?? item.name.text);
          }
      }
      ts.forEachChild(node, visit);
    }
    visit(ast);
  }
  return { files, trees, classes, imports };
}
const web = scan("apps/web/src"),
  desktop = scan("apps/desktop/src");
const common = (a, b) => [...a].filter((k) => b.has(k)).sort();
const duplicates = common(web.trees.keys(), desktop.trees);
const components = common(web.imports, desktop.imports);
console.log("Files", web.files.length, desktop.files.length);
console.log("Common controls", components.join(", "));
console.log(
  "Shared class names in adapters",
  common(web.classes, desktop.classes).join(", "),
);
console.log("Identical JSX blocks >=120 characters", duplicates.length);
for (const key of duplicates)
  console.log(web.trees.get(key), desktop.trees.get(key), key.slice(0, 80));
const expected =
  "Shell Launcher Home IntentComposer AppTile FirstTask HomeItem Resources Tasks Workbench Checks Diagnosis RunReport Evidence Projects Assets History DriverCenter DriverDialog ModelConsole".split(
    " ",
  );
for (const name of expected)
  if (!components.includes(name)) {
    console.error("Missing common renderer", name);
    process.exitCode = 1;
  }
