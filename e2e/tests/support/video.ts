import { expect, type Locator, type Page } from "@playwright/test";

/** A part of the video picture, as shares of its width and height. */
type Area = { x: number; y: number; width: number; height: number };

/** Brightness (0 to 255) of every pixel of a picture, row by row. */
export type Picture = { width: number; height: number; pixels: number[] };

// The video can stop for a few seconds when the computer is busy.
export const VIDEO_TIMEOUT = 30_000;

/** Waits until the player is running and returns the video element. */
export async function waitForLiveVideo(page: Page): Promise<Locator> {
  const canPlay = await page.evaluate(() =>
    MediaSource.isTypeSupported('video/mp4; codecs="avc1.42c01f"')
  );
  expect(canPlay, "this browser cannot play H.264, see the channel in playwright.config.ts").toBe(true);

  // The first viewer makes the media server contact the camera, which takes a moment.
  await expect(page.getByRole("status").filter({ hasText: /^Live$/ })).toBeVisible({ timeout: 40_000 });
  return page.locator("video");
}

export async function currentTime(video: Locator): Promise<number> {
  return video.evaluate((element: HTMLVideoElement) => element.currentTime);
}

/** How far the picture is behind the newest one that the server offers. */
export async function secondsBehind(video: Locator): Promise<number> {
  return video.evaluate(
    (element: HTMLVideoElement) => element.seekable.end(element.seekable.length - 1) - element.currentTime
  );
}

/** Draws a part of the current video frame on a canvas of the given size. */
export async function takePicture(video: Locator, area: Area, width: number, height: number): Promise<Picture> {
  const pixels = await video.evaluate(
    (element: HTMLVideoElement, { area, width, height }) => {
      const canvas = document.createElement("canvas");
      canvas.width = width;
      canvas.height = height;
      const context = canvas.getContext("2d")!;
      context.drawImage(
        element,
        area.x * element.videoWidth,
        area.y * element.videoHeight,
        area.width * element.videoWidth,
        area.height * element.videoHeight,
        0,
        0,
        width,
        height
      );
      const { data } = context.getImageData(0, 0, width, height);
      return Array.from({ length: width * height }, (_, index) =>
        Math.round((data[index * 4] + data[index * 4 + 1] + data[index * 4 + 2]) / 3)
      );
    },
    { area, width, height }
  );
  return { width, height, pixels };
}

/**
 * How much of the picture is different, from 0 to 1. The picture is divided into tiles,
 * and a tile counts when more than 5 % of its pixels changed visibly. A person who walks
 * by changes a few tiles, a camera that turns changes most of them.
 */
export function changedShare(before: Picture, after: Picture): number {
  const columns = 10;
  const rows = 7;
  const changedPixels = new Array<number>(columns * rows).fill(0);

  before.pixels.forEach((value, index) => {
    if (Math.abs(value - after.pixels[index]) > 15) {
      const column = Math.floor(((index % before.width) * columns) / before.width);
      const row = Math.floor((Math.floor(index / before.width) * rows) / before.height);
      changedPixels[row * columns + column] += 1;
    }
  });

  const tileSize = before.pixels.length / changedPixels.length;
  return changedPixels.filter((count) => count > tileSize * 0.05).length / changedPixels.length;
}
