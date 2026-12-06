import { defineConfig } from "@playwright/test";

/**
 * Runs against an already running stack (docker compose up). Required environment:
 *   E2E_BASE_URL        default http://localhost:8080
 *   E2E_ADMIN_USERNAME  the initial administrator (INITIAL_ADMIN_USERNAME in .env)
 *   E2E_ADMIN_PASSWORD  its password (never committed; read it from .env)
 * The simulator profile must be enabled (COMPOSE_PROFILES=simulator).
 */
export default defineConfig({
  testDir: "./tests",
  timeout: 15 * 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"], ["html", { open: "never", outputFolder: "playwright-report" }]],
  outputDir: "test-results",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:8080",
    viewport: { width: 1440, height: 900 },
    screenshot: "only-on-failure",
    trace: "off",
    acceptDownloads: true,
  },
});
