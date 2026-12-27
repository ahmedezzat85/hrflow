// Lint for support/fe. Two rules matter most for safety and design:
// - vue/no-v-html: ticket text is untrusted, so raw HTML is never inserted (architecture plan).
// - local/no-colour-values: colours come only from fe/src/styles/tokens.css.
import css from "@eslint/css";
import pluginVue from "eslint-plugin-vue";
import tseslint from "typescript-eslint";
import vueParser from "vue-eslint-parser";

import local from "./eslint/colours.js";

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
    rules: { "local/no-colour-values": "error" },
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
    // The colour rules themselves name colour patterns, and their tests use made-up bad examples.
    files: ["eslint/**", "tests/**"],
    rules: { "local/no-colour-values": "off" },
  },
  {
    files: ["**/*.css"],
    language: "css/css",
    plugins: { css, local },
    languageOptions: { tolerant: true },
    rules: { "local/no-css-colour-values": "error" },
  },
];
