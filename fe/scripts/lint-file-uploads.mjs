// Guard for the one upload control (public/js/file-input.js, .hv-file in shared-utilities.css).
// Every file the user picks or drops goes through <input type="file" data-hv-file ...>, so click, keyboard,
// drag and drop, type/size checks and the look are identical on every screen.
//   npm run lint:file-uploads
// Fails when it finds:
//   1. an <input type="file"> without data-hv-file (a button-driven hidden input must say data-hv-file-trigger)
//   2. a hand-built drop zone: dataTransfer.files outside file-input.js, ::file-selector-button, or a
//      doc-drop-zone / fv-dropzone / dropzone class
// Fix by using data-hv-file (options: data-hv-hint, -title, -max-mb, -size="compact", -card="off").
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join, relative, sep } from 'node:path';

const ROOT = new URL('..', import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1');
const ALLOWED = new Set(['public/js/file-input.js']);
const SCAN = ['src', 'public/js', 'index.html'];
const EXT = /\.(html|js|css)$/;

function walk(p, out = []) {
  const st = statSync(p, { throwIfNoEntry: false });
  if (!st) return out;
  if (st.isDirectory()) { for (const n of readdirSync(p)) walk(join(p, n), out); }
  else if (EXT.test(p)) out.push(p);
  return out;
}

const problems = [];
for (const entry of SCAN) {
  for (const file of walk(join(ROOT, entry))) {
    const rel = relative(ROOT, file).split(sep).join('/');
    if (ALLOWED.has(rel) || /finance-api.*\.js$/.test(rel)) continue;
    const src = readFileSync(file, 'utf8');
    const lines = src.split(/\r?\n/);
    lines.forEach((line, i) => {
      const at = (msg) => problems.push(`${rel}:${i + 1}  ${msg}`);
      for (const m of line.matchAll(/<input\b[^>]*>/gi)) {
        if (/type\s*=\s*["']?file/i.test(m[0]) && !/data-hv-file(-trigger)?\b/.test(m[0])) {
          at('<input type="file"> needs data-hv-file (or data-hv-file-trigger for a button-driven hidden input)');
        }
      }
      if (/createElement\(\s*['"]input['"]\s*\)/.test(line) && /\.type\s*=\s*['"]file['"]/.test(lines.slice(i, i + 3).join('\n')) && !/hvFileTrigger/.test(lines.slice(i, i + 6).join('\n'))) at('build uploads with <input type="file" data-hv-file> markup, not createElement');
      if (/dataTransfer\.files/.test(line)) at('drop handling belongs to file-input.js; use data-hv-file instead of a custom drop zone');
      if (/::file-selector-button/.test(line)) at('do not restyle the native file button; data-hv-file renders the control');
      if (/\b(doc-drop-zone|fv-dropzone|drop-zone|dropzone|upload-zone)\b/i.test(line)) at('legacy drop zone class; use data-hv-file');
    });
  }
}

if (problems.length) {
  console.error('File upload lint failed. Use <input type="file" data-hv-file> (see AGENTS.md, File uploads):\n' + problems.map((p) => '  ' + p).join('\n'));
  process.exit(1);
}
console.log('File upload lint passed.');
