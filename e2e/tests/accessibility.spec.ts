import { AxeBuilder } from "@axe-core/playwright";
import type { Locator, Page } from "@playwright/test";

import { cameraCard, DEMO_CAMERA, openDemoCamera } from "./support/cameras";
import { NO_LOGIN } from "./support/login";
import { expect, test } from "./support/test";
import { waitForLiveVideo } from "./support/video";

async function expectNoSeriousViolations(page: Page): Promise<void> {
  const { violations } = await new AxeBuilder({ page }).analyze();
  const serious = violations
    .filter(({ impact }) => impact === "serious" || impact === "critical")
    .map(({ id, help, nodes }) => ({ id, help, elements: nodes.map(({ target }) => target.join(" ")) }));
  expect(serious).toEqual([]);
}

async function pressTabUntilFocused(page: Page, target: Locator): Promise<void> {
  for (let presses = 0; presses < 30; presses += 1) {
    await page.keyboard.press("Tab");
    if (await target.evaluate((element) => element === document.activeElement)) {
      return;
    }
  }
  throw new Error("The element cannot be reached with the Tab key.");
}

/** Compares pictures, so it does not matter how the focus is drawn. */
async function expectVisibleFocus(page: Page, target: Locator): Promise<void> {
  await expect(target).toBeFocused();
  const box = (await target.boundingBox())!;
  const clip = { x: box.x - 6, y: box.y - 6, width: box.width + 12, height: box.height + 12 };
  const focused = await page.screenshot({ clip, animations: "disabled" });
  await target.evaluate((element: HTMLElement) => element.blur());
  const normal = await page.screenshot({ clip, animations: "disabled" });
  expect(focused.equals(normal), "the focused element looks like any other").toBe(false);
  await target.focus();
}

test.describe("login page", () => {
  test.use({ storageState: NO_LOGIN });

  test("has no serious accessibility violations", async ({ page }) => {
    await page.goto("/login");
    await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
    await expectNoSeriousViolations(page);
  });

  test("can be used with the keyboard", async ({ page, consoleErrors }) => {
    // Refused on purpose without asking the server, to save a login attempt.
    consoleErrors.expect(/ERR_FAILED .*\/api\/auth\/login/);
    let sent: unknown;
    await page.route("**/api/auth/login", (route) => {
      sent = route.request().postDataJSON();
      return route.abort();
    });

    await page.goto("/login");
    await pressTabUntilFocused(page, page.getByLabel("Username"));
    await page.keyboard.press("ControlOrMeta+a");
    await page.keyboard.type("somebody");
    await page.keyboard.press("Tab");
    await page.keyboard.type("something");
    await page.keyboard.press("Tab");
    await page.keyboard.press("Space");
    await expect(page.getByRole("checkbox", { name: "Stay signed in" })).toBeChecked();
    await page.keyboard.press("Tab");
    await expectVisibleFocus(page, page.getByRole("button", { name: "Sign in" }));
    await page.keyboard.press("Enter");

    // The error is announced by a screen reader.
    await expect(page.getByRole("alert").filter({ hasText: "Login failed" })).toBeVisible();
    expect(sent).toMatchObject({ username: "somebody", password: "something", stay_signed_in: true });
  });
});

test("the dashboard has no serious accessibility violations", async ({ page }) => {
  await page.goto("/dashboard");
  await expect(cameraCard(page, DEMO_CAMERA)).toBeVisible();
  await expectNoSeriousViolations(page);
});

test("the camera page has no serious accessibility violations", async ({ page }) => {
  await openDemoCamera(page);
  await waitForLiveVideo(page);
  await expectNoSeriousViolations(page);
});

test("the camera form has no serious accessibility violations", async ({ page }) => {
  await page.goto("/cameras/new");
  await page.getByText("Advanced ONVIF Settings").click();
  await expect(page.getByLabel("ONVIF Host")).toBeVisible();
  await expectNoSeriousViolations(page);
});

test("a camera can be opened from the dashboard with the keyboard", async ({ page }) => {
  await page.goto("/dashboard");
  const openCamera = cameraCard(page, DEMO_CAMERA).getByRole("link", { name: "Open Camera" });
  await expect(openCamera).toBeVisible();

  await pressTabUntilFocused(page, page.getByRole("button", { name: "Logout" }));
  await expectVisibleFocus(page, page.getByRole("button", { name: "Logout" }));
  await pressTabUntilFocused(page, openCamera);
  await expectVisibleFocus(page, openCamera);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: DEMO_CAMERA })).toBeVisible();
});
