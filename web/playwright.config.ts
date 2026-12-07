import { defineConfig } from "@playwright/test";

// Runs against the demo stack started by CI (or `make demo`). Records a video of every test;
// the e2e workflow uploads them as the demo walkthrough.
export default defineConfig({
  testDir: "e2e",
  timeout: 120_000,
  use: {
    baseURL: process.env.DOCCHASE_APP_URL ?? "http://localhost:8000",
    video: "on",
    viewport: { width: 1280, height: 800 },
  },
  reporter: [["list"], ["html", { open: "never" }]],
});
