import type { Locator } from "@playwright/test";

import { cameraCard, test } from "./support/cameras";
import { expect } from "./support/test";

// The host exists, but nothing answers on this port.
const SILENT_SOURCE = "rtsp://demo-camera:9/none";
// The console error for a camera without a picture.
const NO_VIDEO = /status of (404|500) .*\/hls\/camera-\d+\//;

// The browser shows its own hint next to an invalid field, which is not part of the page.
async function expectBrowserHint(field: Locator): Promise<void> {
  await expect(field).toBeFocused();
  expect(await field.evaluate((input: HTMLInputElement) => input.validationMessage)).not.toBe("");
}

test("a camera can be added, changed and deleted", async ({ page, cameraName, consoleErrors }) => {
  consoleErrors.expect(NO_VIDEO);
  const newName = `${cameraName} (garden)`;

  await test.step("add", async () => {
    await page.goto("/dashboard");
    await page.getByRole("navigation").getByRole("link", { name: "Add Camera" }).click();
    await page.getByLabel("Camera Name").fill(cameraName);
    await page.getByLabel("Room / Area").fill("Garage");
    await page.getByLabel("Source URL").fill(SILENT_SOURCE);
    await page.getByRole("button", { name: "Add Camera" }).click();

    await expect(page).toHaveURL(/\/cameras\/\d+$/);
    await expect(page.getByRole("heading", { name: cameraName })).toBeVisible();
    await expect(page.getByLabel("Camera status Offline")).toBeVisible();
    await expect(page.getByText(`Camera '${cameraName}' was created`)).toBeVisible();
    await expect(page.getByRole("status").filter({ hasText: "No signal" })).toBeVisible({
      timeout: 40_000
    });
  });

  await test.step("change", async () => {
    await page.getByRole("link", { name: "Edit", exact: true }).click();
    await expect(page.getByLabel("Camera Name")).toHaveValue(cameraName);
    await expect(page.getByLabel("Room / Area")).toHaveValue("Garage");
    // The address can contain a password, so it is never shown again.
    await expect(page.getByLabel("Source URL")).toHaveValue("");

    await page.getByLabel("Camera Name").fill(newName);
    await page.getByLabel("Room / Area").fill("Garden");
    await page.getByRole("button", { name: "Save Changes" }).click();

    await expect(page).toHaveURL(/\/cameras\/\d+$/);
    await expect(page.getByRole("heading", { name: newName })).toBeVisible();
  });

  await test.step("find it on the dashboard", async () => {
    await page.goto("/dashboard");
    await page.getByLabel("Search cameras").fill(cameraName);
    await expect(page.getByRole("link", { name: "Open Camera" })).toHaveCount(1);
    await expect(cameraCard(page, newName)).toContainText("Garden");
  });

  await test.step("delete", async () => {
    await cameraCard(page, newName).getByRole("link", { name: "Settings" }).click();
    const deleteButton = page.getByRole("button", { name: "Delete Camera" });

    page.once("dialog", (dialog) => dialog.dismiss());
    await deleteButton.click();
    await expect(deleteButton).toBeEnabled();
    await expect(page).toHaveURL(/\/edit$/);

    let question = "";
    page.once("dialog", (dialog) => {
      question = dialog.message();
      return dialog.accept();
    });
    await deleteButton.click();
    await expect(page).toHaveURL(/\/dashboard$/);
    expect(question).toContain(newName);

    await expect(page.getByText(`Camera '${newName}' was deleted`)).toBeVisible();
    await expect(cameraCard(page, newName)).toHaveCount(0);
  });
});

test("the form says what is missing or wrong", async ({ page, cameraName }) => {
  const name = page.getByLabel("Camera Name");
  const room = page.getByLabel("Room / Area");
  const source = page.getByLabel("Source URL");
  const port = page.getByLabel("ONVIF Port");
  const submit = page.getByRole("button", { name: "Add Camera" });

  await page.goto("/cameras/new");
  await submit.click();
  await expectBrowserHint(name);

  await name.fill("   ");
  await room.fill("Garage");
  await source.fill(SILENT_SOURCE);
  await submit.click();
  await expect(page.getByText("Camera name and room are required.")).toBeVisible();

  await name.fill(cameraName);
  await source.fill("   ");
  await submit.click();
  await expect(page.getByText("Camera source URL is required for a new camera.")).toBeVisible();

  // The wrong field is in a part of the form that is closed again.
  const advanced = page.getByText("Advanced ONVIF Settings");
  await source.fill(SILENT_SOURCE);
  await advanced.click();
  await port.fill("70000");
  await advanced.click();
  await expect(port).toBeHidden();
  await submit.click();
  await expect(port).toBeVisible();
  await expectBrowserHint(port);

  await page.goto("/dashboard");
  await expect(page.getByRole("heading", { name: "Recent Activity" })).toBeVisible();
  await expect(cameraCard(page, cameraName)).toHaveCount(0);
});

test("a very long name is limited and fits on a phone", async ({ page, cameraName, consoleErrors }) => {
  consoleErrors.expect(NO_VIDEO);
  await page.goto("/cameras/new");
  // Typed like a person does, because only then the limit of the field applies.
  await page.getByLabel("Camera Name").pressSequentially(cameraName.padEnd(130, "x"));
  await page.getByLabel("Room / Area").fill("Garage");
  await page.getByLabel("Source URL").fill(SILENT_SOURCE);
  await page.getByRole("button", { name: "Add Camera" }).click();

  await expect(page).toHaveURL(/\/cameras\/\d+$/);
  const longestName = cameraName.padEnd(120, "x");
  await expect(page.getByRole("heading", { name: longestName, exact: true })).toBeVisible();

  await page.setViewportSize({ width: 360, height: 740 });
  const width = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(width, "width of the page").toBeLessThanOrEqual(360);
});

test("a camera that does not exist is explained", async ({ page, consoleErrors }) => {
  consoleErrors.expect(/status of 404 .*\/api\//);
  await page.goto("/cameras/99999999");
  await expect(page.getByText("Camera not found")).toBeVisible();
});
