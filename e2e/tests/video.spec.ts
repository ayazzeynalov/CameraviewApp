import { openDemoCamera } from "./support/cameras";
import { expect, test } from "./support/test";
import {
  currentTime,
  secondsBehind,
  takePicture,
  VIDEO_TIMEOUT,
  waitForLiveVideo
} from "./support/video";

// The camera writes the time into the upper right corner: white digits on a dark bar.
const CLOCK = { x: 0.75, y: 0, width: 0.25, height: 0.06 };

test("the demo camera shows live video", async ({ page }) => {
  await openDemoCamera(page);
  const video = await waitForLiveVideo(page);

  await test.step("the frames have a size", async () => {
    const size = await video.evaluate((element: HTMLVideoElement) => [
      element.videoWidth,
      element.videoHeight
    ]);
    expect(size).toEqual([640, 360]);
  });

  await test.step("the video moves on", async () => {
    const start = await currentTime(video);
    await expect
      .poll(() => currentTime(video), { timeout: VIDEO_TIMEOUT })
      .toBeGreaterThan(start + 2);
  });

  await test.step("the clock in the picture changes", async () => {
    const clock = () => takePicture(video, CLOCK, 160, 22);
    const before = await clock();
    // Without this, two black pictures with a little noise could pass as well.
    expect(Math.max(...before.pixels), "bright digits").toBeGreaterThan(180);
    expect(Math.min(...before.pixels), "dark background").toBeLessThan(60);

    // One changed digit is clearly more than ten pixels, compression alone changes none
    // of them this much.
    await expect
      .poll(
        async () => {
          const now = await clock();
          return now.pixels.filter((value, index) => Math.abs(value - before.pixels[index]) > 80).length;
        },
        { timeout: VIDEO_TIMEOUT }
      )
      .toBeGreaterThan(10);
  });
});

test("after an interruption the video returns to the present", async ({ page }) => {
  await openDemoCamera(page);
  const video = await waitForLiveVideo(page);

  await video.evaluate((element: HTMLVideoElement) => element.pause());
  await expect.poll(() => secondsBehind(video), { timeout: VIDEO_TIMEOUT }).toBeGreaterThan(8);
  await video.evaluate((element: HTMLVideoElement) => element.play());
  await expect.poll(() => secondsBehind(video), { timeout: VIDEO_TIMEOUT }).toBeLessThan(4);
});
