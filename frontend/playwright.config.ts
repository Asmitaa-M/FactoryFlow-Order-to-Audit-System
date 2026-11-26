import { defineConfig } from "@playwright/test";

// Needs: Python environment with backend requirements active, `npm run build` done with
// BACKEND_URL=http://127.0.0.1:8100, and E2E_DATABASE_URL, JWT_SECRET, SEED_DEMO_PASSWORD set.
export default defineConfig({
  testDir: "./tests",
  workers: 1,
  fullyParallel: false,
  retries: 0,
  timeout: 60_000,
  reporter: [["list"]],
  use: { baseURL: "http://127.0.0.1:3100", trace: "retain-on-failure", acceptDownloads: true },
  webServer: [
    { command: "bash ../scripts/e2e_api.sh", url: "http://127.0.0.1:8100/api/health", reuseExistingServer: false, timeout: 90_000 },
    {
      command: "mkdir -p .next/standalone/.next && cp -r .next/static .next/standalone/.next/ && PORT=3100 HOSTNAME=127.0.0.1 node .next/standalone/server.js",
      url: "http://127.0.0.1:3100/login", reuseExistingServer: false, timeout: 60_000,
    },
  ],
});
