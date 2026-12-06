/**
 * End-to-end acceptance workflow (MVP acceptance criteria), driven through the real UI against
 * the real stack: nginx → FastAPI → PostgreSQL/TimescaleDB, Mosquitto, ingestion worker and the
 * device simulator.
 *
 *  1. Admin signs in                           10. Operator acknowledges the alert
 *  2. Admin creates an operator and a QA user  11. Operator acknowledges the excursion
 *  3. Admin creates site, facility, cold room  12. Operator records investigation + corrective action
 *  4. Admin creates a monitoring profile       13. Cooling restored: excursion recovers
 *  5. Admin assigns the profile to the room    14. Operator resolves; is NOT offered the QA decision,
 *  6. Admin registers a simulated sensor           and the API refuses it (403)
 *  7. Simulator streams normal readings        15. QA records the quality decision
 *  8. Dashboard shows the room as Normal       16. QA closes the excursion
 *  9. High temperature: critical alert and     17. QA downloads PDF and CSV reports
 *     excursion are raised                     18. Audit trail lists the workflow; hash chain verifies
 */
import { randomBytes } from "node:crypto";
import { readFileSync } from "node:fs";
import { expect, test, type Browser, type Page } from "@playwright/test";

const ADMIN_USER = process.env.E2E_ADMIN_USERNAME ?? "admin";
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? "";
const RUN = randomBytes(3).toString("hex").toUpperCase();
const strongPassword = () => `${randomBytes(12).toString("base64url")}-Aa1`;

const ids = {
  siteCode: `SITE-E2E-${RUN}`,
  siteName: `E2E Distribution Centre ${RUN}`,
  facilityCode: `WH-${RUN}`,
  areaCode: `CR-${RUN}`,
  areaName: `E2E Cold Room ${RUN}`,
  profileName: `E2E 2-8 °C ${RUN}`,
  deviceUid: `E2E-TEMP-${RUN}`,
  operator: { username: `operator-${RUN.toLowerCase()}`, initial: strongPassword(), password: strongPassword() },
  qa: { username: `qa-${RUN.toLowerCase()}`, initial: strongPassword(), password: strongPassword() },
};
let excursionCode = "";
let excursionUrl = "";

test.describe.configure({ mode: "serial" });

let admin: Page;
let operator: Page;
let qa: Page;

async function newPage(browser: Browser): Promise<Page> {
  const context = await browser.newContext();
  const page = await context.newPage();
  page.on("pageerror", (err) => console.error(`[pageerror] ${err.message}`));
  return page;
}

async function signIn(page: Page, username: string, password: string) {
  await page.goto("/login");
  await page.getByLabel("Username").fill(username);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

async function firstSignInWithPasswordChange(page: Page, user: { username: string; initial: string; password: string }) {
  await signIn(page, user.username, user.initial);
  await expect(page.getByText("You must change your password before continuing.")).toBeVisible();
  await page.getByLabel("Current password", { exact: true }).fill(user.initial);
  await page.getByLabel("New password", { exact: true }).fill(user.password);
  await page.getByLabel("Confirm new password", { exact: true }).fill(user.password);
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
  // Prove the new password works (and the initial one no longer does).
  await page.getByRole("button", { name: "Sign out" }).click();
  await signIn(page, user.username, user.initial);
  await expect(page.getByRole("alert")).toContainText(/invalid/i);
  await signIn(page, user.username, user.password);
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
}

async function shot(page: Page, name: string) {
  await page.screenshot({ path: test.info().outputPath(`${name}.png`), fullPage: true });
}

test.beforeAll(async ({ browser }) => {
  expect(ADMIN_PASSWORD, "set E2E_ADMIN_PASSWORD (the INITIAL_ADMIN_PASSWORD from .env)").not.toBe("");
  admin = await newPage(browser);
  operator = await newPage(browser);
  qa = await newPage(browser);
});

test("1-2. admin signs in and creates an operator and a quality manager", async () => {
  await signIn(admin, ADMIN_USER, ADMIN_PASSWORD);
  await expect(admin.getByRole("heading", { name: "Dashboard" })).toBeVisible();

  await admin.goto("/users");
  for (const [user, role, name] of [
    [ids.operator, "operator", "E2E Operator"],
    [ids.qa, "quality_manager", "E2E Quality Manager"],
  ] as const) {
    await admin.getByRole("button", { name: "Add user" }).click();
    const dialog = admin.getByRole("dialog", { name: "Add user" });
    await dialog.getByLabel("Username *", { exact: true }).fill(user.username);
    await dialog.getByLabel("Full name *", { exact: true }).fill(`${name} ${RUN}`);
    await dialog.getByLabel("Role *", { exact: true }).selectOption(role);
    await dialog.getByLabel("Initial password *", { exact: true }).fill(user.initial);
    await dialog.getByRole("button", { name: "Save" }).click();
    await expect(dialog).toBeHidden();
    await expect(admin.getByRole("row").filter({ hasText: user.username })).toContainText("Must change password");
  }
});

test("3. admin creates site → facility → cold room", async () => {
  await admin.goto("/sites");
  await admin.getByRole("button", { name: "Add site" }).click();
  let dialog = admin.getByRole("dialog", { name: "Add site" });
  await dialog.getByLabel("Code *", { exact: true }).fill(ids.siteCode);
  await dialog.getByLabel("Name *", { exact: true }).fill(ids.siteName);
  await dialog.getByLabel("City", { exact: true }).fill("Delhi");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog).toBeHidden();

  const siteCard = admin.locator("section.card").filter({ hasText: ids.siteCode });
  await siteCard.getByRole("button", { name: "Add facility" }).click();
  dialog = admin.getByRole("dialog", { name: "Add facility" });
  await dialog.getByLabel("Code *", { exact: true }).fill(ids.facilityCode);
  await dialog.getByLabel("Name *", { exact: true }).fill(`E2E Warehouse ${RUN}`);
  await dialog.getByLabel("Type *", { exact: true }).selectOption("warehouse");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog).toBeHidden();

  await siteCard.getByRole("button", { name: "Add area" }).click();
  dialog = admin.getByRole("dialog", { name: "Add storage area" });
  await dialog.getByLabel("Code *", { exact: true }).fill(ids.areaCode);
  await dialog.getByLabel("Name *", { exact: true }).fill(ids.areaName);
  await dialog.getByLabel("Type *", { exact: true }).selectOption("cold_room");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog).toBeHidden();
  await expect(siteCard.getByRole("row").filter({ hasText: ids.areaName })).toContainText("None — not monitored");
});

test("4-5. admin creates a versioned monitoring profile and assigns it to the cold room", async () => {
  await admin.goto("/profiles");
  await admin.getByRole("button", { name: "New profile" }).click();
  const dialog = admin.getByRole("dialog", { name: "New monitoring profile" });
  await dialog.getByLabel("Name *", { exact: true }).fill(ids.profileName);
  await dialog.getByLabel("Minimum temperature (°C) *", { exact: true }).fill("2");
  await dialog.getByLabel("Maximum temperature (°C) *", { exact: true }).fill("8");
  // Short delays keep the acceptance run quick; production profiles typically use minutes.
  await dialog.getByLabel("Excursion delay (s) *", { exact: true }).fill("20");
  await dialog.getByLabel("Recovery delay (s) *", { exact: true }).fill("20");
  await dialog.getByLabel("Max. logging interval (s) *", { exact: true }).fill("60");
  await dialog.getByLabel("Reason for change *", { exact: true }).fill("E2E acceptance test profile");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog).toBeHidden();
  await expect(admin.locator("section.card").filter({ hasText: ids.profileName })).toContainText("2 to 8 °C");

  await admin.goto("/sites");
  const row = admin.getByRole("row").filter({ hasText: ids.areaName });
  await row.getByRole("button", { name: "Assign profile" }).click();
  const assign = admin.getByRole("dialog", { name: /Assign monitoring profile/ });
  const select = assign.getByLabel("Profile *", { exact: true });
  const value = await select.locator("option", { hasText: ids.profileName }).getAttribute("value");
  await select.selectOption(value!);
  await assign.getByLabel("Reason for change *", { exact: true }).fill("Commissioning of the E2E cold room");
  await assign.getByRole("button", { name: "Assign" }).click();
  await expect(assign).toBeHidden();
  await expect(row).toContainText(ids.profileName);
});

test("6. admin registers a simulated temperature sensor in the cold room", async () => {
  await admin.goto("/devices");
  await admin.getByRole("button", { name: "Register device" }).click();
  const dialog = admin.getByRole("dialog", { name: "Register device" });
  await dialog.getByLabel("Device ID", { exact: true }).fill(ids.deviceUid);
  await dialog.getByLabel("Name", { exact: true }).fill(`E2E cold room probe ${RUN}`);
  await dialog.getByLabel("Type", { exact: true }).selectOption("temperature_sensor");
  const area = dialog.getByLabel("Storage area", { exact: true });
  await area.selectOption((await area.locator("option", { hasText: ids.areaCode }).getAttribute("value"))!);
  await dialog.getByLabel("Measurement interval (s)", { exact: true }).fill("5");
  await dialog.getByLabel(/Simulated device/).check();
  await dialog.getByRole("button", { name: "Register" }).click();
  await expect(admin).toHaveURL(/\/devices\/\d+$/);
  await expect(admin.getByRole("heading", { name: `E2E cold room probe ${RUN}` })).toBeVisible();
  await expect(admin.getByText("SIMULATED").first()).toBeVisible();
});

test("7-8. simulator streams normal readings; the dashboard shows the room as Normal", async () => {
  await admin.goto("/simulator");
  const row = admin.getByRole("row").filter({ hasText: ids.deviceUid });
  await row.getByRole("button", { name: "Start" }).click();
  await expect(row).toContainText("Running — connected", { timeout: 30_000 });

  await admin.goto("/");
  const tile = admin.getByRole("region", { name: `${ids.areaName} — Normal` });
  await expect(tile).toBeVisible({ timeout: 120_000 });
  await expect(tile).toContainText("°C");
  await shot(admin, "08-dashboard-normal");
});

test("9. high temperature raises a critical alert and an excursion", async () => {
  await admin.goto("/simulator");
  const row = admin.getByRole("row").filter({ hasText: ids.deviceUid });
  await row.getByLabel(`Scenario for ${ids.deviceUid}`).selectOption("high_temperature");
  await row.getByRole("button", { name: "Apply scenario" }).click();

  await admin.goto("/alerts");
  const alertRow = admin.getByRole("row").filter({ hasText: ids.deviceUid }).filter({ hasText: "Temperature high" });
  await expect(alertRow).toBeVisible({ timeout: 180_000 });
  await expect(alertRow).toContainText("Critical");

  await admin.goto("/");
  await expect(admin.getByRole("region", { name: `${ids.areaName} — Excursion` })).toBeVisible({ timeout: 30_000 });
  await shot(admin, "09-dashboard-excursion");

  await admin.goto("/excursions");
  const excRow = admin.getByRole("row").filter({ hasText: ids.deviceUid });
  await expect(excRow).toContainText("Ongoing");
  excursionCode = (await excRow.getByRole("link").first().textContent())!.trim();
  expect(excursionCode).toMatch(/^EXC-/);
  await excRow.getByRole("link", { name: excursionCode }).click();
  await expect(admin.getByRole("heading", { name: `Excursion ${excursionCode}` })).toBeVisible();
  excursionUrl = new URL(admin.url()).pathname;
});

test("10. operator signs in (forced password change) and acknowledges the alert", async () => {
  await firstSignInWithPasswordChange(operator, ids.operator);
  await operator.goto("/alerts");
  await operator.getByRole("row").filter({ hasText: ids.deviceUid }).filter({ hasText: "Temperature high" }).click();
  const dialog = operator.getByRole("dialog");
  await dialog.getByLabel(/Note/).fill("Seen on the dashboard; checking the cold room now.");
  await dialog.getByRole("button", { name: "Acknowledge" }).click();
  await expect(dialog).toContainText("Acknowledged");
  await expect(dialog).toContainText("resolved through the excursion investigation workflow");
  await dialog.getByRole("button", { name: "Close" }).click();
});

test("11-12. operator acknowledges the excursion, records the investigation and a corrective action", async () => {
  await operator.goto(excursionUrl);
  await expect(operator.getByText("does not determine whether any product is safe or unsafe")).toBeVisible();
  await operator.getByRole("button", { name: "Acknowledge" }).click();
  let dialog = operator.getByRole("dialog", { name: "Acknowledge excursion" });
  await dialog.getByLabel("Note").fill("Cold room door found ajar.");
  await dialog.getByRole("button", { name: "Acknowledge" }).click();
  await expect(dialog).toBeHidden();

  await operator.getByRole("button", { name: "Record investigation" }).click();
  dialog = operator.getByRole("dialog", { name: "Investigation" });
  await dialog.getByLabel("Root cause").fill("Door left ajar during restocking; compressor could not keep up.");
  await dialog.getByLabel("Investigation notes").fill("Door alarm not audible from the loading bay.");
  await dialog.getByRole("button", { name: "Save investigation" }).click();
  await expect(dialog).toBeHidden();

  await operator.getByRole("button", { name: "Add corrective action" }).click();
  dialog = operator.getByRole("dialog", { name: "Add corrective / preventive action" });
  await dialog.getByLabel("Type").selectOption("corrective");
  await dialog.getByLabel("Description").fill("Door closed; staff briefed; door-alarm buzzer relocated.");
  await dialog.getByRole("button", { name: "Add action" }).click();
  await expect(dialog).toBeHidden();
  await expect(operator.getByText("Door closed; staff briefed")).toBeVisible();
  await expect(operator.getByRole("button", { name: /Resolve/ })).toHaveCount(0); // still ongoing
});

test("13-14. cooling restored; operator resolves but cannot make the quality decision", async () => {
  await admin.goto("/simulator");
  const row = admin.getByRole("row").filter({ hasText: ids.deviceUid });
  await row.getByLabel(`Scenario for ${ids.deviceUid}`).selectOption("normal");
  await row.getByRole("button", { name: "Apply scenario" }).click();

  await operator.goto(excursionUrl);
  await expect(operator.getByText("Recovered", { exact: true }).first()).toBeVisible({ timeout: 180_000 });
  await operator.getByRole("button", { name: "Resolve & send to QA review" }).click();
  const dialog = operator.getByRole("dialog", { name: "Resolve excursion" });
  await dialog.getByLabel("Resolution summary").fill("Temperature back within 2–8 °C; root cause addressed.");
  await dialog.getByRole("button", { name: "Resolve" }).click();
  await expect(dialog).toBeHidden();
  await expect(operator.getByText("Only a Quality Manager can record the product-disposition decision")).toBeVisible();
  await expect(operator.getByRole("button", { name: /quality decision/i })).toHaveCount(0);

  // Hiding the button is not the control: the API itself must refuse the operator.
  const token = await operator.evaluate(() => sessionStorage.getItem("cg.token"));
  const id = excursionUrl.split("/").pop();
  const response = await operator.request.post(`/api/v1/excursions/${id}/quality-decision`, {
    headers: { Authorization: `Bearer ${token}` },
    data: { decision: "release_no_impact", justification: "operator trying to release product" },
  });
  expect(response.status()).toBe(403);
  await shot(operator, "14-operator-awaiting-qa");
});

test("15-16. quality manager records the decision and closes the excursion", async () => {
  await firstSignInWithPasswordChange(qa, ids.qa);
  await qa.goto(excursionUrl);
  await qa.getByRole("button", { name: "Record quality decision" }).click();
  let dialog = qa.getByRole("dialog", { name: "Quality decision (product disposition)" });
  await dialog.getByLabel("Decision").selectOption("release_with_justification");
  await dialog
    .getByLabel("Justification")
    .fill("Stability data SD-2026-14 covers up to 12 °C for 4 h; peak and duration are within it. Product released.");
  await dialog.getByRole("button", { name: "Record decision" }).click();
  await expect(dialog).toBeHidden();

  await qa.getByRole("button", { name: "Close excursion" }).click();
  dialog = qa.getByRole("dialog", { name: "Close excursion" });
  await dialog.getByLabel("Closure notes").fill("Closed after QA review.");
  await dialog.getByRole("button", { name: "Close excursion" }).click();
  await expect(dialog).toBeHidden();
  await expect(qa.getByText("This excursion is closed. No further actions are possible.")).toBeVisible();
  await expect(qa.getByText("Release with justification").first()).toBeVisible();
  await shot(qa, "16-excursion-closed");
});

test("17. quality manager downloads PDF and CSV reports", async () => {
  await qa.goto("/reports");
  await qa.getByLabel("Report").selectOption("temperature");
  const device = qa.getByLabel("Device");
  await device.selectOption((await device.locator("option", { hasText: ids.deviceUid }).getAttribute("value"))!);

  await qa.getByRole("button", { name: "Preview" }).click();
  await expect(qa.getByText(/^CONTAINS SIMULATED DATA — not evidence/)).toBeVisible();

  const [pdf] = await Promise.all([qa.waitForEvent("download"), qa.getByRole("button", { name: "Download PDF" }).click()]);
  expect(pdf.suggestedFilename()).toMatch(/^coldchain-temperature-.*\.pdf$/);
  const pdfPath = test.info().outputPath("temperature-report.pdf");
  await pdf.saveAs(pdfPath);
  const pdfBytes = readFileSync(pdfPath);
  expect(pdfBytes.subarray(0, 5).toString()).toBe("%PDF-");
  expect(pdfBytes.length).toBeGreaterThan(5_000);

  await qa.getByLabel("Report").selectOption("excursions");
  const [csv] = await Promise.all([qa.waitForEvent("download"), qa.getByRole("button", { name: "Download CSV" }).click()]);
  const csvPath = test.info().outputPath("excursions-report.csv");
  await csv.saveAs(csvPath);
  const text = readFileSync(csvPath, "utf8");
  expect(text).toContain(excursionCode);
  expect(text).toContain("SIMULATED");
  expect(text).toContain("release_with_justification");
});

test("18. audit trail records the workflow and the hash chain verifies", async () => {
  await admin.goto("/audit");
  await admin.getByLabel("Action").fill("excursion.");
  await admin.getByRole("button", { name: "Apply" }).click();
  const table = admin.locator("table");
  for (const action of [
    "excursion.created",
    "excursion.acknowledged",
    "excursion.investigation_recorded",
    "excursion.corrective_action_added",
    "excursion.recovered",
    "excursion.resolved",
    "excursion.quality_decision_recorded",
    "excursion.closed",
  ]) {
    await expect(table.getByRole("row").filter({ hasText: action }).filter({ hasText: excursionCode }).first()).toBeVisible();
  }
  await admin.getByLabel("Action").fill("report.generated");
  await admin.getByRole("button", { name: "Apply" }).click();
  await expect(table.getByRole("row").filter({ hasText: ids.qa.username }).first()).toBeVisible();

  await admin.getByRole("button", { name: "Verify hash chain" }).click();
  await expect(admin.getByText(/Hash chain intact: \d+ events checked/)).toBeVisible();
  await shot(admin, "18-audit-verified");

  // Dashboard back to normal, then stop the simulated device.
  await admin.goto("/");
  await expect(admin.getByRole("region", { name: `${ids.areaName} — Normal` })).toBeVisible({ timeout: 60_000 });
  await admin.goto("/simulator");
  const row = admin.getByRole("row").filter({ hasText: ids.deviceUid });
  await row.getByRole("button", { name: "Stop" }).click();
  await expect(row).toContainText("Stopped", { timeout: 20_000 });
});
