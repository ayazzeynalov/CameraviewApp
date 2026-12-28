import { openDemoCamera } from "./support/cameras";
import { expect, test } from "./support/test";

// The application has no way to delete a single snapshot, so each run leaves one picture
// of the demo camera behind.
test("a snapshot is taken, listed and shown", async ({ page, consoleErrors }) => {
  // The server may forbid all scripts in the tab with the file. That also stops the ones
  // Playwright uses to record what happened, and the browser reports it.
  consoleErrors.expect(/^Blocked script execution .*\/snapshots\/\d+\/file/);

  await openDemoCamera(page);
  const counter = page.getByText(/^\d+ saved snapshots?$/);
  const count = async () => Number.parseInt(await counter.innerText(), 10);
  const before = await count();

  await page.getByRole("button", { name: "Take Snapshot" }).click();
  // Not exactly one more: the motion detector may take a picture at the same time.
  await expect.poll(count, { timeout: 30_000 }).toBeGreaterThan(before);

  // The newest one comes first.
  const picture = page.getByRole("img", { name: /^Snapshot / }).first();
  await picture.scrollIntoViewIfNeeded();
  await expect
    .poll(() => picture.evaluate((image: HTMLImageElement) => [image.naturalWidth, image.naturalHeight]))
    .toEqual([640, 360]);

  const [fullPicture] = await Promise.all([page.waitForEvent("popup"), picture.click()]);
  await fullPicture.waitForURL(/\/snapshots\/\d+\/file$/);

  // The list of cameras shows the newest picture as well.
  const card = page.getByRole("article").filter({ hasText: "Front Door (demo)" }).first();
  await page.goto("/dashboard");
  await expect
    .poll(() => card.locator("img").evaluate((image: HTMLImageElement) => image.naturalWidth))
    .toBe(640);

  // The long file name must not push the other texts out of the narrow list.
  const activity = page.getByRole("region", { name: "Recent Activity" });
  await expect(activity).toContainText("Snapshot created for camera");
  const width = await activity.evaluate((list) => ({ text: list.scrollWidth, list: list.clientWidth }));
  expect(width.text, "width of the activity").toBeLessThanOrEqual(width.list);
});
