import assert from "node:assert/strict";
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { chromium } from "playwright";

const root = path.resolve("web");
const accountId = "11111111-1111-4111-8111-111111111111";
const recoveredAccountId = "44444444-4444-4444-8444-444444444444";
let activeAccountId = accountId;
let telegramLinked = false;
let telegramUsername = null;
const store = new Map();
const changes = [];
let sequence = 0;
const session = {
  account_id: accountId, device_id: "22222222-2222-4222-8222-222222222222",
  session_id: "33333333-3333-4333-8333-333333333333",
  access_token: "test-access-token", refresh_token: "test-refresh-token",
  token_type: "Bearer", expires_in: 1800
};
function record(type, id, operation = "upsert") {
  sequence += 1;
  const data = operation === "delete" ? null : { ...store.get(id) };
  changes.push({ sequence, entity_type: type, entity_id: id, revision: data?.revision || 1, operation, data });
}
function send(res, status, body = null) {
  res.writeHead(status, { "content-type": "application/json" });
  res.end(body === null ? "" : JSON.stringify(body));
}
async function body(req) {
  let raw = "";
  for await (const chunk of req) raw += chunk;
  return raw ? JSON.parse(raw) : {};
}
const server = http.createServer(async (req, res) => {
  try {
    const url = new URL(req.url, "http://localhost");
    if (!url.pathname.startsWith("/v1/")) {
      const file = url.pathname === "/" ? "index.html" : url.pathname.slice(1);
      const full = path.join(root, file);
      if (!full.startsWith(root) || !fs.existsSync(full)) return send(res, 404);
      const type = full.endsWith(".js") ? "text/javascript" : full.endsWith(".css") ? "text/css" :
        full.endsWith(".svg") ? "image/svg+xml" : "text/html";
      res.writeHead(200, { "content-type": type });
      return res.end(fs.readFileSync(full));
    }
    const route = url.pathname.slice(4);
    if (req.method === "POST" && route === "accounts/anonymous") return send(res, 201, session);
    if (req.method === "POST" && route === "auth/refresh") return send(res, 200, { ...session, account_id: activeAccountId });
    if (req.method === "GET" && route === "sync/pull") {
      const after = Number(url.searchParams.get("after_sequence") || 0);
      const limit = Number(url.searchParams.get("limit") || 200);
      const page = changes.filter(x => x.sequence > after).slice(0, limit);
      return send(res, 200, { changes: page, next_sequence: page.at(-1)?.sequence || after, has_more: page.length === limit });
    }
    if (req.method === "POST" && route === "sync/ack") return send(res, 200, { acknowledged_sequence: (await body(req)).sequence });
    if (req.method === "GET" && route === "identities") return send(res, 200, { items: telegramLinked ? [{ provider: "telegram", provider_username: telegramUsername }] : [] });
    if (req.method === "GET" && route === "identities/telegram/config") return send(res, 200, { enabled: true, bot_username: "pressureJournal_bot" });
    if (req.method === "POST" && route === "identities/telegram/import") return send(res, 200, { status: "imported", imported: 0, skipped: 0 });
    if (req.method === "POST" && route === "identities/telegram/link") {
      telegramLinked = true;
      telegramUsername = (await body(req)).username || null;
      return send(res, 200, { provider: "telegram", status: "linked", history_import: { status: "imported", imported: 0, skipped: 0 } });
    }
    if (req.method === "POST" && route === "identities/telegram/recover") {
      activeAccountId = recoveredAccountId;
      store.clear(); changes.length = 0; sequence = 0;
      return send(res, 200, { ...session, account_id: recoveredAccountId, device_id: "55555555-5555-4555-8555-555555555555" });
    }
    if (req.method === "POST" && route === "sync/push") {
      const input = await body(req);
      const results = [];
      for (const mutation of input.mutations || []) {
        if (store.has(mutation.entity_id)) {
          results.push({ operation_id: mutation.operation_id, status: "conflict", conflict_id: "test-conflict" });
          continue;
        }
        const item = { ...mutation.payload, id: mutation.entity_id, revision: 1 };
        if (mutation.entity_type === "medication_entry" && !store.has(item.medication_id)) {
          results.push({ operation_id: mutation.operation_id, status: "dependency_missing" });
          continue;
        }
        if (mutation.entity_type === "medication_entry") {
          item.medication_name_snapshot = store.get(item.medication_id).name;
        }
        store.set(mutation.entity_id, item);
        record(mutation.entity_type, mutation.entity_id);
        results.push({ operation_id: mutation.operation_id, status: "accepted", revision: 1 });
      }
      return send(res, 200, { results });
    }
    const match = route.match(/^(measurements|medication-entries|medications)\/([0-9a-f-]+)$/);
    if (match) {
      const [, collection, id] = match;
      const item = store.get(id);
      const type = collection === "measurements" ? "measurement" : collection === "medications" ? "medication" : "medication_entry";
      if (!item) return send(res, 404, { detail: "Not found" });
      if (req.method === "PATCH") {
        const patch = await body(req);
        Object.assign(item, patch);
        if (type !== "medication") item.revision += 1;
        store.set(id, item);
        record(type, id);
        return send(res, 200, { id, revision: item.revision || 1 });
      }
      if (req.method === "DELETE") {
        store.delete(id);
        record(type, id, "delete");
        res.writeHead(204); return res.end();
      }
    }
    return send(res, 404, { detail: `Unhandled mock API route: ${req.method} ${route}` });
  } catch (error) {
    return send(res, 500, { detail: error.message });
  }
});

await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
const address = server.address();
const browser = await chromium.launch({ headless: true });
try {
  const context = await browser.newContext({ viewport: { width: 1365, height: 900 } });
  const page = await context.newPage();
  page.on("dialog", dialog => dialog.accept());
  page.on("pageerror", error => console.error("browser page error:", error.message));
  await page.goto(`http://127.0.0.1:${address.port}/`);
  await page.getByText("Обзор", { exact: true }).first().waitFor();
  const versionText = await page.locator(".version-meta").innerText();
  assert.ok(versionText.includes("Сайт v1.0.0") && versionText.includes("Приложение v1.0.0"), versionText);
  await page.locator('[data-action="install-app"]').click();
  await page.getByText(/Для установки откройте меню браузера/).waitFor();
  await page.evaluate(() => {
    const event = new Event("beforeinstallprompt", { cancelable: true });
    event.prompt = async () => {};
    event.userChoice = Promise.resolve({ outcome: "accepted" });
    window.dispatchEvent(event);
  });
  await page.locator('[data-action="install-app"]').click();
  await page.getByText("Установка HealthJournal началась.").waitFor();
  await page.locator('[data-page="pressure"]').first().click();
  await page.locator('#pressure-form [name="systolic"]').fill("120");
  await page.locator('#pressure-form [name="diastolic"]').fill("80");
  await page.locator('#pressure-form [name="pulse"]').fill("70");
  await page.locator('#pressure-form button[type="submit"]').click();
  await page.getByText("120/80", { exact: false }).first().waitFor();
  assert.equal([...store.values()].filter(x => x.kind === "pressure").length, 1);

  await page.evaluate(() => {
    const values = ["2026-12-30T12:00:00.000Z", "smoke edit", "125", "82", "71"];
    window.prompt = () => values.shift();
    window.confirm = () => true;
  });
  await page.locator('[data-action="edit-measurement"]').first().click();
  await page.getByText("125/82", { exact: false }).first().waitFor();
  await page.locator('[data-action="delete-measurement"]').first().click();
  await page.waitForFunction(() => document.querySelectorAll(".history-card").length === 0, null, { timeout: 5000 }).catch(async () => {
    console.error("Delete measurement did not remove card:", await page.locator("#app").innerText());
    throw new Error("Delete measurement UI action did not complete");
  });

  await page.locator('[data-page="medications"]').first().click();
  await page.locator('#medication-form [name="name"]').fill("Test medicine");
  await page.locator('#medication-form button[type="submit"]').click();
  await page.locator(".record-list .record-main strong").filter({ hasText: "Test medicine" }).first().waitFor();
  await page.evaluate(() => {
    const values = ["Test medicine updated", "tablet", "mg", "daily"];
    window.prompt = () => values.shift();
  });
  await page.locator('[data-action="edit-medication"]').first().click();
  await page.locator(".record-list .record-main strong").filter({ hasText: "Test medicine updated" }).first().waitFor();
  await page.locator('#intake-form [name="dose"]').fill("10");
  await page.locator('#intake-form button[type="submit"]').click();
  await page.getByText("10", { exact: true }).first().waitFor();

  await page.evaluate(() => {
    const values = ["2026-12-30T13:00:00.000Z", "12", "mg", "updated"];
    window.prompt = () => values.shift();
  });
  await page.locator('[data-action="edit-entry"]').first().click();
  await page.getByText("12", { exact: true }).first().waitFor();
  await page.locator('[data-action="delete-entry"]').first().click();
  await page.locator('[data-action="delete-medication"]').first().click();
  assert.equal(store.size, 0);

  await context.setOffline(true);
  await page.locator('[data-page="pressure"]').first().click();
  await page.locator('#pressure-form [name="systolic"]').fill("130");
  await page.locator('#pressure-form [name="diastolic"]').fill("85");
  await page.locator('#pressure-form button[type="submit"]').click();
  await page.getByText("130/85", { exact: false }).first().waitFor();
  assert.equal(store.size, 0, "offline write must not reach the server immediately");
  await context.setOffline(false);
  await page.waitForFunction(() => document.body.innerText.includes("Данные синхронизированы"), null, { timeout: 10000 }).catch(() => {});
  await page.locator('[data-action="sync"]').click();
  await page.waitForFunction(() => document.body.innerText.includes("0 в очереди"), { timeout: 10000 });
  assert.equal([...store.values()].filter(x => x.kind === "pressure").length, 1);

  const mobile = await context.newPage();
  await mobile.setViewportSize({ width: 390, height: 844 });
  await mobile.goto(`http://127.0.0.1:${address.port}/`);
  await mobile.locator(".mobile-nav").waitFor();
  const dimensions = await mobile.evaluate(() => ({
    width: document.documentElement.clientWidth,
    scrollWidth: document.documentElement.scrollWidth,
    navVisible: getComputedStyle(document.querySelector(".mobile-nav")).display !== "none"
  }));
  assert.equal(dimensions.navVisible, true);
  assert.ok(dimensions.scrollWidth <= dimensions.width + 1, JSON.stringify(dimensions));
  await mobile.locator('.mobile-nav [data-page="account"]').waitFor();
  await mobile.getByRole("button", { name: /Аккаунт/ }).first().waitFor();

  const mobileTheme = mobile.locator(".mobile-theme");
  await mobileTheme.waitFor({ state: "visible" });
  assert.match(await mobileTheme.innerText(), /Зелёная/);
  await mobileTheme.click();
  assert.equal(await mobile.locator("html").getAttribute("data-theme"), "green");
  assert.match(await mobileTheme.innerText(), /Тёмно-золотая/);
  const themeLayout = await mobile.evaluate(() => ({
    width: document.documentElement.clientWidth,
    scrollWidth: document.documentElement.scrollWidth,
    button: document.querySelector(".mobile-theme").getBoundingClientRect().toJSON()
  }));
  assert.ok(themeLayout.scrollWidth <= themeLayout.width + 1, JSON.stringify(themeLayout));
  assert.ok(themeLayout.button.width > 80 && themeLayout.button.height >= 32, JSON.stringify(themeLayout));

  await page.locator('[data-page="reports"]').first().click();
  const downloadPromise = page.waitForEvent("download");
  await page.locator('[data-action="export-excel"]').click();
  const download = await downloadPromise;
  assert.match(download.suggestedFilename(), /\.xlsx$/);
  const stream = await download.createReadStream();
  const chunks = [];
  for await (const chunk of stream) chunks.push(chunk);
  const workbook = Buffer.concat(chunks);
  const eocd = workbook.lastIndexOf(Buffer.from([0x50,0x4b,0x05,0x06]));
  assert.ok(eocd >= 0, "XLSX must contain a ZIP end-of-central-directory record");
  const entryCount = workbook.readUInt16LE(eocd + 10);
  const centralOffset = workbook.readUInt32LE(eocd + 16);
  assert.ok(entryCount >= 7, "XLSX must contain the workbook package parts");
  const packageNames = [];
  let cursor = centralOffset;
  for (let i = 0; i < entryCount; i++) {
    assert.equal(workbook.readUInt32LE(cursor), 0x02014b50, "each central directory entry must be valid");
    const nameLength = workbook.readUInt16LE(cursor + 28);
    const extraLength = workbook.readUInt16LE(cursor + 30);
    const commentLength = workbook.readUInt16LE(cursor + 32);
    packageNames.push(workbook.toString("utf8", cursor + 46, cursor + 46 + nameLength));
    cursor += 46 + nameLength + extraLength + commentLength;
  }
  assert.ok(packageNames.includes("xl/workbook.xml"));
  assert.ok(packageNames.includes("xl/worksheets/sheet1.xml"));
  assert.ok(packageNames.includes("xl/worksheets/sheet2.xml"));
  assert.ok(workbook.includes("Верхнее"));
  assert.ok(workbook.includes("Нижнее"));
  assert.ok(workbook.includes("Доза инсулина"));
  assert.ok(!workbook.includes("Тип записи"));
  assert.ok(!workbook.includes("ммоль/л"));
  assert.ok(workbook.includes('<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'));
  assert.ok(workbook.includes('<alignment horizontal="center" vertical="center"/>'));
  for (const width of ['width="12"','width="10"','width="8"','width="40"','width="15"']) assert.ok(workbook.includes(width), "missing Telegram bot column width "+width);
  assert.ok(workbook.includes('ht="20" customHeight="1"'), "header row height must match Telegram bot");

  const accountPage = await context.newPage();
  await accountPage.route("https://telegram.org/js/telegram-widget.js?22", route => route.fulfill({
    status: 200, contentType: "application/javascript",
    body: `if (!window.__hjWidgetFired) { window.__hjWidgetFired = true; window.onTelegramAuth({id: 987654321, first_name: "HJ Test", username: "silverzen", auth_date: Math.floor(Date.now()/1000), hash: "${"a".repeat(64)}"}); }`
  }));
  await accountPage.goto(`http://127.0.0.1:${address.port}/`);
  await accountPage.locator('[data-page="account"]').first().click();
  await accountPage.getByText("Telegram не привязан", { exact: true }).waitFor();
  await accountPage.getByRole("button", { name: "Войти на этом устройстве через Telegram" }).waitFor();
  await accountPage.locator("#telegram-login-widget").waitFor({ state: "detached" });
  await accountPage.locator('[data-action="telegram-mode"][data-mode="link"]').click();
  await accountPage.getByText("Привязан аккаунт Telegram @silverzen", { exact: true }).waitFor();
  await accountPage.getByRole("button", { name: "Открыть аккаунт на этом устройстве" }).waitFor();
  await accountPage.locator("#telegram-login-widget").waitFor({ state: "detached" });
  await accountPage.reload();
  await accountPage.locator('[data-page="account"]').first().click();
  await accountPage.getByText("Привязан аккаунт Telegram @silverzen", { exact: true }).waitFor();
  await accountPage.locator("#telegram-login-widget").waitFor({ state: "detached" });
  await accountPage.evaluate(() => { window.__hjWidgetFired = false; });
  await accountPage.locator('[data-action="telegram-mode"][data-mode="recover"]').click();
  await accountPage.waitForFunction(id => document.querySelector(".account-id code")?.textContent === id, recoveredAccountId);
  assert.equal(await accountPage.locator(".account-id code").textContent(), recoveredAccountId);
  await accountPage.close();

  console.log("Web/PWA browser smoke passed: desktop CRUD, medication CRUD, offline queue replay, mobile layout.");
  await context.close();
} finally {
  await browser.close();
  await new Promise(resolve => server.close(resolve));
}
