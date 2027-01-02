// Unit tests for options.js: what the settings page does with the pairing code, run against a small
// stand in for the page and for the browser's storage. Node's built in test runner, no dependencies.
// The stand in takes its elements from options.html, and has the local storage area only.
// Run from the browser-extension folder:   node --test tests/options.test.js
// Licence: GNU Affero General Public License v3.0 (see LICENSE).
"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const EgmLink = require("../lib/link.js");

const FOLDER = path.join(__dirname, "..");
const OPTIONS_JS = fs.readFileSync(path.join(FOLDER, "options.js"), "utf8");
const OPTIONS_HTML = fs.readFileSync(path.join(FOLDER, "options.html"), "utf8");
const ENGLISH = JSON.parse(fs.readFileSync(path.join(FOLDER, "_locales/en/messages.json"), "utf8"));

const CODE = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
const OTHER = "MZXW6YTBOI2DSNRTGQZDKMRUHE";
const DOTS = "•".repeat(26);

async function settle() {
  for (let i = 0; i < 5; i++) await new Promise((resolve) => setImmediate(resolve));
}

// The settings page. options: saved (the code that is there already), full (the storage takes nothing).
async function openSettings(options = {}) {
  const page = { elements: new Map(), store: options.saved === undefined ? {} : { pairingCode: options.saved } };
  for (const [, id, rest] of OPTIONS_HTML.matchAll(/<\w+ id="([^"]+)"([^>]*)>/g)) {
    page.elements.set(id, {
      hidden: /\bhidden\b/.test(rest),
      textContent: "",
      className: "",
      value: "",
      listeners: {},
      setAttribute() {},
      addEventListener(type, listener) { this.listeners[type] = listener; },
    });
  }
  const sandbox = {
    document: { getElementById: (id) => page.elements.get(id) ?? null },
    browser: {
      i18n: { getMessage: (key) => ENGLISH[key]?.message ?? "" },
      storage: { local: {
        get: async (key) => (key in page.store ? { [key]: page.store[key] } : {}),
        set: async (items) => { if (options.full) throw new Error("no room"); Object.assign(page.store, items); },
        remove: async (key) => { delete page.store[key]; },
      } },
    },
    EgmLink,
  };
  sandbox.globalThis = sandbox;
  vm.runInNewContext(OPTIONS_JS, sandbox, { filename: "options.js" });
  await settle();
  page.line = (id) => { const e = page.elements.get(id); assert.ok(e, "no element " + id); return e; };
  page.click = (id) => page.line(id).listeners.click();
  page.save = async (text) => {
    page.line("code-input").value = text;
    await page.line("code-form").listeners.submit({ preventDefault() {} });
  };
  page.holds = (code) => [...page.elements.values()].some((e) => (e.textContent + e.value).includes(code));
  return page;
}

test("a pasted code goes into the local storage area under the name the popup reads, and out of the field", async () => {
  const page = await openSettings();
  assert.equal(page.line("status").textContent, "No code is saved.");
  assert.equal(page.line("saved-row").hidden, true);
  await page.save(" abcdefghijklm nopqrstuvwxyz\n");
  assert.deepEqual(page.store, { pairingCode: CODE });
  const popup = fs.readFileSync(path.join(FOLDER, "popup.js"), "utf8");
  assert.match(popup, /const STORAGE_KEY = "pairingCode";/);
  assert.match(popup, /api\.storage\.local\.get\(STORAGE_KEY\)/);
  assert.equal(page.line("code-input").value, "");
  assert.equal(page.line("message").textContent, "Code saved.");
  assert.equal(page.line("status").textContent, "A code is saved.");
  assert.equal(page.line("saved-row").hidden, false);
});

test("what is not a code is not saved, and the code that is there stays", async () => {
  for (const saved of [undefined, CODE]) {
    const page = await openSettings({ saved });
    for (const text of ["", "ABC", OTHER.slice(1), OTHER + "A", OTHER.slice(1) + "1", "https://example.com/"]) {
      await page.save(text);
      assert.deepEqual(page.store, saved === undefined ? {} : { pairingCode: saved }, JSON.stringify(text));
      assert.match(page.line("message").textContent, /^That is not a valid code\..*Nothing was saved\.$/);
    }
  }
});

test("a browser that cannot save the code: the page says so", async () => {
  const page = await openSettings({ full: true });
  await page.save(CODE);
  assert.deepEqual(page.store, {});
  assert.equal(page.line("message").textContent, "The browser could not save the code. Nothing was saved.");
  assert.equal(page.line("status").textContent, "No code is saved.");
});

test("the saved code is hidden until Show, and again after Hide and after saving another one", async () => {
  const page = await openSettings({ saved: CODE });
  assert.equal(page.line("saved-code").textContent, DOTS);
  assert.equal(page.holds(CODE), false);
  page.click("toggle-show");
  assert.equal(page.line("saved-code").textContent, CODE);
  page.click("toggle-show");
  assert.equal(page.holds(CODE), false);
  page.click("toggle-show");
  await page.save(OTHER);
  assert.equal(page.line("saved-code").textContent, DOTS);
  assert.equal(page.holds(OTHER), false);
});

test("Remove takes the code out of the storage", async () => {
  const page = await openSettings({ saved: CODE });
  await page.click("remove");
  assert.deepEqual(page.store, {});
  assert.equal(page.line("status").textContent, "No code is saved.");
  assert.equal(page.line("saved-row").hidden, true);
  assert.equal(page.holds(CODE), false);
});
