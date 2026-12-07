import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  expect: { timeout: 15_000 },
  use: {
    baseURL: "http://127.0.0.1:4173",
    browserName: "chromium",
    headless: true,
    acceptDownloads: true,
  },
  webServer: {
    command: "python -m http.server 4173 --directory .",
    port: 4173,
    reuseExistingServer: !process.env.CI,
    timeout: 10_000,
  },
  outputDir: "./test-results",
});
