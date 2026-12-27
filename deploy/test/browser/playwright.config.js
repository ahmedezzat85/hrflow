// Browser tests against the running test stack (deploy/test/up.sh first). Made-up people only; no Google.
import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: '.',
  testMatch: '*.spec.js',
  timeout: 30000,
  workers: 1, // the fake Google's refused/unavailable switch is shared by all tests
  retries: 0,
  reporter: 'list',
  use: {
    baseURL: 'https://hrflow.demo.localhost:58443',
    headless: true,
    // The front door's certificate is made again at every start and trusted nowhere; check.sh verifies it.
    ignoreHTTPSErrors: true,
    // No traces, screenshots or videos: they would hold sign-in addresses. Failures are read from the test output.
    trace: 'off',
    screenshot: 'off',
    video: 'off',
    launchOptions: { args: ['--host-resolver-rules=MAP *.demo.localhost 127.0.0.1'] },
  },
});
