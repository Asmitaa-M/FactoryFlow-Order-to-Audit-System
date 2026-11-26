import { Browser, expect, Page } from "@playwright/test";

export const PASSWORD = process.env.SEED_DEMO_PASSWORD!;
export const MOBILE = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true };
export const problems: string[] = [];

export async function signIn(browser: Browser, username: string, options: object = { viewport: { width: 1366, height: 900 } }): Promise<Page> {
  const context = await browser.newContext({ baseURL: "http://127.0.0.1:3100", acceptDownloads: true, ...options });
  const page = await context.newPage();
  page.on("pageerror", (e) => problems.push(`${username}: ${e.message}`));
  page.on("response", (r) => { if (r.status() >= 500) problems.push(`${username}: ${r.status()} ${r.url()}`); });
  await page.goto("/login");
  await page.getByLabel("Username").fill(username);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
  return page;
}

export async function confirm(page: Page, button: string, reason?: string) {
  await page.getByRole("button", { name: button, exact: true }).click();
  const dialog = page.getByRole("dialog");
  if (reason) await dialog.getByLabel("Reason").fill(reason);
  await dialog.getByRole("button", { name: "Confirm" }).click();
}

export const nav = (page: Page, name: string) => page.getByRole("navigation", { name: "Main" }).getByRole("link", { name, exact: true }).click();

export async function placeOrder(page: Page, customer: string, quantity: string) {
  await page.goto("/orders/new");
  await page.getByLabel("Customer", { exact: true }).selectOption({ label: customer });
  await page.getByLabel("Product", { exact: true }).selectOption({ label: "Murukku 200 g" });
  await page.getByLabel("Quantity").fill(quantity);
}
