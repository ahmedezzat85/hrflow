// Reads the colour tokens from HRFlow's fe/src/styles/tokens.css, the one source of colours (implementation plan).
// Tailwind gets one colour per token, as var(--token), and no default palette; the ESLint rules use the same list.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

export const TOKENS_FILE = fileURLToPath(new URL("../../fe/src/styles/tokens.css", import.meta.url));

const COLOUR_VALUE = /^(#[0-9a-f]{3,8}|(rgb|rgba|hsl|hsla)\([^)]*\)|transparent|white|black)$/i;
const VAR_VALUE = /^var\(--([\w-]+)\)$/;

/** Names of the custom properties in tokens.css whose value is a colour (in any theme), in file order. */
export function colourTokens(css = readFileSync(TOKENS_FILE, "utf8")) {
  /** @type {Map<string, string[]>} */
  const values = new Map();
  const text = css.replace(/\/\*[\s\S]*?\*\//g, "");
  for (const m of text.matchAll(/--([\w-]+)\s*:\s*([^;]+);/g)) {
    const [, name, value] = m;
    if (!values.has(name)) values.set(name, []);
    values.get(name)?.push(value.trim());
  }
  const colours = new Set();
  let grew = true;
  while (grew) {
    grew = false;
    for (const [name, vals] of values) {
      if (colours.has(name)) continue;
      const isColour = vals.every((v) => COLOUR_VALUE.test(v) || colours.has(v.match(VAR_VALUE)?.[1] ?? ""));
      if (isColour) {
        colours.add(name);
        grew = true;
      }
    }
  }
  return [...values.keys()].filter((n) => colours.has(n));
}

/** Tailwind colour map: { accent: "var(--accent)", ... } plus the keywords that carry no colour of their own. */
export function tailwindColours(names = colourTokens()) {
  /** @type {Record<string, string>} */
  const map = { transparent: "transparent", current: "currentColor", inherit: "inherit" };
  for (const n of names) map[n] = `var(--${n})`;
  return map;
}
