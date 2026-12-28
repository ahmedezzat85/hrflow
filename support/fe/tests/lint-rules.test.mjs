// The lint rules that protect safety and design: v-html and colours outside the tokens fail.
// Run: npm run test:lint-rules
import assert from "node:assert/strict";
import { test } from "node:test";

import { ESLint } from "eslint";

const eslint = new ESLint({ cwd: new URL("..", import.meta.url).pathname });

async function rules(code, file) {
  const [result] = await eslint.lintText(code, { filePath: file });
  return result.messages.map((m) => m.ruleId ?? m.message);
}

const vue = (template, script = "") =>
  `<script setup lang="ts">\n${script}\n</script>\n\n<template>\n  ${template}\n</template>\n`;

test("v-html fails the lint", async () => {
  assert.ok((await rules(vue('<div v-html="text" />', 'const text = "x";'), "src/x/A.vue")).includes("vue/no-v-html"));
});

test("a <style> block fails the lint", async () => {
  const code = vue("<div />") + "\n<style>\ndiv { color: red; }\n</style>\n";
  assert.ok((await rules(code, "src/x/B.vue")).includes("vue/no-restricted-block"));
});

for (const cls of ["bg-[red]", "text-[color:navy]", "border-[Blue]", "bg-[#fff]", "text-[rgb(1,2,3)]", "border-[color:var(--accent)]", "bg-red-500", "text-white", "bg-[var(--made-up)]"]) {
  test(`class ${cls} fails the lint`, async () => {
    assert.ok((await rules(vue(`<div class="p-2 ${cls}" />`), "src/x/C.vue")).includes("local/no-colour-values"));
  });
}

for (const value of ["#1a2b3c", "#fff", "rgba(0, 0, 0, .5)", "hsl(10 20% 30%)", "oklch(0.5 0.1 200)"]) {
  test(`colour value ${value} in script fails the lint`, async () => {
    const code = `export const c = "${value}";\n`;
    assert.ok((await rules(code, "src/x/d.ts")).includes("local/no-colour-values"));
    const bound = vue(`<div :style="{ color: '${value}' }" />`);
    assert.ok((await rules(bound, "src/x/E.vue")).includes("local/no-colour-values"));
  });
}

for (const style of ["{ color: 'red' }", "{ backgroundColor: 'navy' }", "{ 'border-color': `teal` }", "{ fill: 'var(--accent) red' }"]) {
  test(`named colour in :style ${style} fails the lint`, async () => {
    assert.ok((await rules(vue(`<div :style="${style.replace(/"/g, "&quot;")}" />`), "src/x/G.vue")).includes("local/no-colour-values"));
  });
}

for (const attr of ['style="color: red"', 'style="padding: 2px; background-color: navy"', 'fill="blue"', 'stroke="white"', 'stop-color="teal"']) {
  test(`static attribute ${attr} fails the lint`, async () => {
    assert.ok((await rules(vue(`<svg><path ${attr} /></svg>`), "src/x/ColourAttributes.vue")).includes("local/no-colour-values"));
  });
}

test("static attributes with tokens pass", async () => {
  const colourRules = async (code, file) => (await rules(code, file)).filter((r) => r.startsWith("local/"));
  const ok = '<svg><path style="color: var(--id-blue)" fill="var(--id-blue)" stroke="currentColor" title="blue" /></svg>';
  assert.deepEqual(await colourRules(vue(ok), "src/x/TokenAttributes.vue"), []);
});

test("named colours in script colour properties fail the lint", async () => {
  assert.ok((await rules(`export const s = { color: "white" };\n`, "src/x/h.ts")).includes("local/no-colour-values"));
});

test("colour words outside colour positions and token names pass", async () => {
  const colourRules = async (code, file) => (await rules(code, file)).filter((r) => r.startsWith("local/"));
  assert.deepEqual(await colourRules(`export const team = { name: "red", label: "Blue team" };\n`, "src/x/i.ts"), []);
  assert.deepEqual(await colourRules(vue(`<div class="bg-[var(--id-blue)] text-id-teal-ink" :style="{ color: 'var(--id-green)' }" />`), "src/x/J.vue"), []);
  assert.deepEqual(await colourRules(`.a { color: var(--id-blue); border-color: var(--id-orange-ink); }\n`, "src/styles/z.css"), []);
});

test("colour values in CSS fail the lint", async () => {
  for (const decl of ["color: #fff;", "background: rgb(1 2 3);", "border-color: red;", "color: var(--id-blue) blue;", "--my-colour: var(--accent);", "color: var(--made-up);"]) {
    assert.ok((await rules(`.a { ${decl} }\n`, "src/styles/x.css")).includes("local/no-css-colour-values"), decl);
  }
});

test("token classes and token variables pass", async () => {
  const colourRules = async (code, file) => (await rules(code, file)).filter((r) => r.startsWith("local/"));
  assert.deepEqual(await colourRules(vue('<div id="app" class="bg-surface text-accent border-border2 bg-[var(--accent-soft)]" />'), "src/x/F.vue"), []);
  assert.deepEqual(await colourRules(`.a { color: var(--text2); background: var(--surface); }\n`, "src/styles/y.css"), []);
});

for (const cls of ["text-[13px]", "sm:text-[1rem]", "text-3xl", "text-(length:--big)", "rounded-[6px]", "rounded-t-[6px]", "rounded-2xl", "hover:rounded-sm", "font-[Arial]", "font-mono", "[font-size:13px]", "[border-radius:6px]"]) {
  test(`size class ${cls} fails the lint`, async () => {
    assert.ok((await rules(vue(`<div class="p-2 ${cls}" />`), "src/x/K.vue")).includes("local/no-own-sizes"));
    assert.ok((await rules(vue(`<div :class="['p-2', LOOK]" />`, `const LOOK = "${cls}";`), "src/x/L.vue")).includes("local/no-own-sizes"));
  });
}

test("sizes in styles fail the lint", async () => {
  assert.ok((await rules(vue('<div style="font-size: 13px" />'), "src/x/M.vue")).includes("local/no-own-sizes"));
  assert.ok((await rules(vue(`<div :style="{ borderRadius: '6px' }" />`), "src/x/N.vue")).includes("local/no-own-sizes"));
  for (const code of [".a { font-size: 13px; }", ".a { border-top-left-radius: 6px; }", ".a { font-family: Arial; }", ".a { @apply rounded-[6px]; }"]) {
    assert.ok((await rules(`${code}\n`, "src/styles/own.css")).includes("local/no-css-own-sizes"), code);
  }
});

test("sizes in style text and in script fail the lint", async () => {
  for (const [template, script] of [
    [`<div :style="'font-size: 9px; border-radius: 23px'" />`], [`<div :style="'font: 9px Arial'" />`], [`<div :style="{ font: '9px Arial' }" />`],
    ['<div style="font: 9px Arial" />'], ["<div :style=\"`font-size: ${n}px`\" />", "const n = 9;"],
    ["<p />", 'document.body.style.fontSize = "9px";'], ["<p />", 'document.body.style.borderRadius = "23px";'],
    ["<p />", 'document.body.style.setProperty("font-size", "9px");'], ["<p />", 'document.body.style.cssText = "font-size: 9px";'],
    ['<p :style="look" />', "const look = { font: '9px Arial' };"], ["<p />", "document.body.style.cssText = 'font: 9px Arial';"],
  ]) {
    assert.ok((await rules(vue(template, script), "src/x/P.vue")).includes("local/no-own-sizes"), `${template} ${script}`);
  }
});

test("words that only look like a size pass", async () => {
  const ok = vue('<div title="rounded-rectangle" data-testid="text-3xl" :aria-label="\'text-3xl\'">{{ KIND.font }}</div>', 'const KIND = { font: "classification", shape: "rounded-rectangle" };');
  assert.deepEqual((await rules(ok, "src/x/Q.vue")).filter((r) => r.startsWith("local/")), []);
});

test("the shared sizes and ordinary words pass", async () => {
  const own = async (code, file) => (await rules(code, file)).filter((r) => r.startsWith("local/"));
  const ok = '<div class="text-sm md:text-2xl rounded rounded-lg rounded-t-xl max-sm:rounded-none font-head font-semibold text-ink-muted text-left" title="A text-book" />';
  assert.deepEqual(await own(vue(ok), "src/x/O.vue"), []);
  assert.deepEqual(await own(".a { @apply rounded-lg text-sm; }\n", "src/styles/shared.css"), []);
});
