/**
 * The benchmark scenario performed entirely through the browser on a freshly seeded database,
 * then verified against the database with scripts/verify_benchmark.py. Tests run in order.
 */
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import path from "node:path";
import { Browser, expect, Page, test } from "@playwright/test";

const PASSWORD = process.env.SEED_DEMO_PASSWORD!;
const SHOTS = path.resolve(__dirname, "../../docs/screenshots");
const MOBILE = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true };
const problems: string[] = [];

test.describe.configure({ mode: "serial" });

async function signIn(browser: Browser, username: string, options: object = { viewport: { width: 1366, height: 900 } }): Promise<Page> {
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

async function confirm(page: Page, button: string, reason?: string) {
  await page.getByRole("button", { name: button, exact: true }).click();
  const dialog = page.getByRole("dialog");
  if (reason) await dialog.getByLabel("Reason").fill(reason);
  await dialog.getByRole("button", { name: "Confirm" }).click();
}

const shot = (page: Page, name: string) => page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true });
const nav = (page: Page, name: string) => page.getByRole("navigation", { name: "Main" }).getByRole("link", { name, exact: true }).click();

async function placeOrder(page: Page, customer: string, quantity: string) {
  await page.goto("/orders/new");
  await page.getByLabel("Customer", { exact: true }).selectOption({ label: customer });
  await page.getByLabel("Product", { exact: true }).selectOption({ label: "Murukku 200 g" });
  await page.getByLabel("Quantity").fill(quantity);
}

test.afterEach(() => expect(problems, "no page errors or server errors").toEqual([]));

test("login rejects a wrong password and protects pages", async ({ page }) => {
  await page.goto("/orders");
  await expect(page).toHaveURL(/\/login$/);
  await page.getByLabel("Username").fill("admin");
  await page.getByLabel("Password").fill("not-the-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Invalid username or password" })).toBeVisible();
});

test("each role sees only its own navigation", async ({ browser }) => {
  const expectations: [string, string[], string[]][] = [
    ["salesman_a", ["New order", "My sales"], ["Stock", "Invoices", "Masters"]],
    ["production", ["New run", "Stock"], ["Invoices", "Payments", "Masters"]],
    ["auditor", ["Reports", "Audit trail"], ["New order", "New run", "Masters"]],
    ["owner", ["Reports", "Stock"], ["New order", "Masters"]],
    ["admin", ["Masters", "Payments"], ["New run"]],
  ];
  for (const [user, visible, hidden] of expectations) {
    const page = await signIn(browser, user);
    const menu = page.getByRole("navigation", { name: "Main" });
    for (const name of visible) await expect(menu.getByRole("link", { name, exact: true })).toBeVisible();
    for (const name of hidden) await expect(menu.getByRole("link", { name, exact: true })).toHaveCount(0);
    if (user === "salesman_a") {
      await page.goto("/stock");
      await expect(page.getByText("You do not have permission to view this page.")).toBeVisible();
    }
    await page.context().close();
  }
});

test("step 1: admin records the flour purchase", async ({ browser }) => {
  const page = await signIn(browser, "admin");
  await nav(page, "Purchases");
  await page.getByLabel("Supplier", { exact: true }).selectOption({ label: "Kaveri Agro Mills (demo)" });
  await page.getByLabel("Supplier invoice number").fill("KAM-1001");
  await page.getByLabel("Material").selectOption({ label: "Flour" });
  await page.getByLabel("Quantity").fill("60");
  await page.getByLabel("Rate per unit (₹)").fill("45");
  await page.getByRole("button", { name: "Receive purchase" }).click();
  await expect(page.getByText("received into stock (₹2,700.00)")).toBeVisible();
  await nav(page, "Stock");
  await expect(page.getByTestId("qty-RM-FLOUR")).toHaveText("160 KG");
  await expect(page.getByRole("row", { name: /^Flour 160 KG ₹43\.1/ })).toBeVisible();
  await page.context().close();
});

test("steps 2-4 and 8: production run, variance alerts and stock", async ({ browser }) => {
  const page = await signIn(browser, "production");
  await nav(page, "New run");
  await page.getByLabel("Product", { exact: true }).selectOption({ label: "Murukku 200 g" });
  await page.getByRole("button", { name: "Load BOM plan" }).click();
  const used: [string, string][] = [["Flour", "40"], ["Cooking oil", "10.5"], ["Salt and spice mix", "1.2"], ["200 g pouch", "188"], ["Carton", "9"]];
  for (const [item, value] of used) await page.getByLabel(`${item} actual`).fill(value);
  await page.getByLabel("200 g pouch damaged").fill("6");
  await page.getByLabel("Actual good output").fill("188");
  await page.getByLabel("Labour (₹)").fill("1200");
  await page.getByLabel("Gas / power (₹)").fill("600");
  await confirm(page, "Post production run");

  await expect(page).toHaveURL(/\/production\/\d+$/);
  await expect(page.getByText("Yield variance -6% exceeds the 3% tolerance.")).toBeVisible();
  await expect(page.getByText("Cooking oil consumption variance +5% exceeds the 3% tolerance.")).toBeVisible();
  await expect(page.getByText("Flour consumption variance")).toHaveCount(0);
  await expect(page.getByText("₹5,855.00").first()).toBeVisible();
  await expect(page.getByText("₹31.14").first()).toBeVisible();
  await shot(page, "production-run");

  await nav(page, "Stock");
  for (const [code, value] of [["RM-FLOUR", "120 KG"], ["RM-OIL", "19.5 L"], ["RM-SPICE", "3.8 KG"], ["PK-POUCH200", "306 PCS"], ["PK-CARTON", "21 PCS"], ["FG-MUR200", "238 PKT"]]) {
    await expect(page.getByTestId(`qty-${code}`)).toHaveText(value);
  }
  await expect(page.getByText("Reconciled:")).toBeVisible();
  await page.context().close();
});

test("step 5: salesman A orders from a phone", async ({ browser }) => {
  const page = await signIn(browser, "salesman_a", MOBILE);
  await placeOrder(page, "Retailer A (Tamil Nadu)", "150");
  await expect(page.getByLabel("Price per PKT")).toHaveValue("50.00");
  await expect(page.getByTestId("subtotal")).toHaveText("₹7,500.00");
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "no horizontal page scrolling on a phone").toBeLessThanOrEqual(0);
  await shot(page, "salesman-mobile-order");
  await page.getByRole("button", { name: "Submit order" }).click();
  await expect(page).toHaveURL(/\/orders\/\d+$/);
  await expect(page.getByText("SUBMITTED").first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve" })).toHaveCount(0);
  await page.context().close();
});

test("step 5: admin approves, invoices, downloads the PDF and dispatches", async ({ browser }) => {
  const page = await signIn(browser, "admin");
  await nav(page, "Orders");
  await page.getByRole("row", { name: /Retailer A/ }).getByRole("link").click();
  await confirm(page, "Approve");
  await expect(page.getByText("Order approved and stock reserved.")).toBeVisible();
  await confirm(page, "Generate invoice");
  await expect(page).toHaveURL(/\/invoices\/\d+$/);
  await expect(page.getByText("₹7,875.00").first()).toBeVisible();
  await expect(page.getByText("₹187.50").first()).toBeVisible();

  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("link", { name: "Download PDF" }).click()]);
  expect(download.suggestedFilename()).toMatch(/^INV-\d\d-\d\d-0001\.pdf$/);
  const file = readFileSync(await download.path());
  expect(file.subarray(0, 4).toString()).toBe("%PDF");
  await download.saveAs(`${SHOTS}/../sample-invoice.pdf`);

  await confirm(page, "Dispatch goods");
  await expect(page.getByText("recorded and stock deducted")).toBeVisible();
  await expect(page.getByRole("button", { name: "Dispatch goods" })).toHaveCount(0);
  await shot(page, "invoice");
  await nav(page, "Stock");
  await expect(page.getByTestId("qty-FG-MUR200")).toHaveText("88 PKT");
  await page.context().close();
});

test("step 6: Distributor B's order shows the shortage and is not approved", async ({ browser }) => {
  const salesman = await signIn(browser, "salesman_b", MOBILE);
  await placeOrder(salesman, "Distributor B (Karnataka)", "120");
  await salesman.getByRole("button", { name: "Submit order" }).click();
  await expect(salesman).toHaveURL(/\/orders\/\d+$/);
  await salesman.context().close();

  const page = await signIn(browser, "admin");
  await expect(page.getByText("shortage 32 PKT")).toBeVisible();
  await shot(page, "admin-dashboard");
  await nav(page, "Orders");
  await page.getByRole("row", { name: /Distributor B/ }).getByRole("link").click();
  await expect(page.getByText("Insufficient stock of Murukku 200 g: available 88 PKT, required 120 PKT, shortage 32 PKT.")).toBeVisible();
  await expect(page.getByText("inter-state: IGST")).toBeVisible();
  await expect(page.getByText("₹300.00")).toBeVisible();
  await shot(page, "order-shortage");
  await confirm(page, "Approve");
  await expect(page.getByRole("alert").filter({ hasText: "shortage 32 PKT" }).last()).toBeVisible();
  await expect(page.getByRole("button", { name: "Generate invoice" })).toHaveCount(0);
  await expect(page.getByText("SUBMITTED").first()).toBeVisible();
  await page.context().close();
});

test("step 7: payment of ₹4,000 leaves ₹3,875 outstanding", async ({ browser }) => {
  const page = await signIn(browser, "admin");
  await nav(page, "Payments");
  await page.getByLabel("Customer", { exact: true }).selectOption({ label: "Retailer A" });
  await page.getByLabel("Amount (₹)").fill("4000");
  await page.getByLabel("Reference number").fill("UPI-E2E-1");
  await page.getByRole("button", { name: "Record payment" }).click();
  await expect(page.getByText("for ₹4,000.00 recorded")).toBeVisible();
  await nav(page, "Invoices");
  await expect(page.getByRole("row", { name: /Retailer A/ })).toContainText("₹3,875.00");
  await page.context().close();
});

test("database matches the benchmark after the browser-driven scenario", () => {
  const output = execFileSync("python", [path.resolve(__dirname, "../../scripts/verify_benchmark.py")], {
    env: { ...process.env, DATABASE_URL: process.env.E2E_DATABASE_URL }, encoding: "utf8",
  });
  expect(output).toContain("34 of 34 checks passed.");
});

test("step 9: auditor views and exports reports, read-only", async ({ browser }) => {
  const page = await signIn(browser, "auditor");
  await nav(page, "Reports");
  const expected: [string, string][] = [
    ["Sales register", "₹7,875.00"], ["Customer-wise sales", "₹7,500.00"], ["Product-wise sales", "Murukku 200 g"],
    ["GST outward supply summary", "₹187.50"], ["Purchase register", "₹2,700.00"], ["Stock summary", "Cooking oil"],
    ["Stock movement ledger", "PRODUCTION OUTPUT"], ["Production report", "-6%"], ["Planned vs actual consumption", "+5%"],
    ["Yield and wastage", "YIELD LOSS"], ["Payments and collections", "₹4,000.00"], ["Customer outstanding", "₹3,875.00"],
    ["Outstanding ageing", "₹3,875.00"], ["Product costing", "₹31.14"],
  ];
  for (const [report, value] of expected) {
    await page.getByLabel("Report").selectOption({ label: report });
    await expect(page.getByRole("table")).toContainText(value);
  }
  await shot(page, "report-costing");
  for (const [label, extension] of [["CSV", "csv"], ["Excel", "xlsx"], ["PDF", "pdf"]]) {
    const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("link", { name: `Export ${label}` }).click()]);
    expect(download.suggestedFilename()).toMatch(new RegExp(`^costing_.*\\.${extension}$`));
    expect(readFileSync(await download.path()).length).toBeGreaterThan(100);
  }
  await nav(page, "Payments");
  await expect(page.getByRole("button", { name: "Record payment" })).toHaveCount(0);
  await nav(page, "Audit trail");
  await expect(page.getByRole("table")).toContainText("PRODUCTION POSTED");
  await page.context().close();
});

test("owner and production dashboards show database figures", async ({ browser }) => {
  const owner = await signIn(browser, "owner");
  await expect(owner.getByText("₹7,500.00").first()).toBeVisible();
  await expect(owner.getByText("₹3,875.00").first()).toBeVisible();
  await expect(owner.locator(".recharts-bar-rectangle").first()).toBeVisible();
  await shot(owner, "owner-dashboard");
  await owner.context().close();
  const production = await signIn(browser, "production");
  await expect(production.getByText("Production variance alerts")).toBeVisible();
  await shot(production, "production-dashboard");
  await production.context().close();
});

test("offline order is queued, synchronised once, and not duplicated", async ({ browser }) => {
  const page = await signIn(browser, "salesman_a", MOBILE);
  await placeOrder(page, "Retailer A (Tamil Nadu)", "7");
  await expect(page.getByTestId("subtotal")).toHaveText("₹350.00");
  await page.context().setOffline(true);
  await page.getByRole("button", { name: "Submit order" }).click();
  await expect(page.getByText("The order is saved on this device")).toBeVisible();
  await expect(page.getByText("1 order(s) on this device waiting to be sent.")).toBeVisible();
  await expect(page.getByLabel("Customer", { exact: true })).toBeVisible(); // form stays usable offline
  await page.context().setOffline(false);
  await expect(page.getByText("waiting to be sent")).toHaveCount(0, { timeout: 45_000 });
  await page.goto("/orders");
  await expect(page.getByText("SYNCED")).toBeVisible();
  await expect(page.getByRole("row", { name: /₹350\.00/ })).toHaveCount(1);
  // Sending the same queued request again must not create a second order.
  await page.evaluate(() => {
    const queue = JSON.parse(localStorage.getItem("factoryflow.orderQueue")!);
    queue[0].status = "PENDING";
    localStorage.setItem("factoryflow.orderQueue", JSON.stringify(queue));
  });
  await page.reload();
  await expect(page.getByText("SYNCED")).toBeVisible();
  await expect(page.getByRole("row", { name: /₹350\.00/ })).toHaveCount(1);
  await page.context().close();
});
