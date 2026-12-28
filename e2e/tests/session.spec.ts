import { expect, PREFETCH_WITHOUT_LOGIN, test } from "./support/test";

test("a login that is no longer valid leads back to the login page", async ({
  page,
  context,
  consoleErrors
}) => {
  consoleErrors.expect(/status of 401 .*\/api\//);
  consoleErrors.expect(PREFETCH_WITHOUT_LOGIN);

  // Whatever the login consists of, the server does not know these values.
  const cookies = await context.cookies();
  await context.addCookies(cookies.map((cookie) => ({ ...cookie, value: "no-longer-valid" })));

  await page.goto("/dashboard");
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
});
