/** Screens outside the benchmark path. Runs after benchmark.spec.ts on the same database. */
import { expect, Page, test } from "@playwright/test";
import { confirm, nav, placeOrder, problems, signIn } from "./helpers";

test.describe.configure({ mode: "serial" });
test.afterEach(() => expect(problems, "no page errors or server errors").toEqual([]));

const table = (page: Page) => page.getByRole("table").last();

test("masters: create and edit supplier, customer, item, price and conversion", async ({ browser }) => {
  const page = await signIn(browser, "admin");
  await nav(page, "Masters");
  await page.getByLabel("Code", { exact: true }).fill("CUST-C");
  await page.getByLabel("Name", { exact: true }).fill("Shop C");
  await page.getByLabel("Address", { exact: true }).fill("5 Car Street, Salem");
  await page.getByLabel("State", { exact: true }).fill("Tamil Nadu");
  await page.getByLabel("GST state code").fill("33");
  await page.getByLabel("Type", { exact: true }).selectOption("RETAILER");
  await page.getByLabel("Salesman", { exact: true }).selectOption({ label: "Arun (Salesman A)" });
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByText("Record created.")).toBeVisible();
  await page.getByRole("row", { name: /CUST-C/ }).getByRole("button", { name: "Edit" }).click();
  await page.getByLabel("Name", { exact: true }).fill("Shop C Renamed");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText("Changes saved.")).toBeVisible();
  await expect(table(page)).toContainText("Shop C Renamed");

  await page.getByRole("tab", { name: "Suppliers" }).click();
  await page.getByLabel("Code", { exact: true }).fill("SUP-X");
  await page.getByLabel("Name", { exact: true }).fill("Extra Supplier");
  await page.getByLabel("Address", { exact: true }).fill("Erode");
  await page.getByLabel("State", { exact: true }).fill("Tamil Nadu");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(table(page)).toContainText("Extra Supplier");

  await page.getByRole("tab", { name: "Items" }).click();
  await page.getByLabel("Code", { exact: true }).fill("RM-SESAME");
  await page.getByLabel("Name", { exact: true }).fill("Sesame");
  await page.getByLabel("Category", { exact: true }).selectOption("RAW");
  await page.getByLabel("Stock unit").selectOption("KG");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByText("Record created.")).toBeVisible();
  await page.getByRole("row", { name: /RM-SESAME/ }).getByRole("button", { name: "Edit" }).click();
  await page.getByLabel("Reorder level").fill("2");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText("Changes saved.")).toBeVisible();

  await page.getByRole("tab", { name: "Prices" }).click();
  await page.getByLabel("Product", { exact: true }).selectOption({ label: "Murukku 200 g" });
  await page.getByLabel("Customer type").selectOption("DISTRIBUTOR");
  await page.getByLabel("Price before GST (₹)").fill("48");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(table(page)).toContainText("₹48.00");

  await page.getByRole("tab", { name: "Unit conversions" }).click();
  await page.getByLabel("Item", { exact: true }).selectOption({ label: "Sesame" });
  await page.getByLabel("From", { exact: true }).selectOption("PCS");
  await page.getByLabel("To", { exact: true }).selectOption("KG");
  await page.getByLabel("Factor", { exact: true }).fill("25");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByText("Conversion added.")).toBeVisible();
  await page.context().close();
});

test("order editing and rejection", async ({ browser }) => {
  const salesman = await signIn(browser, "salesman_a");
  await placeOrder(salesman, "Retailer A (Tamil Nadu)", "20");
  await salesman.getByRole("button", { name: "Save as draft" }).click();
  await expect(salesman).toHaveURL(/\/orders\/\d+$/);
  await salesman.getByRole("button", { name: "Edit order" }).click();
  await salesman.getByLabel("Quantity", { exact: true }).fill("12");
  await salesman.getByRole("button", { name: "Save changes" }).click();
  await expect(salesman.getByText("Order updated.")).toBeVisible();
  await salesman.getByRole("button", { name: "Submit order" }).click();
  await expect(salesman.getByText("Order submitted.")).toBeVisible();
  const url = salesman.url();
  await nav(salesman, "My sales");
  await expect(salesman.getByRole("table").first()).toContainText("Retailer A");
  await salesman.context().close();

  const admin = await signIn(browser, "admin");
  await admin.goto(url);
  await admin.getByRole("button", { name: "Edit quantities / prices" }).click();
  await admin.getByLabel("Price per PKT").fill("49");
  await admin.getByRole("button", { name: "Save changes" }).click();
  await expect(admin.getByText("₹588.00").first()).toBeVisible();
  await confirm(admin, "Reject", "Customer cancelled");
  await expect(admin.getByText("Rejected: Customer cancelled")).toBeVisible();
  await admin.context().close();
});

test("invoice cancellation, then credit note on a dispatched invoice", async ({ browser }) => {
  const page = await signIn(browser, "admin");
  await placeOrder(page, "Retailer A (Tamil Nadu)", "10");
  await page.getByRole("button", { name: "Submit order" }).click();
  await confirm(page, "Approve");
  await confirm(page, "Generate invoice");
  await expect(page).toHaveURL(/\/invoices\/\d+$/);
  await confirm(page, "Cancel invoice", "Wrong order");
  await expect(page.getByText("Cancelled: Wrong order")).toBeVisible();

  await page.getByRole("link", { name: /^Order SO/ }).click();
  await confirm(page, "Generate invoice");
  await expect(page).toHaveURL(/\/invoices\/\d+$/);
  await expect(page.getByRole("button", { name: "Cancel invoice" })).toBeVisible();
  await confirm(page, "Dispatch goods");
  await expect(page.getByText("recorded and stock deducted")).toBeVisible();
  await page.getByLabel("Invoice line").selectOption({ index: 1 });
  await page.getByLabel("Returned quantity").fill("2");
  await confirm(page, "Post credit note", "Damaged in transit");
  await expect(page.getByText("for ₹105.00 posted")).toBeVisible();
  await nav(page, "Dispatches");
  await expect(page.getByRole("heading", { name: "Dispatches" })).toBeVisible();
  await expect(page.getByRole("table")).toContainText("Murukku 200 g x 10");
  await page.context().close();
});

test("stock adjustment, purchase return and new BOM version", async ({ browser }) => {
  const page = await signIn(browser, "admin");
  await nav(page, "Stock");
  await page.getByLabel("Item", { exact: true }).first().selectOption({ label: "Cooking oil" });
  await page.getByLabel("Type", { exact: true }).selectOption("DAMAGED");
  await page.getByLabel("Quantity", { exact: true }).fill("0.5");
  await page.getByLabel("Reason", { exact: true }).fill("Leaking tin");
  await page.getByRole("button", { name: "Post adjustment" }).click();
  await expect(page.getByTestId("qty-RM-OIL")).toHaveText("19 L");
  await expect(page.getByText("Reconciled:")).toBeVisible();

  await nav(page, "Purchases");
  await page.getByLabel("Purchase line").selectOption({ index: 1 });
  await page.getByLabel("Quantity (stock unit)").fill("5");
  await confirm(page, "Post return", "Wet bag");
  await expect(page.getByText(/Purchase return PRT\/.* posted/)).toBeVisible();

  await nav(page, "BOMs");
  await page.getByRole("button", { name: "New version" }).click();
  await page.getByLabel("Expected yield %").fill("98");
  await confirm(page, "Save new version");
  await expect(page.getByText("BOM version 2 is now active.")).toBeVisible();
  await expect(page.getByText("expected output 196")).toBeVisible();
  await page.context().close();
});
