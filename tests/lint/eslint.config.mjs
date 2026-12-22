// ESLint for web/js. Run from the repo root:
//   eslint -c tests/lint/eslint.config.mjs web/js
// The page loads one plain script per tab, and they share their top-level names (vms.js's openAdd is used by
// pve.js, for example). So each script is allowed the browser's own names plus the top-level names of the
// other scripts, read from them each run: a name nobody defines, or one defined in two scripts, is reported.
// No packages beyond eslint itself (espree comes with it): the browser's names are in browser-globals.json,
// taken from Chrome, and the rules are listed here.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";
// espree, from wherever this eslint was installed (an import here would look beside this file instead)
const espree = createRequire(fs.realpathSync(process.argv[1]))("espree");

const here = path.dirname(fileURLToPath(import.meta.url));
const jsDir = path.join(here, "..", "..", "web", "js");
const browser = JSON.parse(fs.readFileSync(path.join(here, "browser-globals.json"), "utf8"));

// each script's own top-level names
const own = {};
for (const f of fs.readdirSync(jsDir).filter(f => f.endsWith(".js"))) {
  const ast = espree.parse(fs.readFileSync(path.join(jsDir, f), "utf8"), { ecmaVersion: "latest", sourceType: "script" });
  const names = new Map();         // name -> "writable" (a shared let/var other scripts may update) or "readonly"
  for (const n of ast.body) {
    if ((n.type === "FunctionDeclaration" || n.type === "ClassDeclaration") && n.id) names.set(n.id.name, "readonly");
    if (n.type === "VariableDeclaration")
      for (const d of n.declarations) if (d.id.type === "Identifier") names.set(d.id.name, n.kind === "const" ? "readonly" : "writable");
  }
  own[f] = names;
}
const readonly = names => Object.fromEntries(names.map(n => [n, "readonly"]));

const rules = {
  "no-undef": "error",
  "no-unused-vars": ["error", { vars: "local", args: "none", caughtErrors: "none", ignoreRestSiblings: true }],
  "no-redeclare": ["error", { builtinGlobals: true }],
  "no-dupe-keys": "error",
  "no-duplicate-case": "error",
  "no-dupe-else-if": "error",
  "no-unreachable": "error",
  "no-constant-condition": ["error", { checkLoops: false }],
  "no-self-assign": "error",
  "no-self-compare": "error",
  "use-isnan": "error",
  "valid-typeof": "error",
  "no-func-assign": "error",
  "no-const-assign": "error",
  "no-class-assign": "error",
  "no-unsafe-negation": "error",
  "no-unsafe-finally": "error",
  "no-unsafe-optional-chaining": "error",
  "no-sparse-arrays": "error",
  "no-empty": ["error", { allowEmptyCatch: true }],
  "no-fallthrough": "error",
  "no-cond-assign": ["error", "except-parens"],
  "no-shadow-restricted-names": "error",
  "getter-return": "error",
  "no-loss-of-precision": "error",
  "no-compare-neg-zero": "error",
  "no-irregular-whitespace": "error",
  "no-global-assign": "error",
  "no-delete-var": "error",
  "no-octal": "error",
  "no-with": "error",
  "no-useless-backreference": "error",
  "no-invalid-regexp": "error",
  "no-control-regex": "error",
  "no-empty-character-class": "error",
  "no-misleading-character-class": "error",
  "no-async-promise-executor": "error",
  "no-setter-return": "error",
  "no-unused-labels": "error",
  "no-unused-private-class-members": "error",
};

export default Object.keys(own).map(f => ({
  files: [`web/js/${f}`],
  languageOptions: {
    ecmaVersion: "latest",
    sourceType: "script",
    globals: {
      ...readonly(browser),
      ...Object.fromEntries(Object.entries(own).filter(([g]) => g !== f).flatMap(([, m]) => [...m])),
    },
  },
  linterOptions: { reportUnusedDisableDirectives: "error" },
  rules,
}));
