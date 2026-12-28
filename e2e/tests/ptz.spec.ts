import type { Locator } from "@playwright/test";

import { openDemoCamera } from "./support/cameras";
import { expect, test } from "./support/test";
import {
  changedShare,
  currentTime,
  type Picture,
  takePicture,
  VIDEO_TIMEOUT,
  waitForLiveVideo
} from "./support/video";

// Measured with the demo camera: in two minutes, the visitor and the clouds never changed
// more than 0.09 of the picture. One step of the camera changed between 0.67 and 0.94.
const MOVED = 0.35;

// Everything below the bar with the clock.
const SCENE = { x: 0, y: 0.07, width: 1, height: 0.93 };

function takeScene(video: Locator): Promise<Picture> {
  return takePicture(video, SCENE, 160, 84);
}

/** The picture arrives a few seconds late, so wait until an earlier movement is over. */
async function pictureAtRest(video: Locator): Promise<Picture> {
  let last = await takeScene(video);
  let lastTime = await currentTime(video);
  await expect
    .poll(
      async () => {
        // Two pictures of the same moment are always alike, so let the video move on first.
        const time = await currentTime(video);
        if (time < lastTime + 1) {
          return 1;
        }
        const previous = last;
        last = await takeScene(video);
        lastTime = time;
        return changedShare(previous, last);
      },
      { timeout: VIDEO_TIMEOUT }
    )
    .toBeLessThan(MOVED / 2);
  return last;
}

const PAIRS = [
  { there: "Left", thereDone: "Moved left.", back: "Right", backDone: "Moved right." },
  { there: "Up", thereDone: "Moved up.", back: "Down", backDone: "Moved down." },
  { there: "Zoom In", thereDone: "Zoomed in.", back: "Zoom Out", backDone: "Zoomed out." }
];

test("the camera turns and zooms", async ({ page }) => {
  test.slow();
  await openDemoCamera(page);
  const video = await waitForLiveVideo(page);

  async function press(button: string, answer: string): Promise<{ pictureChanged: boolean }> {
    const before = await pictureAtRest(video);
    await page.getByRole("button", { name: button, exact: true }).click();
    await expect(page.getByRole("status").filter({ hasText: answer })).toBeVisible();
    const pictureChanged = await expect
      .poll(async () => changedShare(before, await takeScene(video)), { timeout: VIDEO_TIMEOUT })
      .toBeGreaterThan(MOVED)
      .then(
        () => true,
        () => false
      );
    return { pictureChanged };
  }

  await test.step("without a command the picture stays", async () => {
    const before = await pictureAtRest(video);
    const start = await currentTime(video);
    await expect
      .poll(() => currentTime(video), { timeout: VIDEO_TIMEOUT })
      .toBeGreaterThan(start + 5);
    expect(changedShare(before, await takeScene(video))).toBeLessThan(MOVED);
  });

  for (const { there, thereDone, back, backDone } of PAIRS) {
    await test.step(`${there} and ${back}`, async () => {
      const first = await press(there, thereDone);
      expect(await press(back, backDone), back).toEqual({ pictureChanged: true });

      // Somebody may have left the camera at the end of its range, where the first step
      // changes nothing. After the step back there is room for it.
      if (!first.pictureChanged) {
        expect(await press(there, thereDone), there).toEqual({ pictureChanged: true });
      }
    });
  }
});
