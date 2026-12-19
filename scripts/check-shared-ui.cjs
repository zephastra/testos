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
      if (
        ts.isCallExpression(node) &&
        /^(?:(?:window|globalThis)\.)?(?:alert|prompt|confirm)$/.test(node.expression.getText(ast))
      ) {
        const line = ast.getLineAndCharacterOfPosition(node.getStart(ast)).line + 1;
        throw new Error(`${file}:${line} Use @testos/ui/decision for themed dialogs`);
      }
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
// Include the shared drawer when the adapter imports the complete center.
const center = ts.createSourceFile("driver-center.tsx", fs.readFileSync("packages/features/driver-center.tsx","utf8"), ts.ScriptTarget.Latest, true);
const usesDrawer = center.statements.some(s => ts.isImportDeclaration(s) &&
  s.moduleSpecifier.text === "./driver-dialog") && /<DriverDialog\s/.test(center.text);
const web = scan("apps/web/src"),
  desktop = scan("apps/desktop/src");
scan("packages/features");
scan("packages/ui");
const surface = fs.readFileSync("packages/features/project-space.tsx","utf8");
const workbench = fs.readFileSync("packages/features/workbench.tsx","utf8");
for (const app of [web, desktop]) {
  // Checks now lives inside Evidence so both adapters get identical selection behavior.
  if (app.imports.has("Evidence") && /export function Evidence\([\s\S]*?<Checks\s/.test(workbench)) app.imports.add("Checks");
  if (app.imports.has("RunReport") && /export function RunReport\([\s\S]*?<Dossier\s/.test(workbench)) app.imports.add("Dossier");
  if (app.imports.has("ProjectSurface") && surface.includes('from "./portfolio"') && /<Portfolio\s/.test(surface)) app.imports.add("Portfolio");
  if (app.imports.has("DriverCenter") && usesDrawer) app.imports.add("DriverDialog");
}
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
  "Shell Launcher Home IntentComposer AppTile FirstTask HomeItem Resources Tasks Workbench Checks Diagnosis RunReport Dossier Evidence Projects Assets ProjectSurface Portfolio DriverCenter ExtensionCenter DriverDialog ModelConsole".split(
    " ",
  );
for (const name of expected)
  if (!components.includes(name)) {
    console.error("Missing common renderer", name);
    process.exitCode = 1;
  }
