import { fileURLToPath, URL } from "node:url";
import { dirname } from "node:path";

import tailwindcss from "@tailwindcss/vite";
import vue from "@vitejs/plugin-vue";
import { defineConfig } from "vite";

import { TOKENS_FILE } from "./tokens.config.js";

const tokensDir = dirname(TOKENS_FILE);

// One project, two entry pages: each loads only its own screens; shared code goes into shared chunks.
export default defineConfig({
  plugins: [vue(), tailwindcss()],
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
      "@tokens": tokensDir,
    },
  },
  server: {
    fs: { allow: [".", tokensDir] },
    // Development only: the API runs separately on port 8000.
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
    assetsDir: "assets",
    rollupOptions: {
      input: {
        contracts: fileURLToPath(new URL("./contracts.html", import.meta.url)),
        desk: fileURLToPath(new URL("./desk.html", import.meta.url)),
      },
    },
  },
});
