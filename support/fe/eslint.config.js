// Lint for support/fe. Three rules matter most for safety and design:
// - vue/no-v-html: ticket text is untrusted, so raw HTML is never inserted (architecture plan).
// - local/no-colour-values: colours come only from fe/src/styles/tokens.css.
// - local/no-own-sizes: text sizes, corners and fonts come only from look.config.js.
import css from "@eslint/css";
import pluginVue from "eslint-plugin-vue";
import tseslint from "typescript-eslint";
import vueParser from "vue-eslint-parser";

import colours from "./eslint/colours.js";
import look from "./eslint/look.js";

const local = { ...colours, rules: { ...colours.rules, ...look } };

export default [
  { ignores: ["dist/", "dist-ui-test/", "node_modules/", "src/api/schema.d.ts"] },
  ...tseslint.configs.recommended.map((c) => ({ ...c, files: ["**/*.{ts,js,vue}"] })),
  ...pluginVue.configs["flat/recommended"].map((c) => ({ ...c, files: c.files ?? ["**/*.vue"] })),
  {
    files: ["**/*.{ts,js,vue}"],
    languageOptions: {
      parser: vueParser,
      parserOptions: { parser: tseslint.parser, extraFileExtensions: [".vue"], sourceType: "module" },
    },
    plugins: { local },
    rules: { "local/no-colour-values": "error", "local/no-own-sizes": "error" },
  },
  {
    // The shared set itself.
    files: ["look.config.js", "tailwind.config.js"],
    rules: { "local/no-own-sizes": "off" },
  },
  {
    files: ["**/*.vue"],
    rules: {
      "vue/no-v-html": "error",
      "vue/no-v-text-v-html-on-component": "error",
      // Styling is Tailwind classes only, so a <style> block cannot bring its own colours.
      "vue/no-restricted-block": ["error", { element: "style", message: "Use Tailwind classes; no <style> blocks." }],
    },
  },
  {
    // The local rules themselves name what they refuse, and their tests use made-up bad examples.
    files: ["eslint/**", "tests/**"],
    rules: { "local/no-colour-values": "off", "local/no-own-sizes": "off" },
  },
  {
    files: ["**/*.css"],
    language: "css/css",
    plugins: { css, local },
    languageOptions: { tolerant: true },
    rules: { "local/no-css-colour-values": "error", "local/no-css-own-sizes": "error" },
  },
];
