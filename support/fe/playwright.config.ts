// Browser tests of the built pages (npm run build first). The API is answered inside each test, so no backend,
// database or Google is needed. No traces, videos or screenshots are kept.
import { defineConfig, devices } from "@playwright/test";

const PORT = 4183;

export default defineConfig({
  testDir: "tests/ui",
  testMatch: "*.spec.ts",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: 0,
  reporter: process.env.CI ? [["list"], ["github"]] : "list",
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    trace: "off",
    video: "off",
    screenshot: "off",
    ...devices["Desktop Chrome"],
    viewport: { width: 1440, height: 900 },
  },
  projects: [{ name: "chromium" }],
  webServer: {
    command: "node tests/ui/serve.mjs",
    url: `http://127.0.0.1:${PORT}/contracts/`,
    env: { UI_PORT: String(PORT) },
    reuseExistingServer: false,
    timeout: 30_000,
  },
});
