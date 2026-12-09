import { defineConfig, devices } from "@playwright/test";

const PUERTO_WEB = 4173;
const PUERTO_API = 8010;

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: [["list"]],
  use: {
    baseURL: `http://127.0.0.1:${PUERTO_WEB}`,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: "bash e2e/start-backend.sh",
      port: PUERTO_API,
      timeout: 180_000,
      reuseExistingServer: false,
      env: { E2E_BACK_PORT: String(PUERTO_API) },
    },
    {
      command: `npm run dev -- --host 127.0.0.1 --port ${PUERTO_WEB}`,
      port: PUERTO_WEB,
      timeout: 120_000,
      reuseExistingServer: false,
      env: { VITE_API_PROXY_TARGET: `http://127.0.0.1:${PUERTO_API}` },
    },
  ],
});
