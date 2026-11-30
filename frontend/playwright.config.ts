import { defineConfig, devices } from "@playwright/test";

// The demo smoke test (Task 14). Runs the real API, worker and UI against a separate database
// (`priorauth_e2e`, built by `scripts/e2e_setup.py`) with the model in recorded mode
// (`data/recorded-llm/e2e.json`), so it is free and repeatable. Its own ports (API 8100,
// UI 5190) keep it apart from a dev setup on 8000 / 5173.
//
//   cd frontend && npm run e2e     (builds a fresh e2e database, then runs the tests)
// E2E_DATABASE_URL overrides the database for both this file and scripts/e2e_setup.py.

const E2E_DB =
  process.env.E2E_DATABASE_URL ?? "postgresql+psycopg://priorauth:priorauth@127.0.0.1:5432/priorauth_e2e";
const backendEnv = {
  DATABASE_URL: E2E_DB,
  PRIOR_AUTH_RECORDED_LLM: "data/recorded-llm/e2e.json",
};

export default defineConfig({
  testDir: "e2e",
  fullyParallel: false, // one worker process handles the cases one at a time
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: "http://127.0.0.1:5190",
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: "uv run uvicorn app.main:app --host 127.0.0.1 --port 8100",
      cwd: "../backend",
      env: backendEnv,
      url: "http://127.0.0.1:8100/health",
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: "uv run python -m app.worker",
      cwd: "../backend",
      env: backendEnv,
      wait: { stdout: /worker_started/ },
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: "npx vite --port 5190 --strictPort --bypass-lock", // runs beside a dev server on 5173
      env: { VITE_API_TARGET: "http://127.0.0.1:8100" },
      url: "http://127.0.0.1:5190",
      reuseExistingServer: false,
      timeout: 120_000,
    },
  ],
});
