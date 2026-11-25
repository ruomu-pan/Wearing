import { defineConfig } from "@playwright/test";

const backendCommand = process.env.PYTHON_BIN
  ? `${process.env.PYTHON_BIN} -m uvicorn app.main:app --host 127.0.0.1 --port 8010`
  : process.platform === "win32"
    ? "D:\\anaconda3\\envs\\aiwardrobe\\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8010"
    : "python -m uvicorn app.main:app --host 127.0.0.1 --port 8010";

export default defineConfig({
  testDir: "./tests/e2e",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: "http://127.0.0.1:3010",
    ...(process.platform === "win32"
      ? { channel: "msedge" as const }
      : { browserName: "chromium" as const }),
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: [
    {
      command: backendCommand,
      cwd: "../backend",
      url: "http://127.0.0.1:8010/health",
      reuseExistingServer: false,
      timeout: 60_000,
      env: {
        DATABASE_URL: "sqlite+aiosqlite:///./e2e.db",
        UPLOAD_DIR: "e2e_uploads",
        LLM_API_KEY: "",
        JWT_SECRET: "e2e-only-secret-that-is-at-least-32-bytes",
        DAILY_RECOMMENDATION_LIMIT: "1000",
        DAILY_UPLOAD_LIMIT: "1000",
      },
    },
    {
      command: "npm run dev -- --hostname 127.0.0.1 --port 3010",
      cwd: ".",
      url: "http://127.0.0.1:3010",
      reuseExistingServer: false,
      timeout: 60_000,
      env: {
        NEXT_PUBLIC_API_BASE: "http://127.0.0.1:8010/api",
        NEXT_DIST_DIR: ".next-e2e",
      },
    },
  ],
});
