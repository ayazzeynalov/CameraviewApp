import type { Locator, Page } from "@playwright/test";

import { cameraCard, DEMO_CAMERA, openDemoCamera } from "./support/cameras";
import { NO_LOGIN } from "./support/login";
import { expect, test } from "./support/test";
import { waitForLiveVideo } from "./support/video";

const PHONE = { width: 360, height: 740 };

test.use({ viewport: PHONE, isMobile: true, hasTouch: true });

async function expectNoSidewaysScrolling(page: Page): Promise<void> {
  const width = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(width, "width of the page").toBeLessThanOrEqual(PHONE.width);
}

/** The element can be scrolled to, is fully on the screen and nothing covers it. */
async function expectReachable(...elements: Locator[]): Promise<void> {
  for (const element of elements) {
    await element.tap({ trial: true });
    await expect(element).toBeInViewport({ ratio: 1 });
  }
}

test.describe("without a login", () => {
  test.use({ storageState: NO_LOGIN });

  test("the login page fits on a phone", async ({ page }) => {
    await page.goto("/login");
    await expectReachable(
      page.getByLabel("Username"),
      page.getByLabel("Password"),
      page.getByRole("button", { name: "Sign in" })
    );
    await expectNoSidewaysScrolling(page);
  });
});

test("the dashboard fits on a phone", async ({ page }) => {
  await page.goto("/dashboard");
  const card = cameraCard(page, DEMO_CAMERA);
  await expectReachable(
    page.getByRole("button", { name: "Refresh" }),
    page.getByRole("button", { name: "Logout" }),
    page.getByRole("banner").getByRole("link", { name: "Add Camera" }).first(),
    page.getByLabel("Search cameras"),
    card.getByRole("link", { name: "Open Camera" }),
    card.getByRole("link", { name: "Settings" })
  );
  await expectNoSidewaysScrolling(page);
});

test("the camera page fits on a phone and starts at the top", async ({ page }) => {
  await openDemoCamera(page);
  // The dashboard was scrolled down to the camera. The new page has to start at the top.
  const video = await waitForLiveVideo(page);
  await expect(page.getByRole("heading", { name: DEMO_CAMERA })).toBeInViewport({ ratio: 1 });
  await expect(video).toBeInViewport({ ratio: 1 });

  const buttons = ["Up", "Down", "Left", "Right", "Zoom In", "Zoom Out", "Take Snapshot"];
  await expectReachable(
    ...buttons.map((name) => page.getByRole("button", { name, exact: true })),
    page.getByRole("link", { name: "Edit", exact: true })
  );
  await expectNoSidewaysScrolling(page);
});

test("the camera form fits on a phone", async ({ page }) => {
  await page.goto("/cameras/new");
  await page.getByText("Advanced ONVIF Settings").tap();
  await expectReachable(
    page.getByLabel("Camera Name"),
    page.getByLabel("Source URL"),
    page.getByLabel("ONVIF Password"),
    page.getByRole("button", { name: "Add Camera" })
  );
  await expectNoSidewaysScrolling(page);
});
