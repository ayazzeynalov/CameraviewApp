import { expect, test as setup } from "@playwright/test";

import { cameraCard, DEMO_CAMERA } from "./support/cameras";
import { signIn, STATE_FILE } from "./support/login";

setup("sign in once for all other tests", async ({ page }) => {
  await signIn(page);
  await expect(
    cameraCard(page, DEMO_CAMERA),
    "the demo camera is missing, run scripts/add-demo-camera.sh first"
  ).toBeVisible();
  await page.context().storageState({ path: STATE_FILE });
});
