const path = require("node:path");
const fs = require("node:fs");
require("esbuild").buildSync({
  entryPoints: ["src/main.tsx"],
  outfile: "dist/app.js",
  bundle: true,
  minify: true,
  jsx: "automatic",
  loader: { ".svg": "dataurl" },
  tsconfigRaw: { compilerOptions: { jsx: "react-jsx" } },
  nodePaths: [path.resolve("../web/node_modules")],
  alias: { "@testos": path.resolve("../../packages"), "@": path.resolve("../web/src") },
  define: {
    "process.env.NODE_ENV": '"production"',
    __TESTOS_TEAMS__: JSON.stringify(process.env.TESTOS_TEAM_UI === "1"),
  },
});
fs.copyFileSync("index.html", "dist/index.html");
