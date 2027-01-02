// Unit tests for popup.js: what the popup does at a click, run against a small stand in for the
// page and for the browser's extension calls. Node's built in test runner, no dependencies.
// The stand in takes its elements from popup.html, so a line the script names must be in the page.
// Run from the browser-extension folder:   node --test tests/link.test.js tests/popup.test.js
// Licence: GNU Affero General Public License v3.0 (see LICENSE).
"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const nodeCrypto = require("node:crypto");
const EgmLink = require("../lib/link.js");

const FOLDER = path.join(__dirname, "..");
const POPUP_JS = fs.readFileSync(path.join(FOLDER, "popup.js"), "utf8");
const POPUP_HTML = fs.readFileSync(path.join(FOLDER, "popup.html"), "utf8");
const ENGLISH = JSON.parse(fs.readFileSync(path.join(FOLDER, "_locales/en/messages.json"), "utf8"));

const CODE = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
const PAGE = "https://example.com/watch?v=abc&t=1";
// Rows 1 and 2 of the known answers: this code, this page, the time 1797300000.
const KNOWN_SEND = "egmdownloader://send?v=2&t=1797300000&url=https%3A%2F%2Fexample.com%2Fwatch%3Fv%3Dabc%26t%3D1&sig=2b67df999b4bc2de68b0ecff6744fb6a61be35633b8e444561b2205a95232196";
const KNOWN_FETCH = "egmdownloader://fetch?v=2&t=1797300000&url=https%3A%2F%2Fexample.com%2Fwatch%3Fv%3Dabc%26t%3D1&sig=7bbd52d3fe137d037d05f45342d8416c44494e744a80e1226aab6f009fd1b1b5";

// Let everything that is ready to run, run.
async function settle() {
  for (let i = 0; i < 5; i++) await new Promise((resolve) => setImmediate(resolve));
}

async function withCrypto(fake, body) {
  const real = Object.getOwnPropertyDescriptor(globalThis, "crypto");
  Object.defineProperty(globalThis, "crypto", { value: fake, configurable: true, writable: true });
  try {
    return await body();
  } finally {
    Object.defineProperty(globalThis, "crypto", real);
  }
}

// A popup: the elements of popup.html, the two extension calls the script reads, and a clock.
// options: code (the saved code, or undefined), url (the tab's address), clock (milliseconds),
// source (popup.js, or a changed copy of it), beforeAnswer (runs before the saved code is given).
async function openPopup(options = {}) {
  const page = {
    elements: new Map(),
    appended: [],       // what was added to the page: the frames that open a link
    tabUpdates: [],     // calls to tabs.update
    queries: [],        // what tabs.query was asked
    closed: 0,          // calls to window.close
    settingsOpened: 0,  // calls to runtime.openOptionsPage
    fades: [],          // lines that were told to fade away
    bodyClasses: [],
    clock: options.clock ?? 1797300000000,
    clockReads: 0,
  };
  for (const [, id, rest] of POPUP_HTML.matchAll(/<\w+ id="([^"]+)"([^>]*)>/g)) {
    page.elements.set(id, {
      id,
      hidden: /\bhidden\b/.test(rest),
      disabled: /\bdisabled\b/.test(rest),
      textContent: "",
      listeners: {},
      addEventListener(type, listener) { this.listeners[type] = listener; },
      remove() { page.elements.delete(this.id); },
      animate(frames, options) {
        const fade = { id, options, cancelled: false, cancel() { this.cancelled = true; } };
        page.fades.push(fade);
        return fade;
      },
    });
  }
  const sandbox = {
    document: {
      getElementById: (id) => page.elements.get(id) ?? null,
      createElement: (tag) => ({ tag, id: "", hidden: false, src: undefined, remove() { page.elements.delete(this.id); } }),
      body: {
        classList: { add: (name) => page.bodyClasses.push(name) },
        appendChild: (node) => { page.appended.push(node); if (node.id) page.elements.set(node.id, node); },
      },
    },
    window: { close: () => { page.closed++; } },
    browser: {
      i18n: { getMessage: (key) => ENGLISH[key]?.message ?? "" },
      storage: { local: { get: async () => {
        if (options.beforeAnswer) await options.beforeAnswer(page);
        return options.code === undefined ? {} : { pairingCode: options.code };
      } } },
      tabs: {
        query: async (what) => { page.queries.push(what); return options.url === undefined ? [] : [{ id: 7, url: options.url }]; },
        update: async (id, change) => { page.tabUpdates.push({ id, change }); },
      },
      runtime: { openOptionsPage: async () => { page.settingsOpened++; } },
    },
    EgmLink,
    Date: { now: () => { page.clockReads++; return page.clock; } },
  };
  sandbox.globalThis = sandbox;
  vm.runInNewContext(options.source ?? POPUP_JS, sandbox, { filename: "popup.js" });
  await settle();
  page.line = (id) => { const e = page.elements.get(id); assert.ok(e, "no element " + id); return e; };
  page.click = (id) => page.line(id).listeners.click();
  page.shown = () => ["no-code", "page-problem", "open-problem", "sign-problem", "handed-over"].filter((id) => !page.line(id).hidden);
  return page;
}

// ── How the link is opened ───────────────────────────────────────────────────

test("OPEN_LINK_IN is \"frame\": a switch to \"tab\" is a deliberate act", () => {
  const lines = POPUP_JS.match(/^\s*const OPEN_LINK_IN = .*$/gm);
  assert.deepEqual(lines, ['  const OPEN_LINK_IN = "frame";']);
});

test("with \"frame\", a click opens the link in a hidden frame and touches no tab", async () => {
  const page = await openPopup({ code: CODE, url: PAGE });
  assert.deepEqual(page.bodyClasses, ["frame-way"]);
  assert.deepEqual(page.shown(), []);
  assert.equal(page.line("send").disabled, false);
  await page.click("send");
  assert.equal(page.appended.length, 1);
  assert.equal(page.appended[0].tag, "iframe");
  assert.equal(page.appended[0].hidden, true);
  assert.equal(page.appended[0].src, KNOWN_SEND);
  assert.deepEqual(page.tabUpdates, []);
  assert.equal(page.closed, 0);
  assert.deepEqual(page.shown(), ["handed-over"]);
  assert.equal(page.line("send").disabled, false);
});

test("the \"tab\" way is still there behind the constant, and opens the same signed link", async () => {
  const source = POPUP_JS.replace('const OPEN_LINK_IN = "frame";', 'const OPEN_LINK_IN = "tab";');
  assert.notEqual(source, POPUP_JS);
  const page = await openPopup({ code: CODE, url: PAGE, source });
  await page.click("fetch");
  assert.deepEqual(page.appended, []);
  assert.equal(JSON.stringify(page.tabUpdates), JSON.stringify([{ id: 7, change: { url: KNOWN_FETCH } }]));
  assert.equal(page.closed, 1);
});

// ── The two actions, the time, the signature ─────────────────────────────────

test("both actions open the known answers for the same inputs", async () => {
  const page = await openPopup({ code: CODE, url: PAGE, clock: 1797300000000 });
  await page.click("send");
  await page.click("fetch");
  assert.deepEqual(page.appended.map((frame) => frame.src), [KNOWN_SEND, KNOWN_FETCH]);
  // The second frame takes the place of the first: one frame in the page at a time.
  assert.equal(page.elements.get("handoff"), page.appended[1]);
});

test("the time in the link is whole seconds, rounded down, read once", async () => {
  const page = await openPopup({ code: CODE, url: PAGE, clock: 1797300000999 });
  await page.click("send");
  assert.equal(page.appended[0].src, KNOWN_SEND);
  assert.equal(page.clockReads, 1);
});

test("the time in the link is the moment of the click, not the moment the link is ready", async () => {
  // The clock runs on by 90 seconds while the popup waits for the saved code.
  const page = await openPopup({ code: CODE, url: PAGE, clock: 1797300000000 });
  const slow = await openPopup({
    code: CODE, url: PAGE, clock: 1797300000000,
    beforeAnswer: (p) => { if (p.clicked) p.clock += 90000; },
  });
  slow.clicked = true;
  await slow.click("send");
  await page.click("send");
  assert.equal(slow.clock, 1797300090000);
  assert.equal(slow.appended[0].src, KNOWN_SEND);
  assert.equal(slow.appended[0].src, page.appended[0].src);
});

test("a later click carries a later time and another signature", async () => {
  const page = await openPopup({ code: CODE, url: PAGE, clock: 1797300000000 });
  await page.click("send");
  page.clock = 1797300001000;
  await page.click("send");
  const [first, second] = page.appended.map((frame) => frame.src);
  assert.match(second, /\?v=2&t=1797300001&/);
  assert.notEqual(first.slice(-64), second.slice(-64));
});

test("the link that is opened never holds the code, and is never the old kind", async () => {
  for (const code of [CODE, "MZXW6YTBOI2DSNRTGQZDKMRUHE", "234567ABCDEFGHIJKLMNOPQRST"]) {
    const page = await openPopup({ code, url: "https://example.com/it's_(live)!*#top" });
    await page.click("send");
    await page.click("fetch");
    assert.equal(page.appended.length, 2);
    for (const frame of page.appended) {
      assert.match(frame.src, /^egmdownloader:\/\/(?:send|fetch)\?v=2&t=[1-9][0-9]{9}&url=[A-Za-z0-9\-_.~%]+&sig=[0-9a-f]{64}$/);
      assert.ok(!frame.src.toUpperCase().includes(code));
      assert.doesNotMatch(frame.src, /v=1|code=/);
    }
  }
});

// ── Nothing before the whole link is there ───────────────────────────────────

test("while the signature is being made nothing is opened; a popup closed then sends nothing", async () => {
  let finish;
  const real = nodeCrypto.webcrypto.subtle;
  const held = {
    subtle: {
      importKey: (...args) => real.importKey(...args),
      sign: (...args) => new Promise((resolve) => { finish = () => resolve(real.sign(...args)); }),
    },
  };
  await withCrypto(held, async () => {
    const page = await openPopup({ code: CODE, url: PAGE });
    const click = page.click("send");
    await settle();
    // The signing call is waiting. A popup that is closed now stays in this state for good.
    assert.equal(typeof finish, "function");
    assert.deepEqual(page.appended, []);
    assert.deepEqual(page.tabUpdates, []);
    assert.deepEqual(page.shown(), []);
    assert.equal(page.line("send").disabled, true);
    assert.equal(page.line("fetch").disabled, true);
    // When the signature does come, the whole link is opened, and only then.
    finish();
    await click;
    assert.deepEqual(page.appended.map((frame) => frame.src), [KNOWN_SEND]);
  });
});

test("signing that fails: nothing is opened and one line says so", async () => {
  const real = nodeCrypto.webcrypto.subtle;
  const fakes = [
    undefined,
    {},
    { subtle: { importKey: () => Promise.reject(new Error("no")), sign: (...a) => real.sign(...a) } },
    { subtle: { importKey: (...a) => real.importKey(...a), sign: () => Promise.reject(new Error("no")) } },
    { subtle: { importKey: (...a) => real.importKey(...a), sign: async () => new ArrayBuffer(31) } },
  ];
  for (const fake of fakes) {
    for (const action of ["send", "fetch"]) {
      await withCrypto(fake, async () => {
        const page = await openPopup({ code: CODE, url: PAGE });
        await page.click(action);
        assert.deepEqual(page.appended, []);
        assert.deepEqual(page.tabUpdates, []);
        assert.equal(page.closed, 0);
        assert.deepEqual(page.shown(), ["sign-problem"]);
      });
    }
  }
  assert.match(POPUP_HTML, /<p id="sign-problem" class="notice bad" hidden><svg [^\n]*<\/svg><span data-i18n="notSigned">This browser could not sign the link\. Nothing was sent\.<\/span><\/p>/);
});

test("after a failed signing, a click that works takes the line away again", async () => {
  const page = await openPopup({ code: CODE, url: PAGE });
  await withCrypto({}, () => page.click("send"));
  assert.deepEqual(page.shown(), ["sign-problem"]);
  await page.click("send");
  assert.deepEqual(page.shown(), ["handed-over"]);
  assert.deepEqual(page.appended.map((frame) => frame.src), [KNOWN_SEND]);
});

test("a clock that gives no ten digit time: nothing is opened", async () => {
  for (const clock of [0, 999999999999, 10000000000000, NaN]) {
    const page = await openPopup({ code: CODE, url: PAGE, clock });
    await page.click("send");
    assert.deepEqual(page.appended, [], String(clock));
    assert.deepEqual(page.shown(), ["sign-problem"]);
  }
});

// ── No code, or a page that cannot be sent ───────────────────────────────────

test("no code saved: nothing is opened, whatever the page, and only the pairing code line shows", async () => {
  for (const url of [PAGE, "about:blank", undefined]) {
    for (const code of [undefined, "", "ABCDEFGHIJKLMNOPQRSTUVWXY", "abcdefghijklmnopqrstuvwxyz"]) {
      const page = await openPopup({ code, url });
      assert.deepEqual(page.shown(), ["no-code"]);
      assert.equal(page.line("send").disabled, true);
      assert.equal(page.line("fetch").disabled, true);
      await page.click("send");
      await page.click("fetch");
      assert.deepEqual(page.appended, []);
      assert.deepEqual(page.tabUpdates, []);
      assert.deepEqual(page.shown(), ["no-code"]);
    }
  }
});

test("a page that cannot be sent: nothing is opened and one line says why", async () => {
  const cases = {
    "about:blank": /only web pages/,
    "https://user:password@example.com/": /user name or password/,
    ["https://example.com/" + "a".repeat(2048)]: /too long/,
    "https://example.com/a b": /no usable address/,
    ["https://example.com/?q=" + CODE]: /^This page cannot be sent: this website may have seen your pairing code\. In the app, open Advanced, Pairing code, click New code, then paste it in the settings\.$/,
  };
  for (const [url, wording] of Object.entries(cases)) {
    const page = await openPopup({ code: CODE, url });
    await page.click("send");
    await page.click("fetch");
    assert.deepEqual(page.appended, [], url);
    assert.deepEqual(page.tabUpdates, []);
    assert.deepEqual(page.shown(), ["page-problem"], url);
    assert.match(page.line("page-problem-text").textContent, wording);
    assert.equal(page.line("page-problem-settings").hidden, !url.includes(CODE), url);
    assert.equal(page.line("send").disabled, true);
  }
});

test("what is sent is the page as it is at the click, not as it was when the popup opened", async () => {
  const options = { code: CODE, url: PAGE };
  const page = await openPopup(options);
  options.url = "about:blank";
  await page.click("send");
  assert.deepEqual(page.appended, []);
  assert.deepEqual(page.shown(), ["page-problem"]);
});

test("a page the person went on to before the click is the one that is sent, and no other tab is asked for", async () => {
  const options = { code: CODE, url: "https://example.org/the-page-before" };
  const page = await openPopup(options);
  options.url = PAGE;
  await page.click("send");
  assert.deepEqual(page.appended.map((frame) => frame.src), [KNOWN_SEND]);
  assert.ok(page.queries.length >= 2);
  for (const what of page.queries) assert.equal(JSON.stringify(what), '{"active":true,"currentWindow":true}');
});

// ── The page's address on show ───────────────────────────────────────────────

test("the address is shown while the page can be sent, without https:// and www.", async () => {
  const cases = {
    [PAGE]: "example.com/watch?v=abc&t=1",
    "https://www.example.com/a": "example.com/a",
    "http://www.example.com/a": "http://www.example.com/a",
    "https://example.com/?next=https://www.example.org/": "example.com/?next=https://www.example.org/",
  };
  for (const [url, shown] of Object.entries(cases)) {
    const page = await openPopup({ code: CODE, url });
    assert.equal(page.line("address").hidden, false);
    assert.equal(page.line("address").textContent, shown);
    await page.click("send");
    assert.equal(page.line("address").textContent, shown);
  }
});

test("a refused page's address is never on show, from the moment the popup opens", async () => {
  const refused = [
    "https://user:password@example.com/",
    "https://example.com/?q=" + CODE,
    "https://example.com/?q=" + CODE.toLowerCase(),
    "about:blank",
    undefined,
  ];
  for (const url of refused) {
    const page = await openPopup({ code: CODE, url });
    // No click yet: the popup has only been opened.
    assert.deepEqual(page.shown(), ["page-problem"], String(url));
    assert.equal(page.line("send").disabled, true);
    for (const element of page.elements.values()) {
      assert.doesNotMatch(element.textContent, /password@|abcdefghijklmnopqrstuvwxyz/i, element.id);
    }
    assert.equal(page.line("address").hidden, true);
    assert.equal(page.line("address").textContent, "");
  }
  const noCode = await openPopup({ url: PAGE });
  assert.equal(noCode.line("address").hidden, true);
  assert.equal(noCode.line("address").textContent, "");
});

test("a page that changed to a refused one before the click: its address is taken away", async () => {
  const options = { code: CODE, url: PAGE };
  const page = await openPopup(options);
  options.url = "https://example.com/?q=" + CODE;
  await page.click("send");
  assert.equal(page.line("address").hidden, true);
  assert.equal(page.line("address").textContent, "");
});

test("the three ways to the settings open them and close the popup", async () => {
  for (const id of ["open-settings", "no-code-settings", "page-problem-settings"]) {
    const page = await openPopup({ code: CODE, url: PAGE });
    await page.click(id);
    assert.equal(page.settingsOpened, 1, id);
    assert.equal(page.closed, 1, id);
  }
});

test("after a click the popup claims only that the link is on its way", () => {
  assert.match(POPUP_HTML, /<p id="handed-over" class="notice" hidden>.*<span data-i18n="onItsWay">On its way\. If your browser asks, allow it\.<\/span><\/p>/);
});

test("the popup and the settings page say which version of the app takes the links", () => {
  assert.match(POPUP_HTML, /<span data-i18n="pairFirst">Pair with the app first \(version 1\.6 or newer\): copy the code /);
  assert.match(POPUP_HTML, /<li data-i18n="helpInstalled">Is the app installed, version 1\.6 or newer\?/);
  assert.match(fs.readFileSync(path.join(FOLDER, "options.html"), "utf8"), /from EGM Downloader 1\.6 or newer \(Advanced, Pairing code\):/);
});

test("nothing in the two pages comes from outside the extension", () => {
  for (const file of ["popup.html", "options.html", "style.css"]) {
    assert.doesNotMatch(fs.readFileSync(path.join(FOLDER, file), "utf8"), /https?:|url\(|@import/, file);
  }
});

// ── "On its way" fades away ──────────────────────────────────────────────────

test("\"On its way\" goes away after 7 seconds, and a new click starts the time again", async () => {
  const page = await openPopup({ code: CODE, url: PAGE });
  await page.click("send");
  await page.click("fetch");
  assert.deepEqual(page.fades.map((fade) => [fade.id, fade.options.delay + fade.options.duration]), [["handed-over", 7000], ["handed-over", 7000]]);
  // The first one must not take the second one's line away early.
  assert.deepEqual(page.fades.map((fade) => fade.cancelled), [true, false]);
  assert.deepEqual(page.shown(), ["handed-over"]);
  page.fades[1].onfinish();
  assert.deepEqual(page.shown(), []);
  assert.equal(page.line("send").disabled, false);
});

test("a line about a problem never fades", async () => {
  const page = await openPopup({ code: CODE, url: PAGE });
  await withCrypto({}, () => page.click("send"));
  assert.deepEqual(page.shown(), ["sign-problem"]);
  assert.deepEqual(page.fades, []);
});

test("no script of the extension prints anything", () => {
  for (const file of ["popup.js", "options.js", "lib/link.js"]) {
    assert.doesNotMatch(fs.readFileSync(path.join(FOLDER, file), "utf8"), /\bconsole\b/, file);
  }
});

test("the browser is told to let the two pages use their own files and the app's link, and nothing else", () => {
  const manifest = JSON.parse(fs.readFileSync(path.join(FOLDER, "manifest.json"), "utf8"));
  assert.deepEqual(manifest.content_security_policy, {
    extension_pages: "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; frame-src egmdownloader:",
  });
});

// ── What the manifest says ───────────────────────────────────────────────────

test("the manifest asks for two permissions, and tells Firefox that the page's address leaves the browser", () => {
  const manifest = JSON.parse(fs.readFileSync(path.join(FOLDER, "manifest.json"), "utf8"));
  assert.deepEqual(manifest.permissions, ["activeTab", "storage"]);
  assert.equal(manifest.host_permissions, undefined);
  // Mozilla counts data handed to another program on the same computer. "none" would not be true.
  assert.deepEqual(manifest.browser_specific_settings.gecko.data_collection_permissions, { required: ["browsingActivity"] });
});

test("the manifest has these keys and no others: no script in pages, nothing in the background, nothing open to pages", () => {
  const manifest = JSON.parse(fs.readFileSync(path.join(FOLDER, "manifest.json"), "utf8"));
  assert.deepEqual(Object.keys(manifest).sort(), [
    "action", "browser_specific_settings", "content_security_policy", "default_locale", "description", "icons", "manifest_version", "name", "options_ui",
    "permissions", "version",
  ]);
  // Firefox knows the extension by this. Another one would be another extension to it, without the saved code.
  assert.equal(manifest.browser_specific_settings.gecko.id, "send-to-egm-downloader@egmdownloader.app");
});
