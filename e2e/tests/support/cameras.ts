import { randomUUID } from "node:crypto";

import type { Locator, Page } from "@playwright/test";

import { expect, test as base } from "./test";

export const DEMO_CAMERA = "Front Door (demo)";

export function cameraCard(page: Page, name: string): Locator {
  return page.getByRole("article").filter({ has: page.getByRole("heading", { name, exact: true }) });
}

export async function openDemoCamera(page: Page): Promise<void> {
  await page.goto("/dashboard");
  await cameraCard(page, DEMO_CAMERA).getByRole("link", { name: "Open Camera" }).click();
  await expect(page.getByRole("heading", { name: DEMO_CAMERA })).toBeVisible();
}

/** Asks the API directly, so that the cleanup also works when a page is broken. */
async function deleteCameras(page: Page, origin: string, namePrefix: string): Promise<void> {
  const response = await page.request.get("/api/cameras");
  await expect(response, "list of cameras for the cleanup").toBeOK();

  const cameras: { id: number; name: string }[] = await response.json();
  for (const camera of cameras.filter(({ name }) => name.startsWith(namePrefix))) {
    // A browser sends the origin with every change, and the server may insist on it.
    const answer = await page.request.delete(`/api/cameras/${camera.id}`, { headers: { origin } });
    await expect(answer, `cleanup of "${camera.name}"`).toBeOK();
  }
}

export const test = base.extend<{ cameraName: string }>({
  // A name nobody else uses. Every camera whose name starts with it is deleted after the
  // test, also when the test failed.
  cameraName: async ({ page, baseURL }, use) => {
    const name = `Test camera ${randomUUID().slice(0, 8)}`;
    await use(name);
    await deleteCameras(page, new URL(baseURL!).origin, name);
  }
});
