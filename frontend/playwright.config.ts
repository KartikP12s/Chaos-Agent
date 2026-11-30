import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./tests",
  workers: 1,
  timeout: 150000,
  use: {
    baseURL: process.env.CHAOS_TEST_URL || "http://127.0.0.1:5173",
    channel: "chrome",
    headless: true,
    viewport: { width: 1440, height: 1100 },
  },
  reporter: "list",
});
