// The browser extension's links (egmdownloader://), main.js "Browser extension links": the block is
// the same in the three shells, so it is run here against stubs, once per shell for the glue.
// Any website can open such a link, so only one http(s) address with the pairing code gets in.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, mkdtempSync, statSync, readdirSync } from "node:fs";
import { tmpdir } from "node:os";
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const repo = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const SHELLS = ["windows", "mac", "linux"];
const BEGIN = "// ── Browser extension links (egmdownloader://) · BEGIN";
const END = "// ── Browser extension links · END";
const srcOf = (shell) => readFileSync(path.join(repo, shell, "electron", "main.js"), "utf8");
function blockOf(src) {
  const a = src.indexOf(BEGIN), b = src.indexOf(END);
  assert.ok(a > 0 && b > a, "block markers found");
  return src.slice(a, src.indexOf("\n", b) + 1);
}

const CODE = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";       // 26 letters of the base32 alphabet
const enc = encodeURIComponent;
// What the extension does: encodeURIComponent, then ! ' ( ) * as well.
const extEnc = (s) => encodeURIComponent(s).replace(/[!'()*]/g, c => "%" + c.charCodeAt(0).toString(16).toUpperCase());
const link = (action, url, code = CODE, enc_ = extEnc) => `egmdownloader://${action}?v=1&url=${enc_(url)}&code=${code}`;

function win(name) {
  const sent = [];
  const listeners = {};
  return {
    name, sent, visible: true, minimized: false, destroyed: false, calls: [],
    isDestroyed() { return this.destroyed; }, isMinimized() { return this.minimized; },
    isVisible() { return this.visible; },
    restore() { this.calls.push("restore"); this.minimized = false; },
    show() { this.calls.push("show"); this.visible = true; },
    focus() { this.calls.push("focus"); },
    webContents: {
      send: (ch, arg) => sent.push(arg === undefined ? [ch] : [ch, arg]),
      on: (ev, fn) => { listeners[ev] = fn; },
      fire: (ev) => listeners[ev] && listeners[ev](),
    },
  };
}

// The block plus a little glue, as one shell: returns the pieces a test pokes at.
function load({ unsupported = null, argv = ["EGM Downloader.exe"], code = CODE, now = 1_000_000 } = {}) {
  const dir = mkdtempSync(path.join(tmpdir(), "egm-link-"));
  if (code) fs.writeFileSync(path.join(dir, "browser-link-code"), code);
  const appEvents = {}, handlers = {}, logs = [];
  const clock = { now };
  const ctx = {
    console: { log: (m) => logs.push(String(m)), warn: (m) => logs.push(String(m)) },
    path, fs, crypto, URL, Array, Object, Math, Infinity,
    Date: { now: () => clock.now },
    process: { argv },
    app: {
      on: (ev, fn) => { appEvents[ev] = fn; },
      getPath: (k) => { assert.equal(k, "userData"); return dir; },
    },
    ipcMain: { handle: (ch, fn) => { handlers[ch] = fn; } },
    isTrustedSender: (e) => !!(e && e.trusted),
    _unsupported: unsupported,
    mainWindow: null, subsWindow: null, shown: [],
  };
  ctx._showMain = () => ctx.shown.push("main");
  const src = blockOf(srcOf("windows"));
  vm.runInNewContext(
    "var mainWindow = null, subsWindow = null; const LINK_UNSUPPORTED = _unsupported;\n" +
    "function linkShowMain() { _showMain(); }\n" +
    src +
    "\nthis.parseLink = parseLink; this.takeLink = takeLink; this.linkFromArgs = linkFromArgs; this.makeLinkCode = makeLinkCode;" +
    "\nthis.setMain = (w) => { mainWindow = w; }; this.setSubs = (w) => { subsWindow = w; };",
    ctx,
  );
  const main = win("main");
  ctx.setMain(main);
  // The page loads: the block learns that from browser-window-created and did-finish-load.
  const ready = () => { appEvents["browser-window-created"]({}, main); main.webContents.fire("did-finish-load"); };
  return { ctx, dir, main, ready, appEvents, handlers, logs, clock };
}
const arrived = (w) => w.sent.filter(s => s[0] === "link-arrived").map(s => s[1]);
const notices = (w) => w.sent.filter(s => s[0] === "link-notice").map(s => s[1]);

test("the block is byte identical in the three shells, and each shell has its glue", () => {
  const blocks = SHELLS.map(s => blockOf(srcOf(s)));
  assert.equal(blocks[1], blocks[0], "mac block = windows block");
  assert.equal(blocks[2], blocks[0], "linux block = windows block");
  assert.match(srcOf("windows"), /const LINK_UNSUPPORTED = _isPortable \? 'portable' : null;/);
  assert.match(srcOf("linux"), /const LINK_UNSUPPORTED = insideAppImage\(process\.env, process\.execPath\) \? 'appimage' : null;/);
  assert.match(srcOf("mac"), /const LINK_UNSUPPORTED = null;/);
  for (const s of SHELLS) {
    assert.match(srcOf(s), /app\.on\('second-instance', \(_event, argv\) => \{\n[^\n]*\n  if \(linkFromArgs\(argv\)\) return;\n/, s);
    assert.ok(!/setAsDefaultProtocolClient/.test(srcOf(s)), s + ": the app never registers itself");
  }
  assert.match(srcOf("mac"), /app\.focus\(\{ steal: true \}\)/);
});

test("parseLink: the two actions, and what goes into the box is the address as URL writes it", () => {
  const { ctx } = load();
  assert.deepEqual({ ...ctx.parseLink(link("send", "https://example.com/watch?v=abc&t=1")) },
    { action: "send", url: "https://example.com/watch?v=abc&t=1", code: CODE });
  assert.deepEqual({ ...ctx.parseLink(link("fetch", "http://Example.COM")) },
    { action: "fetch", url: "http://example.com/", code: CODE });
  // one / after the action, any order, the scheme in capitals
  assert.ok(ctx.parseLink(`egmdownloader://send/?code=${CODE}&url=${enc("https://a.example/")}&v=1`));
  assert.ok(ctx.parseLink(`EGMDOWNLOADER://send?v=1&url=${enc("https://a.example/")}&code=${CODE}`));
});

test("parseLink: an address with an apostrophe, as the extension encodes it (%27), is taken", () => {
  const { ctx } = load();
  const addr = "https://example.com/it's-a-video_(live)!*";
  const l = link("send", addr);
  assert.ok(!/['!()*]/.test(l), "the extension's link has no raw ' ! ( ) *");
  const r = ctx.parseLink(l);
  assert.ok(r, "taken");
  assert.equal(r.url, new URL(addr).href);
  assert.match(r.url, /it's-a-video/);
});

test("parseLink: a raw apostrophe, quote or other unsafe character in the link is refused", () => {
  const { ctx } = load();
  const bare = `egmdownloader://send?v=1&url=https://example.com/it's&code=${CODE}`;
  assert.equal(ctx.parseLink(bare), null, "bare '");
  assert.equal(ctx.parseLink(link("send", "https://example.com/it's", CODE, enc)), null, "encodeURIComponent alone leaves ' raw");
  for (const bad of ['"', "<", ">", "\\", "`", " ", "\t", "\n", "\x7f", "é"]) {
    assert.equal(ctx.parseLink(`egmdownloader://send?v=1&url=https://a.example/${bad}&code=${CODE}`), null, JSON.stringify(bad));
  }
});

test("parseLink: everything else that is off is refused", () => {
  const { ctx } = load();
  const ok = (u) => link("send", u);
  const bad = [
    "", "egmdownloader:", "https://example.com/",
    link("open", "https://a.example/"), link("send", "https://a.example/").replace("v=1", "v=2"),
    `egmdownloader://send?url=${enc("https://a.example/")}&code=${CODE}`,                          // no v
    `egmdownloader://send?v=1&code=${CODE}`,                                                      // no url
    `egmdownloader://send?v=1&url=${enc("https://a.example/")}`,                                  // no code
    link("send", "https://a.example/") + "&v=1",                                                  // twice
    link("send", "https://a.example/") + "&extra=1",
    link("send", "https://a.example/") + "#x",
    `egmdownloader://send/x?v=1&url=${enc("https://a.example/")}&code=${CODE}`,
    `egmdownloader://user@send?v=1&url=${enc("https://a.example/")}&code=${CODE}`,
    `egmdownloader://send:8080?v=1&url=${enc("https://a.example/")}&code=${CODE}`,
    link("send", "https://a.example/", CODE.toLowerCase()), link("send", "https://a.example/", CODE.slice(1)),
    link("send", "https://a.example/", CODE.slice(0, 25) + "1"),
    ok("file:///etc/passwd"), ok("javascript:alert(1)"), ok("ftp://a.example/"), ok("data:text/html,x"),
    ok("https://user:pw@a.example/"), ok("https://user@a.example/"), ok("https://"), ok("not a url"),
    ok("https://a.example/\u0000"), ok("https://a.example/ x"),
    ok("https://a.example/" + "a".repeat(2048)),
    `egmdownloader://send?v=1&url=${enc("https://a.example/")}&code=${CODE}&x=%zz`,
    "egmdownloader://send?v=1&url=" + "a".repeat(4100),
  ];
  for (const b of bad) assert.equal(ctx.parseLink(b), null, b.slice(0, 120));
  assert.ok(ctx.parseLink(ok("https://a.example/" + "a".repeat(2000))), "2048 or under is fine");
});

test("parseLink: the whole link may be at most 4096 characters, even when the address is under 2048", () => {
  const { ctx } = load();
  // Each "/" in the address is 3 characters in the link (%2F), so an address well under 2048
  // characters can make a link over 4096: the cap on the whole link does its own work.
  const addrFor = (total) => {
    const base = "https://a.example/" + "/".repeat(1000);
    const over = link("send", base).length;
    return base + "a".repeat(total - over);
  };
  const atLimit = addrFor(4096), overLimit = addrFor(4097);
  assert.equal(link("send", atLimit).length, 4096);
  assert.equal(link("send", overLimit).length, 4097);
  assert.ok(overLimit.length < 2048, "the address alone is under its own 2048 cap");
  const r = ctx.parseLink(link("send", atLimit));
  assert.ok(r, "4096 is taken");
  assert.equal(r.url, new URL(atLimit).href);
  assert.equal(ctx.parseLink(link("send", overLimit)), null, "4097 is refused");
});

test("the pairing code: 26 base32 letters from 16 bytes, made only on request, file mode 0600", async () => {
  const { ctx, dir, handlers } = load({ code: null });
  assert.equal(ctx.makeLinkCode(Buffer.alloc(16)), "A".repeat(26));
  assert.equal(ctx.makeLinkCode(Buffer.alloc(16, 255)), "7".repeat(25) + "4");
  assert.deepEqual({ ...await handlers["link-code-get"]({ trusted: true }) }, { supported: true, code: null });
  assert.equal(await handlers["link-code-get"]({ trusted: false }), null, "untrusted sender");
  assert.equal(await handlers["link-code-new"]({ trusted: false }), null, "untrusted sender");
  assert.deepEqual(readdirSync(dir), [], "nothing made until asked");
  const made = await handlers["link-code-new"]({ trusted: true });
  assert.match(made.code, /^[A-Z2-7]{26}$/);
  const file = path.join(dir, "browser-link-code");
  assert.equal(readFileSync(file, "utf8"), made.code);
  if (process.platform !== "win32") assert.equal(statSync(file).mode & 0o777, 0o600);
  assert.deepEqual(readdirSync(dir), ["browser-link-code"], "no temp file left");
  const again = await handlers["link-code-new"]({ trusted: true });
  assert.notEqual(again.code, made.code, "New code renews it");
  assert.equal((await handlers["link-code-get"]({ trusted: true })).code, again.code);
  assert.equal(Object.keys(handlers).length, 2, "no IPC sets a given code");
});

test("the code is never logged, and the address only by its host", () => {
  const { ctx, ready, logs } = load();
  ready();
  ctx.takeLink(link("send", "https://secret.example/path/token?q=private"));
  ctx.takeLink(link("send", "https://secret.example/", "B".repeat(26)));
  const all = logs.join("\n");
  assert.ok(!all.includes(CODE) && !all.includes("B".repeat(26)), "no code in the log");
  assert.ok(!/path\/token|private/.test(all), "no path or query in the log");
  assert.match(all, /send, host secret\.example/);
});

test("a valid send goes to the box and brings the main window forward; fetch asks for Fetch Info", () => {
  const { ctx, ready, main, clock } = load();
  ready();
  ctx.takeLink(link("send", "https://a.example/1"));
  clock.now += 20000;
  ctx.takeLink(link("fetch", "https://a.example/2"));
  assert.deepEqual(arrived(main).map(x => ({ ...x })),
    [{ url: "https://a.example/1", fetch: false }, { url: "https://a.example/2", fetch: true }]);
  assert.deepEqual(ctx.shown, ["main", "main"]);
});

test("a link may start Fetch Info at most once every 10 seconds", () => {
  const { ctx, ready, main, clock } = load();
  ready();
  ctx.takeLink(link("fetch", "https://a.example/1"));
  clock.now += 9999;
  ctx.takeLink(link("fetch", "https://a.example/2"));
  clock.now += 1;
  ctx.takeLink(link("fetch", "https://a.example/3"));
  assert.deepEqual(arrived(main).map(x => x.fetch), [true, false, true]);
});

test("a link without the right code: nothing in the box, no window forward, one notice a minute", () => {
  const { ctx, ready, main, clock } = load();
  ready();
  ctx.takeLink(link("fetch", "https://a.example/", "B".repeat(26)));
  ctx.takeLink(link("send", "https://a.example/", "C".repeat(26)));
  ctx.takeLink("egmdownloader://send?v=1&url=https://a.example/'&code=" + CODE);
  assert.deepEqual(arrived(main), []);
  assert.deepEqual(ctx.shown, []);
  assert.deepEqual(notices(main), ["ignored"]);
  clock.now += 60000;
  ctx.takeLink(link("send", "https://a.example/", "B".repeat(26)));
  assert.deepEqual(notices(main), ["ignored", "ignored"]);
});

test("no code made yet: even a well formed link is ignored", () => {
  const { ctx, ready, main } = load({ code: null });
  ready();
  ctx.takeLink(link("send", "https://a.example/"));
  assert.deepEqual(arrived(main), []);
  assert.deepEqual(notices(main), ["ignored"]);
});

test("two counters: links from a website never use up the extension's 20 a minute", () => {
  const { ctx, ready, main, clock, logs } = load();
  ready();
  for (let i = 0; i < 50; i++) ctx.takeLink(link("send", "https://a.example/" + i, "B".repeat(26)));
  const logged = logs.filter(l => /ignored/.test(l)).length;
  assert.equal(logged, 20, "over the cap: dropped silently, no log line");
  for (let i = 0; i < 20; i++) ctx.takeLink(link("send", "https://ok.example/" + i));
  assert.equal(arrived(main).length, 20, "the extension's links still go through");
  ctx.takeLink(link("send", "https://ok.example/21"));
  assert.equal(arrived(main).length, 20, "the 21st valid link in a minute is not");
  assert.deepEqual(notices(main), ["ignored", "too_many"]);
  clock.now += 60000;
  ctx.takeLink(link("send", "https://ok.example/22"));
  assert.equal(arrived(main).length, 21, "a minute later it goes through again");
});

test("Subscriptions open: the link goes to the hidden main window's box, never fetches, Subscriptions comes forward", () => {
  const { ctx, ready, main } = load();
  ready();
  main.visible = false;
  const subs = win("subs");
  subs.minimized = true;
  ctx.setSubs(subs);
  ctx.takeLink(link("fetch", "https://a.example/"));
  assert.deepEqual(arrived(main).map(x => ({ ...x })), [{ url: "https://a.example/", fetch: false }]);
  assert.deepEqual(ctx.shown, [], "the main window stays hidden");
  assert.deepEqual(subs.calls, ["restore", "show", "focus"]);
  assert.deepEqual(subs.sent, [["link-added-in-background"]]);
});

test("cold start: links wait for the page, in order, only the last fetch fetches, at most 20", () => {
  const { ctx, ready, main } = load();
  ctx.takeLink(link("fetch", "https://a.example/1"));
  ctx.takeLink(link("send", "https://a.example/2"));
  ctx.takeLink(link("fetch", "https://a.example/3"));
  ctx.takeLink(link("send", "https://a.example/4"));
  ctx.takeLink(link("send", "https://a.example/5", "B".repeat(26)));
  assert.deepEqual(main.sent, [], "nothing before the page has loaded");
  ready();
  assert.deepEqual(arrived(main).map(x => [x.url, x.fetch]), [
    ["https://a.example/1", false], ["https://a.example/2", false],
    ["https://a.example/3", true], ["https://a.example/4", false],
  ]);
  assert.deepEqual(notices(main), ["ignored"], "the notice waits for the page too");
  const q = load();
  for (let i = 0; i < 20; i++) q.ctx.takeLink(link("send", "https://a.example/" + i));
  q.clock.now += 60000;
  for (let i = 20; i < 25; i++) q.ctx.takeLink(link("send", "https://a.example/" + i));
  q.ready();
  const urls = arrived(q.main).map(x => x.url);
  assert.equal(urls.length, 20);
  assert.equal(urls[0], "https://a.example/5", "the oldest are let go first");
});

test("a link on the command line: one is taken, more than one are all ignored", () => {
  const one = load({ argv: ["EGM Downloader.exe", "--", link("send", "https://a.example/")] });
  one.ready();
  assert.deepEqual(arrived(one.main).map(x => x.url), ["https://a.example/"], "cold start via process.argv");
  const { ctx, ready, main } = load();
  ready();
  assert.equal(ctx.linkFromArgs(["x.exe", "--", link("send", "https://a.example/1"), link("send", "https://a.example/2")]), true);
  assert.equal(ctx.linkFromArgs(["x.exe", "--some-switch"]), false, "a normal second start is not a link");
  assert.deepEqual(arrived(main), []);
});

test("macOS open-url: the default is prevented and the link is taken", () => {
  const { ctx, ready, main, appEvents } = load();
  ready();
  let prevented = false;
  appEvents["open-url"]({ preventDefault: () => { prevented = true; } }, link("send", "https://a.example/"));
  assert.ok(prevented);
  assert.deepEqual(arrived(main).map(x => x.url), ["https://a.example/"]);
});

test("portable and AppImage: links are ignored with one notice for the session, and no code is offered", async () => {
  for (const kind of ["portable", "appimage"]) {
    const { ctx, ready, main, clock, handlers } = load({ unsupported: kind });
    ready();
    ctx.takeLink(link("send", "https://a.example/"));
    clock.now += 3600_000;
    ctx.takeLink(link("send", "https://a.example/"));
    assert.deepEqual(arrived(main), [], kind);
    assert.deepEqual(notices(main), ["edition_" + kind], kind);
    assert.deepEqual({ ...await handlers["link-code-get"]({ trusted: true }) }, { supported: false, code: null });
    assert.equal(await handlers["link-code-new"]({ trusted: true }), null);
  }
});

test("a page reload waits again before links are handed over", () => {
  const { ctx, ready, main } = load();
  ready();
  main.webContents.fire("did-navigate");
  ctx.takeLink(link("send", "https://a.example/"));
  assert.deepEqual(arrived(main), []);
  main.webContents.fire("did-finish-load");
  assert.deepEqual(arrived(main).map(x => x.url), ["https://a.example/"]);
});
