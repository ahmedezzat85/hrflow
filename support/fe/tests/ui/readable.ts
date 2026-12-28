// The readability rules of docs/platform/m3-story-plans.md, section 3, measured on the open page. For any screen:
//
//   for (const theme of THEMES) test(`readable, ${theme}`, async ({ page }) => {
//     await useTheme(page, theme);
//     ...open the screen...
//     expect(await unreadable(page)).toEqual([]);
//   });
//
// - Text, also in fields and placeholders: a contrast of 4.5 or more against what is behind it.
// - The outline of a text field or a select: 3 or more, against the field and against what is around it.
// - No text under 12px, except on the left strip.
// Not measured: what is hidden or only for screen readers, switched-off controls, and the page behind an open window.
import type { Page } from "@playwright/test";

export const THEMES = ["light", "dark"] as const;
export type Theme = (typeof THEMES)[number];

/** Opens the next pages in this theme. */
export async function useTheme(page: Page, theme: Theme): Promise<void> {
  await page.addInitScript((t) => window.localStorage.setItem("support-theme", t), theme);
}

/** What breaks a rule, one line each; an empty list means that everything is readable. */
export async function unreadable(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    type Colour = [number, number, number, number];
    const ctx = document.createElement("canvas").getContext("2d", { willReadFrequently: true })!;
    function colour(css: string): Colour {
      ctx.clearRect(0, 0, 1, 1);
      ctx.fillStyle = css;
      ctx.fillRect(0, 0, 1, 1);
      const [r, g, b, a] = ctx.getImageData(0, 0, 1, 1).data;
      return [r!, g!, b!, a! / 255];
    }
    const over = (top: Colour, below: Colour): Colour => {
      const mix = (i: 0 | 1 | 2) => top[i] * top[3] + below[i] * (1 - top[3]);
      return [mix(0), mix(1), mix(2), 1];
    };
    function light([r, g, b]: Colour): number {
      const part = (v: number) => (v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4);
      return 0.2126 * part(r) + 0.7152 * part(g) + 0.0722 * part(b);
    }
    function contrast(a: Colour, b: Colour): number {
      const [high, low] = [light(a), light(b)].sort((x, y) => y - x) as [number, number];
      return (high + 0.05) / (low + 0.05);
    }

    const problems = new Set<string>();
    const report = (el: Element, what: string, text = "") =>
      problems.add(`${what}: <${el.tagName.toLowerCase()}> ${JSON.stringify(text.trim().slice(0, 40))}`);

    /** The colour behind an element's content; `null` (and a problem) when a picture or gradient is behind it. */
    function behind(el: Element | null): Colour | null {
      const layers: Colour[] = [];
      for (let at = el; at; at = at.parentElement) {
        const style = getComputedStyle(at);
        if (style.backgroundImage !== "none") {
          report(at, "cannot measure the text on a picture or gradient", el?.textContent ?? "");
          return null;
        }
        const c = colour(style.backgroundColor);
        layers.push(c);
        if (c[3] === 1) break;
      }
      return layers.reduceRight((below, top) => over(top, below), [255, 255, 255, 1] as Colour);
    }
    function opacity(el: Element | null): number {
      let all = 1;
      for (let at = el; at; at = at.parentElement) all *= Number(getComputedStyle(at).opacity);
      return all;
    }

    const windows = document.querySelectorAll("dialog:modal");
    const root = windows[windows.length - 1] ?? document.body;
    function shown(el: Element): boolean {
      if (!el.checkVisibility({ checkVisibilityCSS: true, checkOpacity: true })) return false;
      for (let at: Element | null = el; at; at = at.parentElement) {
        const box = at.getBoundingClientRect();
        if (box.width <= 1 && box.height <= 1) return false; // sr-only
      }
      return !el.closest(":disabled, [aria-disabled='true']");
    }
    function checkText(el: Element, text: string, style: CSSStyleDeclaration): void {
      if (parseFloat(style.fontSize) < 12 && !el.closest("nav[aria-label='Apps']")) {
        report(el, `text of ${style.fontSize}, under 12px`, text);
      }
      const back = behind(el);
      if (!back) return;
      const ink = colour(style.color);
      const c = contrast(over([ink[0], ink[1], ink[2], ink[3] * opacity(el)], back), back);
      if (c < 4.5) report(el, `text contrast ${c.toFixed(2)}, under 4.5`, text);
    }

    const texts = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    let measured = 0;
    while (texts.nextNode()) {
      const el = texts.currentNode.parentElement;
      const text = texts.currentNode.textContent ?? "";
      if (!el || !text.trim() || el.closest("script, style, noscript, option") || !shown(el)) continue;
      measured += 1;
      checkText(el, text, getComputedStyle(el));
    }
    if (measured === 0) problems.add("no text was found to measure");

    const NO_OUTLINE = ["radio", "checkbox", "hidden", "range", "file", "submit", "button"];
    for (const field of Array.from(root.querySelectorAll<HTMLInputElement>("input, textarea, select:not([aria-hidden]), button[role=combobox]"))) {
      if ((NO_OUTLINE.includes(field.type) && field.role !== "combobox") || !shown(field)) continue;
      const style = getComputedStyle(field);
      const name = field.labels?.[0]?.textContent ?? field.name;
      checkText(field, name, style);
      if (field.placeholder) checkText(field, field.placeholder, getComputedStyle(field, "::placeholder"));
      const inside = behind(field);
      const around = behind(field.parentElement);
      if (!inside || !around) continue;
      for (const side of ["Top", "Right", "Bottom", "Left"] as const) {
        const width = parseFloat(style[`border${side}Width`]);
        const line = over(colour(style[`border${side}Color`]), inside);
        const c = width > 0 ? Math.min(contrast(line, inside), contrast(line, around)) : 1;
        if (c < 3) report(field, `outline contrast ${c.toFixed(2)}, under 3`, name);
      }
    }
    return [...problems];
  });
}
