import { defineConfig, devices } from "@playwright/test";

import { STATE_FILE } from "./tests/support/login";

// The application has to run already, with the demo camera added:
//   ADMIN_PASSWORD=... scripts/add-demo-camera.sh http://localhost:8080
//   cd e2e && npm ci && npx playwright install chromium
//   ADMIN_PASSWORD=... BASE_URL=http://localhost:8080 npx playwright test
const inCI = Boolean(process.env.CI);

export default defineConfig({
  testDir: "./tests",
  // One test after another. There is only one demo camera, and a test that turns it
  // would disturb the others.
  workers: 1,
  timeout: 90_000,
  expect: { timeout: 10_000 },
  forbidOnly: inCI,
  retries: inCI ? 2 : 0,
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    ...devices["Desktop Chrome"],
    // The full browser instead of the smaller "headless shell". Both can play H.264.
    channel: "chromium",
    baseURL: process.env.BASE_URL || "http://localhost:8080",
    // The tests should not depend on the language and time zone of the computer.
    locale: "en-GB",
    timezoneId: "Europe/Tallinn",
    trace: "retain-on-failure",
    screenshot: "only-on-failure"
  },
  projects: [
    // Runs first, because logging out could end the other sessions of the user as well.
    { name: "login", testMatch: "login.spec.ts" },
    // Logs in once. All other tests start with this login.
    { name: "setup", testMatch: "login.setup.ts" },
    {
      name: "app",
      testIgnore: ["login.spec.ts", "login.setup.ts"],
      dependencies: ["setup"],
      use: { storageState: STATE_FILE }
    }
  ]
});
