// Vérifie que chaque phrase passée à t("…") a sa traduction anglaise dans src/en.ts,
// avec les mêmes marques {nom}. Lancé par la CI : npm run i18n:check
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

const src = new URL("../src/", import.meta.url).pathname;
const files = [];
(function walk(dir) {
  for (const e of readdirSync(dir, { withFileTypes: true })) {
    const p = join(dir, e.name);
    if (e.isDirectory()) walk(p);
    else if (/\.tsx?$/.test(e.name) && e.name !== "en.ts") files.push(p);
  }
})(src);

const en = readFileSync(join(src, "en.ts"), "utf8");
const table = new Map();
for (const m of en.matchAll(/^\s*("(?:[^"\\]|\\.)*"):\s*("(?:[^"\\]|\\.)*"),$/gm)) table.set(JSON.parse(m[1]), JSON.parse(m[2]));

const marks = (s) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort().join(",");
const problems = [];
for (const f of files) {
  for (const m of readFileSync(f, "utf8").matchAll(/\bt\(\s*("(?:[^"\\]|\\.)*")/g)) {
    const key = JSON.parse(m[1]);
    if (!table.has(key)) problems.push(`${f.slice(src.length)} : pas de traduction pour ${m[1]}`);
    else if (marks(key) !== marks(table.get(key))) problems.push(`${f.slice(src.length)} : marques différentes pour ${m[1]}`);
  }
}
if (problems.length) {
  console.error(problems.join("\n"));
  process.exit(1);
}
console.log(`${table.size} phrases traduites, aucune manquante.`);
