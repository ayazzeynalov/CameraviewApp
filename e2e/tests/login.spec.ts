import { credentials, LOGIN_TIMEOUT, signIn } from "./support/login";
import { expect, PREFETCH_WITHOUT_LOGIN, test } from "./support/test";

const PROTECTED_PAGES = ["/", "/dashboard", "/cameras/new", "/cameras/1", "/cameras/1/edit"];

for (const path of PROTECTED_PAGES) {
  test(`without a login, ${path} leads to the login page`, async ({ page }) => {
    await page.goto(path);
    await expect(page).toHaveURL(/\/login$/);
    await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
  });
}

// Only one wrong attempt in the whole suite: the server slows down after several of them.
test("a wrong password shows an error", async ({ page, consoleErrors }) => {
  // The browser reports every refused request.
  consoleErrors.expect(/status of 401 .*\/api\/auth\/login/);

  await page.goto("/login");
  await page.getByLabel("Username").fill(credentials().username);
  await page.getByLabel("Password").fill("not-the-password");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page.getByText("Invalid username or password")).toBeVisible({
    timeout: LOGIN_TIMEOUT
  });
  await expect(page).toHaveURL(/\/login$/);
  await page.goto("/dashboard");
  await expect(page).toHaveURL(/\/login$/);
});

test("signing in opens the dashboard, logging out closes it", async ({
  page,
  context,
  consoleErrors
}) => {
  // After logging out, the API refuses the pages that are still open.
  consoleErrors.expect(/status of 401 .*\/api\//);
  consoleErrors.expect(PREFETCH_WITHOUT_LOGIN);

  await signIn(page);
  const heading = page.getByRole("heading", { name: "Camera Health Overview" });
  await expect(heading).toBeVisible();
  await page.reload();
  await expect(heading).toBeVisible();

  const secondTab = await context.newPage();
  await secondTab.goto("/cameras/new");
  await expect(secondTab.getByRole("button", { name: "Add Camera" })).toBeVisible();

  await page.getByRole("navigation").getByRole("link", { name: "Add Camera" }).click();
  await expect(page).toHaveURL(/\/cameras\/new$/);
  await page.getByRole("button", { name: "Logout" }).click();
  await expect(page).toHaveURL(/\/login$/);

  // The "back" button must not bring the dashboard back.
  await page.goBack();
  await expect(page).toHaveURL(/\/login$/);
  await expect(heading).toBeHidden();
  for (const path of PROTECTED_PAGES) {
    await page.goto(path);
    await expect(page).toHaveURL(/\/login$/);
  }
  await secondTab.reload();
  await expect(secondTab).toHaveURL(/\/login$/);
  expect((await page.request.get("/api/cameras")).status(), "the API without a login").toBe(401);
});

test("a copy of the login is worth nothing after logging out", async ({
  page,
  browser,
  consoleErrors
}) => {
  // Remove this line when the server ends the session itself.
  test.fixme(true, "Logging out only deletes the cookie in the browser so far.");
  consoleErrors.expect(PREFETCH_WITHOUT_LOGIN);

  await signIn(page);
  const copy = await page.context().storageState();
  await page.getByRole("button", { name: "Logout" }).click();
  await expect(page).toHaveURL(/\/login$/);

  const elsewhere = await browser.newContext({ storageState: copy });
  const otherPage = await elsewhere.newPage();
  await otherPage.goto("/dashboard");
  await expect(otherPage).toHaveURL(/\/login$/);
  await elsewhere.close();
});
