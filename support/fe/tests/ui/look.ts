// The look of HRFlow, measured on the open page (LOOK-1 in docs/platform/m3-story-plans.md). For any new screen:
//
//   expect(await unlike(page)).toEqual([]);
//
// Every text size and corner on the page must be one of look.config.js, titles (h1 to h3, and what has the class
// font-head) in Sora 700, all other text in Inter, and both fonts must have loaded. The sizes themselves are written out in look.spec.ts, so changing look.config.js fails there.
import type { Page } from "@playwright/test";

import { CORNERS, TEXT } from "../../look.config.js";

/** What does not look like HRFlow, one line each; an empty list means that all of it does. */
export async function unlike(page: Page): Promise<string[]> {
  const shared = { text: Object.values(TEXT).map(([size]) => size), corners: Object.values(CORNERS) };
  return page.evaluate(async ({ text, corners }) => {
    await document.fonts.ready;
    const problems = new Set<string>();
    const loaded: string[] = [];
    document.fonts.forEach((f) => f.status === "loaded" && loaded.push(f.family.replace(/"/g, "")));
    for (const font of ["Inter", "Sora"]) if (!loaded.includes(font)) problems.add(`the font ${font} did not load`);
    document.fonts.forEach((f) => f.status === "error" && problems.add(`a file of the font ${f.family.replace(/"/g, "")} did not load`));

    const TITLES = "h1, h2, h3, .font-head";
    const windows = document.querySelectorAll("dialog:modal");
    const root = windows[windows.length - 1] ?? document.body;
    for (const el of [root as HTMLElement, ...Array.from(root.querySelectorAll<HTMLElement>("*"))]) {
      if (el instanceof SVGElement || el.matches("script, style, option, select[aria-hidden]") || !el.checkVisibility()) continue;
      const style = getComputedStyle(el);
      const name = `<${el.tagName.toLowerCase()}> ${JSON.stringify((el.textContent ?? "").trim().slice(0, 40))}`;
      const font = style.fontFamily.split(",")[0]!.replace(/"/g, "");
      const own = Array.from(el.childNodes).some((n) => n.nodeType === Node.TEXT_NODE && n.textContent?.trim());
      if (own || el.matches("input:not([type=checkbox], [type=radio]), textarea, select")) {
        if (!text.includes(style.fontSize)) problems.add(`text of ${style.fontSize}: ${name}`);
        if (!el.closest(TITLES) && font !== "Inter") problems.add(`font ${font}: ${name}`);
      }
      if (el.matches(TITLES)) {
        // The title's own words may be in an element inside it; what follows them (an Arabic name, a label) may be lighter.
        const words = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, (n) => (n.textContent?.trim() ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP));
        const first = words.nextNode()?.parentElement;
        const s = first && getComputedStyle(first);
        const its = s && s.fontFamily.split(",")[0]!.replace(/"/g, "");
        if (s && (its !== "Sora" || s.fontWeight !== "700")) problems.add(`words of a title in ${its} ${s.fontWeight}: ${name}`);
      }
      if (el.matches(TITLES) && (font !== "Sora" || style.fontWeight !== "700")) problems.add(`title in ${font} ${style.fontWeight}: ${name}`);
      if (el.matches("input[type=checkbox], input[type=radio]")) continue;
      for (const corner of [style.borderTopLeftRadius, style.borderTopRightRadius, style.borderBottomLeftRadius, style.borderBottomRightRadius]) {
        // "full" is written by the browser as it likes; anything above 100px is a pill or a circle.
        if (!corners.includes(corner) && parseFloat(corner) < 100) problems.add(`corner of ${corner}: ${name}`);
      }
    }
    return [...problems];
  }, shared);
}
