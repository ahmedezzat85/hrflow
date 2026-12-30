import { defineConfig } from 'vite';
import { resolve, dirname } from 'path';
import { fileURLToPath } from 'url';
import { readFileSync, copyFileSync, existsSync } from 'fs';
import { viteSingleFile } from 'vite-plugin-singlefile';
import { writeFinanceApiBundle } from './scripts/assemble-finance-api.js';

const __dirname = fileURLToPath(new URL('.', import.meta.url));

const APP_SCRIPT_ORDER = [
  'state.js',
  'dropdown.js',
  'search-select.js',
  'file-input.js',
  'ui.js',
  'admin-nav.js',
  'router.js',
  'home.js',
  'session.js',
  'employees.js',
  'employee-pay-analytics.js',
  'search.js',
  'requests.js',
  'salary.js',
  'invoices.js',
  'vacations.js',
  'holidays.js',
  'history-import.js',
  'insurance.js',
  'dochub.js',
  'charts.js',
  'export.js',
  'system-access.js',
  // Modular finance domains
  'finance-core.js',
  'finance-dashboard.js',
  'finance-invoices.js',
  'finance-payer-match.js',
  'finance-contract-drafts.js',
  'finance-differences.js',
  'finance-products.js',
  'finance-salespeople.js',
  'finance-revenue.js',
  'finance-bills.js',
  'statutory-proof.js',
  'payroll-cycle.js',
  'payroll-table.js',
  'finance-payroll.js',
  'finance-accounts.js',
  'finance-cheques.js',
  'finance-statements.js',
  'finance-subscriptions.js',
  'finance-statutory.js',
  'finance-import.js',
  'finance-reports.js',
  'finance-analytics-page.js',
  'finance-analytics-hub.js',
  'finance-analytics-compare.js',
  'finance-analytics-commissions.js',
  'finance-analytics-performance.js',
  'finance-analytics-income.js',
  'finance-analytics-more.js',
  'finance-analytics-home.js',
  'finance-nav.js',
  'app.js',
];

// Page-scoped API clients that live outside public/js (inlined ahead of the app scripts).
const EXTRA_API_SCRIPTS = ['api/analytics-api.js'];

// Files that live directly in fe/ and that the built dist/index.html
// expects to find in its own directory, matching the legacy fe/index.html
// deployment layout (one flat folder). None of these go through Vite's
// module or publicDir pipeline - config.js in particular is typically
// generated at deploy time from config.example.js and intentionally not
// committed - so they must be copied explicitly on build. `dest` lets us
// fix the pre-existing voyance-health-logo.png casing mismatch (actual
// file is Voyance-health-logo.png) on the way into dist/.
const DEPLOY_SIBLING_FILES = [
  { src: 'api.js', dest: 'api.js' },
  { src: 'finance-api.js', dest: 'finance-api.js' },
  { src: 'config.js', dest: 'config.js' },
  { src: 'Voyance-health-logo.png', dest: 'voyance-health-logo.png' },
  { src: 'voyance-logo-v.png', dest: 'voyance-logo-v.png' },
];

// Single plugin handling everything needed to produce a working, fully
// self-contained dist/ deployment folder. See
// docs/frontend-singlefile-plan.md for the full writeup.
//   1. Inlines the 11 classic app scripts from public/js/ directly into
//      index.html (vite-plugin-singlefile does not inline publicDir files
//      referenced via <script src>, only Vite-bundled assets).
//   2. Rewrites ../config.js / ../api.js (correct in dev, where
//      fe/src/index.html is nested one level under the Vite root) to
//      ./config.js / ./api.js in the BUILD output only, since step 3
//      copies those files to be direct siblings of dist/index.html.
//   3. On closeBundle (after Vite finishes writing dist/), copies
//      config.js, api.js and the two logo images from fe/ into dist/, so
//      dist/ is a complete, deployable folder on its own.
// Helper to recursively inline <!-- @include "partials/..." --> HTML partials
function resolveHtmlPartials(content, baseDir) {
  const includeRegex = /<!--\s*@include\s+["']([^"']+)["']\s*-->/g;
  return content.replace(includeRegex, (match, relPath) => {
    const filePath = resolve(baseDir, relPath);
    if (!existsSync(filePath)) {
      console.warn(`[html-partials] Missing partial: ${filePath}`);
      return `<!-- Missing partial: ${relPath} -->`;
    }
    const partialContent = readFileSync(filePath, 'utf-8');
    return resolveHtmlPartials(partialContent, dirname(filePath));
  });
}

function singleFileDeployBundle() {
  let outDir;
  let isBuild = false;
  return {
    name: 'single-file-deploy-bundle',
    configResolved(config) {
      outDir = config.build.outDir;
      isBuild = config.command === 'build';
      writeFinanceApiBundle();
    },
    transformIndexHtml: {
      order: 'post',
      handler(html) {
        let out = resolveHtmlPartials(html, resolve(__dirname, 'src'));
        const combined = [
          ...EXTRA_API_SCRIPTS.map((rel) => readFileSync(resolve(__dirname, rel), 'utf-8')),
          ...APP_SCRIPT_ORDER.map((name) => readFileSync(resolve(__dirname, 'public/js', name), 'utf-8')),
        ]
          .join('\n;\n');
        out = out.replace('</body>', () => `<script>\n${combined}\n</script>\n</body>`);
        const deployScripts = isBuild
          ? '<script src="./config.js"></script>\n<script src="./api.js"></script>\n<script src="./finance-api.js"></script>'
          : '<script src="../config.js"></script>\n<script src="../api.js"></script>\n<script src="../finance-api.js"></script>';
        out = out.replace('<!-- @deploy-scripts -->', deployScripts);
        return out;
      },
    },
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        const url = (req.url || '').split('?')[0].replace(/^\//, '');
        const match = DEPLOY_SIBLING_FILES.find((f) => f.dest.toLowerCase() === url.toLowerCase());
        if (match) {
          const filePath = resolve(__dirname, match.src);
          if (existsSync(filePath)) {
            if (url.endsWith('.js')) {
              res.setHeader('Content-Type', 'application/javascript');
            } else if (url.endsWith('.png')) {
              res.setHeader('Content-Type', 'image/png');
            }
            res.end(readFileSync(filePath));
            return;
          }
        }
        next();
      });
    },
    handleHotUpdate({ file, server }) {
      if (file.endsWith('.html')) {
        server.ws.send({
          type: 'full-reload',
          path: '*',
        });
      } else if (file.includes('api/finance') || file.includes('api\\finance')) {
        writeFinanceApiBundle();
        server.ws.send({
          type: 'full-reload',
          path: '*',
        });
      }
    },
    closeBundle() {
      if (!isBuild) return;
      for (const { src, dest } of DEPLOY_SIBLING_FILES) {
        const srcPath = resolve(__dirname, src);
        if (existsSync(srcPath)) {
          copyFileSync(srcPath, resolve(outDir, dest));
        } else {
          this.warn(`[single-file-deploy-bundle] ${src} not found in fe/ - dist/ will be missing it. Add it before deploying.`);
        }
      }
    },
  };
}

export default defineConfig({
  root: resolve(__dirname, 'src'),
  publicDir: resolve(__dirname, 'public'),
  build: {
    outDir: resolve(__dirname, 'dist'),
    emptyOutDir: true,
  },
  plugins: [singleFileDeployBundle(), viteSingleFile()],
});
