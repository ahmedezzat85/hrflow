// Fails when the normal build (dist/) holds the test-only page of tests/ui/page/ or any reference to it (SIGN-3c).
// Run after npm run build; the test page is built only with SUPPORT_UI_TEST_PAGE=1, into dist-ui-test/.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const DIST = fileURLToPath(new URL("../dist", import.meta.url));
const MARKS = ["ui-test", "uiTest", "tests/ui", "Test page", "FormPage", "PickerPage"];

function files(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? files(path) : [path];
  });
}

const all = files(DIST);
const problems = [];
const html = all.map((f) => relative(DIST, f)).filter((f) => f.endsWith(".html")).sort();
if (JSON.stringify(html) !== JSON.stringify(["contracts.html", "desk.html"])) {
  problems.push(`pages in dist/: ${html.join(", ")} (only contracts.html and desk.html belong there)`);
}
for (const file of all) {
  const text = readFileSync(file, "latin1");
  for (const mark of MARKS) if (text.includes(mark)) problems.push(`${relative(DIST, file)} mentions "${mark}"`);
}
if (problems.length) {
  console.error(`The normal build holds the test-only page:\n- ${problems.join("\n- ")}`);
  process.exit(1);
}
console.log(`dist/ has only contracts.html and desk.html, and no reference to the test-only page (${all.length} files).`);
