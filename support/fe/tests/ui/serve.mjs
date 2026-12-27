// Serves the built pages (dist/) the way support/be/app/pages.py does, for the browser tests: /contracts/... and
// /desk/... return that app's page with the same headers, /assets/... are the built files. /api is answered by
// each test itself, so this server never answers it.
import { createReadStream, existsSync, statSync } from "node:fs";
import { createServer } from "node:http";
import { extname, join, normalize, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const DIST = resolve(fileURLToPath(new URL("../../dist", import.meta.url)));
const PORT = Number(process.env.UI_PORT ?? 4183);

// Kept equal to PAGE_HEADERS in support/be/app/pages.py and PAGE_CSP in app/request_checks.py (shell.spec.ts checks).
export const PAGE_HEADERS = {
  "Cache-Control": "no-cache",
  "Content-Security-Policy":
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; " +
    "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
  "X-Content-Type-Options": "nosniff",
  "X-Frame-Options": "DENY",
  "Referrer-Policy": "same-origin",
};
const TYPES = { ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".woff2": "font/woff2" };

function send(res, status, file, headers) {
  res.writeHead(status, headers);
  if (file) createReadStream(file).pipe(res);
  else res.end();
}

const server = createServer((req, res) => {
  const path = new URL(req.url ?? "/", "http://x").pathname;
  for (const app of ["contracts", "desk"]) {
    if (path === `/${app}` || path.startsWith(`/${app}/`)) {
      return send(res, 200, join(DIST, `${app}.html`), { ...PAGE_HEADERS, "Content-Type": "text/html; charset=utf-8" });
    }
  }
  if (path.startsWith("/assets/")) {
    const file = normalize(join(DIST, path));
    if (file.startsWith(join(DIST, "assets")) && existsSync(file) && statSync(file).isFile()) {
      return send(res, 200, file, { "Content-Type": TYPES[extname(file)] ?? "application/octet-stream" });
    }
  }
  return send(res, 404, null, {});
});

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  if (!existsSync(join(DIST, "contracts.html"))) {
    console.error("No build in dist/: run npm run build first.");
    process.exit(1);
  }
  server.listen(PORT, "127.0.0.1", () => console.log(`ui test pages on http://127.0.0.1:${PORT}`));
}
