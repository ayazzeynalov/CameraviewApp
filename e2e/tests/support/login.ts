import path from "node:path";

import { expect, type Page } from "@playwright/test";

export const STATE_FILE = path.join(__dirname, "../../.auth/state.json");
// Checking a password is slow on purpose, and on a busy computer even more so.
export const LOGIN_TIMEOUT = 30_000;
export const NO_LOGIN = { cookies: [], origins: [] };

export function credentials(): { username: string; password: string } {
  const password = process.env.ADMIN_PASSWORD;
  if (!password) {
    throw new Error("Set ADMIN_PASSWORD to the password of the dashboard.");
  }
  return { username: process.env.ADMIN_USERNAME || "admin", password };
}

export async function signIn(page: Page): Promise<void> {
  const { username, password } = credentials();
  await page.goto("/login");
  await page.getByLabel("Username").fill(username);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/dashboard$/, { timeout: LOGIN_TIMEOUT });
}
