// The page side of the browser extension's links: the main window's box and Fetch Info, the
// notices, the Advanced > Browser extension dialog, and the one line on the Subscriptions page.
// The shell has already checked every link (browser_link.test.mjs); the page only places it.
import { test, after } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { bootPage, bootSubsPage, en, CURRENT_APP_VERSION } from "./harness.mjs";

const S = en.strings;
const settle = (ms = 40) => new Promise((r) => setTimeout(r, ms));
const windows = [];
after(() => windows.forEach((w) => w.close()));
const CODE = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";

async function boot({ state = { supported: true, code: null }, api = true, keepWhatsNew = false } = {}) {
  const ctl = { arrived: null, notice: null, state, made: 0, copied: [], infoCalls: [] };
  const t = await bootPage({
    onFetch: (u, o) => {
      if (u === "/api/info" || u === "/api/playlist") { ctl.infoCalls.push(JSON.parse(o.body).url); return new Promise(() => {}); }
    },
    prep(w) {
      w.focus = () => {};   // jsdom has no window.focus; the box append calls it
      if (!api) return;
      w.electronAPI = {
        platform: "win",
        onReceiveUrl() {}, onThemeChanged() {},
        onLinkArrived: (cb) => { ctl.arrived = cb; },
        onLinkNotice: (cb) => { ctl.notice = cb; },
        linkCodeGet: async () => ctl.state,
        linkCodeNew: async () => { ctl.made++; ctl.state = { supported: true, code: ctl.made === 1 ? CODE : "B".repeat(26) }; return ctl.state; },
      };
      Object.defineProperty(w.navigator, "clipboard", { value: { writeText: async (s) => { ctl.copied.push(s); } } });
    },
  });
  windows.push(t.w);
  const d = t.d;
  // A fresh test page has seen no version yet, so What's new opens over it, as after an update.
  // That window holds a link's Fetch Info back (the overlay guard); close it, as a person would.
  const wn = d.getElementById("whats-new-modal");
  if (keepWhatsNew) assert.notEqual(wn.style.display, "none");
  else wn.style.display = "none";
  return {
    ...t, ctl,
    box: () => d.getElementById("urls").value,
    toasts: () => [...d.querySelectorAll("#toasts .toast")].map((x) => x.textContent),
    shown: (id) => d.getElementById(id).style.display !== "none",
    click: async (id) => { d.getElementById(id).click(); await settle(); },
  };
}

test("send: the address goes into the box, after what is there, and a repeat is skipped", async () => {
  const t = await boot();
  t.d.getElementById("urls").value = "https://e.com/a";
  t.ctl.arrived({ url: "https://e.com/it's", fetch: false });
  t.ctl.arrived({ url: "https://e.com/it's", fetch: false });
  assert.equal(t.box(), "https://e.com/a\nhttps://e.com/it's");
  await settle();
  assert.deepEqual(t.ctl.infoCalls, [], "send never fetches");
});

test("a link or a notice that comes before the settings have been read waits for them", async () => {
  // The shell hands a link over when the page has loaded, whether or not /api/settings has answered.
  const waiting = [], infoCalls = [];
  let arrived, notice;
  const t = await bootPage({
    onFetch: (u, o) => {
      if (u === "/api/settings") return new Promise((r) => waiting.push(r));
      if (u === "/api/info" || u === "/api/playlist") { infoCalls.push(JSON.parse(o.body).url); return new Promise(() => {}); }
    },
    prep(w) {
      w.focus = () => {};
      w.electronAPI = {
        platform: "win", onReceiveUrl() {}, onThemeChanged() {},
        onLinkArrived: (cb) => { arrived = cb; }, onLinkNotice: (cb) => { notice = cb; },
        linkCodeGet: async () => ({ supported: true, code: null }), linkCodeNew: async () => ({ error: "unused" }),
      };
    },
  });
  windows.push(t.w);
  const box = () => t.d.getElementById("urls").value;
  assert.ok(waiting.length > 0, "the settings have not been answered yet");
  assert.equal(typeof arrived, "function", "the page listens for a link already");
  assert.equal(typeof notice, "function", "and for a notice");
  arrived({ url: "https://e.com/first", fetch: false });
  arrived({ url: "https://e.com/second", fetch: true });
  notice("too_late");
  assert.equal(box(), "", "nothing is placed before the settings are known");
  assert.deepEqual(infoCalls, []);
  waiting.splice(0).forEach((r) => r({ ok: true, json: async () => ({ language: "en", last_seen_version: CURRENT_APP_VERSION }) }));
  await settle(120);
  assert.equal(box(), "https://e.com/first\nhttps://e.com/second", "both are placed, in their order");
  assert.ok(infoCalls.length > 0, "Fetch Info was pressed");
  assert.deepEqual([...t.d.querySelectorAll("#toasts .toast")].map((x) => x.textContent), [S["toast.link.too_late"]], "the notice shows, and each is taken once");
  arrived({ url: "https://e.com/third", fetch: false });
  assert.ok(box().endsWith("https://e.com/third"), "a later link goes in at once");
});

test("fetch: the address goes in and Fetch Info is pressed; while a fetch runs it is only added", async () => {
  const t = await boot();
  t.ctl.arrived({ url: "https://e.com/1", fetch: true });
  await settle(80);
  assert.deepEqual(t.ctl.infoCalls.length > 0, true, "Fetch Info ran");
  assert.equal(t.d.getElementById("fetch-btn").disabled, true, "the fetch is still going (held)");
  t.ctl.arrived({ url: "https://e.com/2", fetch: true });
  assert.ok(t.box().endsWith("https://e.com/2"));
  assert.ok(t.toasts().includes(S["toast.link.fetch_busy"]));
});

test("fetch: only the new link is read, not again the ones a fetch has taken from the box before", async () => {
  const read = [];
  let arrived;
  const t = await bootPage({
    settings: { last_seen_version: CURRENT_APP_VERSION },
    onFetch: (u, o) => {
      if (u === "/api/playlist") { read.push(JSON.parse(o.body).url); return { ok: true, json: async () => ({ is_playlist: true, entries: [{ url: "https://e.com/v0", title: "v0" }, { url: "https://e.com/v1", title: "v1" }] }) }; }
      if (u === "/api/info") return new Promise(() => {});
    },
    prep(w) {
      w.focus = () => {};
      w.electronAPI = { platform: "win", onReceiveUrl() {}, onThemeChanged() {}, onLinkArrived: (cb) => { arrived = cb; }, onLinkNotice() {},
        linkCodeGet: async () => ({ supported: true, code: null }), linkCodeNew: async () => ({ error: "unused" }) };
    },
  });
  windows.push(t.w);
  arrived({ url: "https://e.com/list", fetch: true }); await settle(80);
  t.d.getElementById("cancel-fetch-btn").click(); await settle();   // the playlist is stopped
  arrived({ url: "https://e.com/sent", fetch: false });             // sent without fetch: nothing has read it yet
  arrived({ url: "https://e.com/other", fetch: true }); await settle(80);
  assert.deepEqual(read, ["https://e.com/list", "https://e.com/sent", "https://e.com/other"]);
  assert.equal(t.d.getElementById("urls").value.split("\n").length, 3, "the box keeps them all");
});

test("the box takes at most 100 lines from links", async () => {
  const t = await boot();
  t.d.getElementById("urls").value = Array.from({ length: 100 }, (_, i) => "https://e.com/" + i).join("\n");
  t.ctl.arrived({ url: "https://e.com/new", fetch: true });
  assert.ok(!t.box().includes("https://e.com/new"));
  assert.ok(t.toasts().includes(S["toast.link.box_full"]));
  await settle();
  assert.deepEqual(t.ctl.infoCalls, [], "nothing fetched");
});

test("the notices from the shell show in the person's language, unknown kinds show nothing", async () => {
  const t = await boot();
  for (const k of ["ignored", "too_late", "too_many", "edition_portable", "edition_appimage", "something_else"]) t.ctl.notice(k);
  assert.deepEqual(t.toasts(), [S["toast.link.ignored"], S["toast.link.too_late"], S["toast.link.too_many"],
    S["toast.link.edition_portable"], S["toast.link.edition_appimage"]]);
  assert.equal(S["toast.link.too_late"], "A link from the browser arrived too late. Send it again.");
});

test("a fetch link while any of the three overlays shows: added, not fetched, and a toast; afterwards it fetches", async () => {
  const make = {
    "modal-backdrop": (d) => { const m = d.getElementById("help-modal"); m.style.display = "flex"; return () => { m.style.display = "none"; }; },
    "upd-backdrop": (d) => { const e = d.createElement("div"); e.className = "upd-backdrop"; d.body.appendChild(e); return () => e.remove(); },
    "egm-dialog-overlay": (d) => { const e = d.createElement("div"); e.className = "egm-dialog-overlay"; d.body.appendChild(e); return () => e.remove(); },
  };
  for (const [cls, open] of Object.entries(make)) {
    const t = await boot();
    const close = open(t.d);
    t.ctl.arrived({ url: "https://e.com/" + cls, fetch: true });
    await settle();
    assert.ok(t.box().includes("https://e.com/" + cls), cls + ": added");
    assert.deepEqual(t.ctl.infoCalls, [], cls + ": not fetched");
    assert.ok(t.toasts().includes(S["toast.link.fetch_waiting"]), cls);
    close();
    t.ctl.arrived({ url: "https://e.com/after", fetch: true });
    await settle(80);
    assert.ok(t.ctl.infoCalls.length > 0, cls + ": fetched once the overlay is gone");
  }
  assert.equal(S["toast.link.fetch_waiting"], "Added. Close the open window, then press Fetch Info.");
});

test("What's new open after an update holds a fetch link's Fetch Info back too", async () => {
  const t = await boot({ keepWhatsNew: true });
  t.ctl.arrived({ url: "https://e.com/wn", fetch: true });
  await settle();
  assert.deepEqual(t.ctl.infoCalls, []);
  assert.ok(t.toasts().includes(S["toast.link.fetch_waiting"]));
});

test("the guard knows every overlay class the main window uses", () => {
  const page = readFileSync(process.env.EGM_RENDERED_PAGE || "/tmp/egm_rendered_index.html", "utf8");
  const guard = JSON.parse(page.match(/const LINK_OVERLAY_CLASSES = (\[[^\]]*\]);/)[1].replace(/'/g, '"'));
  const used = new Set();
  const add = (s) => s.split(/\s+/).filter((c) => /backdrop|overlay/.test(c)).forEach((c) => used.add(c));
  for (const m of page.matchAll(/class="([^"]*)"/g)) add(m[1]);
  for (const m of page.matchAll(/(?:className\s*=\s*|classList\.(?:add|toggle)\()\s*['"`]([^'"`]*)['"`]/g)) add(m[1]);
  for (const m of page.matchAll(/\.([A-Za-z][\w-]*(?:backdrop|overlay)[\w-]*)\b/g)) used.add(m[1]);
  assert.deepEqual([...used].sort(), [...guard].sort(), "a new overlay class must be added to the guard");
});

test("Advanced > Browser extension: Get the extension comes before Pairing code and opens our own page in the browser", async () => {
  const t = await boot();
  const link = t.d.getElementById("adv-ext-page-link");
  // The address is in released apps from here on: the page must stay there.
  assert.equal(link.getAttribute("href"), "https://egerena.com/apps/egm-extension.html");
  assert.equal(link.target, "_blank", "the shell opens it in the default browser, never in the app's own window");
  assert.equal(link.textContent.trim(), S["advanced.btn.extension_page"]);
  assert.equal(link.title, S["tooltip.extension_page"]);
  assert.equal(link.nextElementSibling.id, "adv-link-btn");
});

test("the pairing code's field has the window's own style hidden and shown, and the full width for the 26 characters", async () => {
  const t = await boot({ state: { supported: true, code: CODE } });
  await t.click("adv-link-btn");
  const input = t.d.getElementById("link-code-input");
  const rule = [...t.d.styleSheets].flatMap((s) => [...s.cssRules]).filter((r) => r.selectorText && /^\.modal input\[type=/.test(r.selectorText));
  assert.equal(rule.length, 2, "the field and its focus");
  assert.equal(input.type, "password");
  assert.ok(input.matches(rule[0].selectorText), "hidden: not the browser's own white field");
  await t.click("link-show-btn");
  assert.equal(input.type, "text");
  assert.ok(input.matches(rule[0].selectorText), "shown");
  assert.equal(input.style.width, "100%");
  assert.ok(![...input.parentElement.children].some((e) => e.tagName === "BUTTON"), "no button takes room next to it");
});

test("Advanced > Browser extension: no code until asked, then shown hidden, Show, Copy, New code asks first", async () => {
  const t = await boot();
  assert.equal(t.d.querySelector('[data-i18n="advanced.section.browser_extension"]').textContent, S["advanced.section.browser_extension"]);
  assert.ok(!t.shown("link-modal"));
  await t.click("adv-link-btn");
  assert.ok(t.shown("link-modal") && t.shown("link-none") && !t.shown("link-has-code") && !t.shown("link-unsupported"));
  assert.equal(t.ctl.made, 0, "opening the dialog makes nothing");
  await t.click("link-make-btn");
  const input = t.d.getElementById("link-code-input");
  assert.ok(t.shown("link-has-code") && !t.shown("link-none"));
  assert.equal(input.value, CODE);
  assert.equal(input.type, "password", "hidden until Show");
  await t.click("link-show-btn");
  assert.equal(input.type, "text");
  assert.equal(t.d.getElementById("link-show-btn").textContent, S["link.modal.btn.hide"]);
  await t.click("link-copy-btn");
  assert.deepEqual(t.ctl.copied, [CODE]);
  assert.ok(t.toasts().includes(S["toast.link.code_copied"]));
  await t.click("link-new-btn");
  assert.ok(t.shown("link-confirm"));
  assert.equal(t.ctl.made, 1, "New code asks before it renews");
  await t.click("link-confirm-cancel-btn");
  assert.ok(!t.shown("link-confirm"));
  assert.equal(input.value, CODE);
  await t.click("link-new-btn");
  await t.click("link-confirm-ok-btn");
  assert.equal(t.ctl.made, 2);
  assert.equal(input.value, "B".repeat(26));
  assert.equal(input.type, "password", "a new code starts hidden");
  await t.click("link-close-btn");
  assert.ok(!t.shown("link-modal"));
  assert.equal(input.value, "", "the code leaves the page when the dialog closes");
  const stored = Object.keys(t.w.localStorage).map((k) => t.w.localStorage.getItem(k)).join("\n");
  assert.ok(!stored.includes(CODE) && !stored.includes("B".repeat(26)), "never in the page storage");
});

test("an existing code opens straight to it; the portable and AppImage say it is not available", async () => {
  const t = await boot({ state: { supported: true, code: CODE } });
  await t.click("adv-link-btn");
  assert.ok(t.shown("link-has-code") && !t.shown("link-none"));
  assert.equal(t.d.getElementById("link-code-input").value, CODE);
  const p = await boot({ state: { supported: false, code: null } });
  await p.click("adv-link-btn");
  assert.ok(p.shown("link-unsupported") && !p.shown("link-none") && !p.shown("link-has-code"));
  assert.equal(p.d.getElementById("link-unsupported").textContent, S["link.modal.unsupported"]);
});

test("the code file could not be read: the dialog offers neither the code nor Make code", async () => {
  const t = await boot({ state: { supported: true, code: null, error: true } });
  await t.click("adv-link-btn");
  assert.ok(t.shown("link-read-failed") && !t.shown("link-none") && !t.shown("link-has-code") && !t.shown("link-unsupported"));
  assert.equal(t.d.getElementById("link-read-failed").textContent, S["link.modal.read_failed"]);
  assert.equal(S["link.modal.read_failed"], "The pairing code could not be read. Close this window and try again.");
  assert.equal(t.d.getElementById("link-code-input").value, "");
  const ok = await boot({ state: { supported: true, code: CODE } });
  await ok.click("adv-link-btn");
  assert.ok(!ok.shown("link-read-failed"));
});

test("outside the app (no shell), the Browser extension section is not shown", async () => {
  const t = await boot({ api: false });
  assert.ok(!t.shown("adv-link-section"));
});

test("Subscriptions: a link added in the background says so in one line", async () => {
  let cb = null;
  const t = await bootSubsPage({ api: { onLinkAddedInBackground: (f) => { cb = f; } } });
  windows.push(t.w);
  assert.equal(typeof cb, "function");
  assert.equal(t.d.getElementById("link-added-note"), null);
  cb();
  const note = t.d.getElementById("link-added-note");
  assert.equal(note.textContent, S["subscriptions.link_added"]);
  assert.equal(note.getAttribute("role"), "status");
  cb();
  assert.equal(t.d.querySelectorAll("#link-added-note").length, 1, "one line, not a pile");
});
