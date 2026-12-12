const { defineConfig, devices } = require("@playwright/test");

module.exports = defineConfig({
  testDir: "./tests",
  fullyParallel: true,
  reporter: "list",
  use: {
    baseURL: "http://127.0.0.1:8017",
    trace: "retain-on-failure",
    ...devices["Desktop Chrome"],
  },
  webServer: {
    command:
      "APP_ENV=test ALLOWED_HOSTS=127.0.0.1,localhost,testserver SECRET_KEY=playwright-only-secret DATABASE_URL=sqlite:///./playwright-test.db DEMO_OWNER_PASSWORD=owner-playwright-password DEMO_RESIDENT_PASSWORD=resident-playwright-password python -m app.seed && APP_ENV=test ALLOWED_HOSTS=127.0.0.1,localhost,testserver SECRET_KEY=playwright-only-secret DATABASE_URL=sqlite:///./playwright-test.db python -m uvicorn app.main:app --host 127.0.0.1 --port 8017",
    cwd: "../backend",
    url: "http://127.0.0.1:8017/api/health",
    reuseExistingServer: false,
    timeout: 30_000,
  },
});
