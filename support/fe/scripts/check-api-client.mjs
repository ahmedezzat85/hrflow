// Fails when the generated API client no longer matches the Support backend:
// 1. openapi.json must equal the schema the backend builds now (python -m tools.export_openapi);
// 2. src/api/schema.d.ts must equal what openapi-typescript makes from openapi.json.
// Fix: npm run api:schema && npm run api:generate, then commit both files.
// The backend step needs Python with support/be's packages; PYTHON picks the interpreter (default: python).
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const here = fileURLToPath(new URL("..", import.meta.url));
const backend = join(here, "..", "be");
const python = process.env.PYTHON || "python";
const tmp = mkdtempSync(join(tmpdir(), "support-api-"));
let failed = false;

function same(label, committedFile, fresh) {
  const committed = readFileSync(committedFile, "utf8");
  if (committed !== fresh) {
    console.error(`${label} is out of date. Run: npm run api:schema && npm run api:generate`);
    failed = true;
  }
}

try {
  const schema = execFileSync(python, ["-m", "tools.export_openapi"], { cwd: backend, encoding: "utf8" });
  same("openapi.json", join(here, "openapi.json"), schema);

  const out = join(tmp, "schema.d.ts");
  execFileSync(join(here, "node_modules", ".bin", "openapi-typescript"), ["openapi.json", "-o", out], {
    cwd: here,
    stdio: ["ignore", "ignore", "inherit"],
  });
  same("src/api/schema.d.ts", join(here, "src", "api", "schema.d.ts"), readFileSync(out, "utf8"));
} finally {
  rmSync(tmp, { recursive: true, force: true });
}

if (failed) process.exit(1);
console.log("API client is up to date.");
