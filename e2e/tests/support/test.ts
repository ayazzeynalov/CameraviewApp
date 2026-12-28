import { test as base } from "@playwright/test";

export { expect } from "@playwright/test";

// Next.js loads linked pages in advance. If the login has ended in the meantime, such a
// request is sent on to the login page, which has no answer for it. Nobody notices.
export const PREFETCH_WITHOUT_LOGIN = /status of 404 .*\/login\?_rsc=/;

/** Collects the errors in the browser console. A test names the ones it expects. */
export class ConsoleErrors {
  readonly seen: string[] = [];
  private readonly expected: RegExp[] = [];

  expect(pattern: RegExp): void {
    this.expected.push(pattern);
  }

  unexpected(): string[] {
    return this.seen.filter((error) => !this.expected.some((pattern) => pattern.test(error)));
  }
}

export const test = base.extend<{ consoleErrors: ConsoleErrors }>({
  // Active in every test, so all normal use is covered without a test of its own.
  consoleErrors: [
    async ({ context }, use) => {
      const errors = new ConsoleErrors();
      context.on("console", (message) => {
        if (message.type() === "error") {
          errors.seen.push(`${message.text()} ${message.location().url}`);
        }
      });
      context.on("weberror", (error) => errors.seen.push(`Uncaught ${error.error()}`));

      await use(errors);
      base.expect(errors.unexpected(), "errors in the browser console").toEqual([]);
    },
    { auto: true }
  ]
});
