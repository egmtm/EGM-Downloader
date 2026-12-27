// The browser extension's links (egmdownloader://, v=2), main.js "Browser extension links": the
// block is the same in the three shells, so it is run here against stubs; the per shell glue is
// checked by text. A link is signed with the pairing code (HMAC-SHA256), carries the time it was
// made, and is taken once. Any website can open such a link, so only a signed, fresh, new one gets in.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, mkdtempSync, statSync, readdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { execFileSync } from "node:child_process";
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

// ── The contract, as the extension builds it ──
const C1 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
const C2 = "MZXW6YTBOI2DSNRTGQZDKMRUHE";
const C3 = "234567ABCDEFGHIJKLMNOPQRST";
const extEnc = (s) => encodeURIComponent(s).replace(/[!'()*]/g, c => "%" + c.charCodeAt(0).toString(16).toUpperCase());
const signedText = (action, t, address) => `egmdownloader/v2\n${action}\n${t}\n${address}`;
const sign = (code, action, t, address) =>
  crypto.createHmac("sha256", Buffer.from(code, "ascii")).update(Buffer.from(signedText(action, t, address), "utf8")).digest("hex");
const build = (code, action, t, address) =>
  `egmdownloader://${action}?v=2&t=${t}&url=${extEnc(address)}&sig=${sign(code, action, t, address)}`;

const T0 = 1797300000;   // Dec 15, 2026, the known answers' time
const KNOWN = [
  [C1, "send", 1797300000, "https://example.com/watch?v=abc&t=1", "2b67df999b4bc2de68b0ecff6744fb6a61be35633b8e444561b2205a95232196",
   "65676d646f776e6c6f616465722f76320a73656e640a313739373330303030300a68747470733a2f2f6578616d706c652e636f6d2f77617463683f763d61626326743d31"],
  [C1, "fetch", 1797300000, "https://example.com/watch?v=abc&t=1", "7bbd52d3fe137d037d05f45342d8416c44494e744a80e1226aab6f009fd1b1b5",
   "65676d646f776e6c6f616465722f76320a66657463680a313739373330303030300a68747470733a2f2f6578616d706c652e636f6d2f77617463683f763d61626326743d31"],
  [C2, "send", 1797300001, "https://example.com/it's_(live)!*#top", "9726160f2ec6d981346d2ff69a5e3b04e81150ecb794866e2e0b9ee2bc88472e",
   "65676d646f776e6c6f616465722f76320a73656e640a313739373330303030310a68747470733a2f2f6578616d706c652e636f6d2f697427735f286c69766529212a23746f70"],
  [C2, "fetch", 1797300002, "https://例え.jp/パス?q=ü&list=PL1+2", "9f0909bbc0b6aa287eeb59555263c3dc9871115ad1f45320cd00bef2f510b88c",
   "65676d646f776e6c6f616465722f76320a66657463680a313739373330303030320a68747470733a2f2fe4be8be381882e6a702fe38391e382b93f713dc3bc266c6973743d504c312b32"],
  [C3, "send", 1797300003, "http://Example.COM", "caed201e2b06c38303e92675d34212e56cc6b0d0a5db18c43f38eb9380c42f83",
   "65676d646f776e6c6f616465722f76320a73656e640a313739373330303030330a687474703a2f2f4578616d706c652e434f4d"],
  [C2, "send", 1797300004, "https://example.com/a%20b%2Fc?q=%E2%9C%93&r=50%25+1", "dc4ea9a5bd19ab07406c5e5035568bb6ff3c15ebfda39ed5b717d1b7130f578a",
   "65676d646f776e6c6f616465722f76320a73656e640a313739373330303030340a68747470733a2f2f6578616d706c652e636f6d2f6125323062253246633f713d25453225394325393326723d35302532352b31"],
];
const KNOWN_LINKS = [
  "egmdownloader://send?v=2&t=1797300000&url=https%3A%2F%2Fexample.com%2Fwatch%3Fv%3Dabc%26t%3D1&sig=2b67df999b4bc2de68b0ecff6744fb6a61be35633b8e444561b2205a95232196",
  "egmdownloader://fetch?v=2&t=1797300000&url=https%3A%2F%2Fexample.com%2Fwatch%3Fv%3Dabc%26t%3D1&sig=7bbd52d3fe137d037d05f45342d8416c44494e744a80e1226aab6f009fd1b1b5",
  "egmdownloader://send?v=2&t=1797300001&url=https%3A%2F%2Fexample.com%2Fit%27s_%28live%29%21%2A%23top&sig=9726160f2ec6d981346d2ff69a5e3b04e81150ecb794866e2e0b9ee2bc88472e",
  "egmdownloader://fetch?v=2&t=1797300002&url=https%3A%2F%2F%E4%BE%8B%E3%81%88.jp%2F%E3%83%91%E3%82%B9%3Fq%3D%C3%BC%26list%3DPL1%2B2&sig=9f0909bbc0b6aa287eeb59555263c3dc9871115ad1f45320cd00bef2f510b88c",
  "egmdownloader://send?v=2&t=1797300003&url=http%3A%2F%2FExample.COM&sig=caed201e2b06c38303e92675d34212e56cc6b0d0a5db18c43f38eb9380c42f83",
  "egmdownloader://send?v=2&t=1797300004&url=https%3A%2F%2Fexample.com%2Fa%2520b%252Fc%3Fq%3D%25E2%259C%2593%26r%3D50%2525%2B1&sig=dc4ea9a5bd19ab07406c5e5035568bb6ff3c15ebfda39ed5b717d1b7130f578a",
];

// ── A shell, as stubs ──
function win(name) {
  const sent = [], wcOn = {}, winOn = {};
  return {
    name, sent, visible: true, minimized: false, destroyed: false, calls: [],
    isDestroyed() { return this.destroyed; }, isMinimized() { return this.minimized; },
    isVisible() { return this.visible; },
    restore() { this.calls.push("restore"); this.minimized = false; (winOn.restore || []).forEach(f => f()); },
    show() { this.calls.push("show"); this.visible = true; (winOn.show || []).forEach(f => f()); },
    focus() { this.calls.push("focus"); },
    on(ev, fn) { (winOn[ev] = winOn[ev] || []).push(fn); },
    webContents: {
      send: (ch, arg) => sent.push(arg === undefined ? [ch] : [ch, arg]),
      on: (ev, fn) => { (wcOn[ev] = wcOn[ev] || []).push(fn); },
      fire: (ev, ...args) => (wcOn[ev] || []).forEach(f => f({}, ...args)),
    },
  };
}

// The block plus the glue a shell gives it. code: the code file's content (null: no file).
function load({ unsupported = null, coldQuit = true, argv = ["EGM Downloader.exe"], code = C1, nowS = T0 + 5 } = {}) {
  const dir = mkdtempSync(path.join(tmpdir(), "egm-link-"));
  if (code !== null) fs.writeFileSync(path.join(dir, "browser-link-code"), code);
  const appEvents = {}, handlers = {}, logs = [], calls = [];
  const clock = { now: nowS * 1000 };
  const io = { reads: 0, failRead: false };
  const fsStub = {
    ...fs,
    readFileSync: (...a) => {
      io.reads++;
      if (io.failRead) throw Object.assign(new Error("busy"), { code: "EBUSY" });
      return fs.readFileSync(...a);
    },
  };
  const ctx = {
    console: { log: (m) => logs.push(String(m)), warn: (m) => logs.push(String(m)) },
    path, fs: fsStub, crypto, Buffer, URL,
    Date: { now: () => clock.now },
    process: { argv, exit: (c) => calls.push("exit:" + c) },
    app: {
      on: (ev, fn) => { appEvents[ev] = fn; },
      getPath: (k) => { assert.equal(k, "userData"); return dir; },
      releaseSingleInstanceLock: () => calls.push("release"),
      quit: () => calls.push("quit"),
    },
    ipcMain: { handle: (ch, fn) => { handlers[ch] = fn; } },
    isTrustedSender: (e) => !!(e && e.trusted),
    _unsupported: unsupported, _coldQuit: coldQuit, shown: [],
  };
  ctx._showMain = () => ctx.shown.push("main");
  vm.runInNewContext(
    "var mainWindow = null, subsWindow = null; const LINK_UNSUPPORTED = _unsupported; const LINK_COLD_QUIT = _coldQuit;\n" +
    "function linkShowMain() { _showMain(); }\n" + blockOf(srcOf("windows")) +
    "\nthis.parseLink = parseLink; this.linkVerify = linkVerify; this.takeLink = takeLink; this.linkFromArgs = linkFromArgs;" +
    "\nthis.linkFreeArgs = linkFreeArgs; this.makeLinkCode = makeLinkCode; this.newLinkCode = newLinkCode;" +
    "\nthis.seen = () => _linkSeen; this.times = () => _linkTimes;" +
    "\nthis.setMain = (w) => { mainWindow = w; }; this.setSubs = (w) => { subsWindow = w; };",
    ctx,
  );
  const main = win("main");
  ctx.setMain(main);
  const attach = () => appEvents["browser-window-created"]({}, main);
  const ready = () => { attach(); main.webContents.fire("did-finish-load"); };
  return { ctx, dir, main, ready, attach, appEvents, handlers, logs, clock, io, calls };
}
const arrived = (w) => w.sent.filter(s => s[0] === "link-arrived").map(s => s[1]);
const notices = (w) => w.sent.filter(s => s[0] === "link-notice").map(s => s[1]);
const ignoredLines = (logs) => logs.filter(l => /link ignored/.test(l));
const nowS = (s) => Math.floor(s.clock.now / 1000);
const link = (s, action, address, code = C1, t = nowS(s)) => build(code, action, t, address);

// ── The shells ──

test("the block is byte identical in the three shells, and each shell has its glue", () => {
  const blocks = SHELLS.map(s => blockOf(srcOf(s)));
  assert.equal(blocks[1], blocks[0], "mac block = windows block");
  assert.equal(blocks[2], blocks[0], "linux block = windows block");
  assert.match(srcOf("windows"), /const LINK_UNSUPPORTED = _isPortable \? 'portable' : null;/);
  assert.match(srcOf("linux"), /const LINK_UNSUPPORTED = insideAppImage\(process\.env, process\.execPath\) \? 'appimage' : null;/);
  assert.match(srcOf("mac"), /const LINK_UNSUPPORTED = null;/);
  assert.match(srcOf("windows"), /\nconst LINK_COLD_QUIT = true;\n/);
  assert.match(srcOf("linux"), /\nconst LINK_COLD_QUIT = true;\n/);
  assert.match(srcOf("mac"), /\nconst LINK_COLD_QUIT = false;\n/, "the Mac never quits on a link");
  for (const s of SHELLS) {
    assert.match(srcOf(s), /app\.on\('second-instance', \(_event, argv\) => \{\n[^\n]*\n  if \(linkFromArgs\(argv\) !== 'none'\) return;\n/, s);
    assert.ok(!/setAsDefaultProtocolClient/.test(srcOf(s)), s + ": the app never registers itself");
  }
  assert.match(srcOf("mac"), /app\.focus\(\{ steal: true \}\)/);
});

test("each shell shows the window for a link only after its normal start has shown it", () => {
  for (const s of SHELLS) {
    const src = srcOf(s);
    assert.match(src, /let _linkMainShown = false;\nfunction linkShowMain\(\) \{\n  if \(!_linkMainShown \|\| !mainWindow \|\| mainWindow\.isDestroyed\(\)\) return;\n/, s);
    assert.equal((src.match(/_linkMainShown = true;/g) || []).length, 1, s + ": set in one place");
  }
  for (const s of ["windows", "mac"]) {
    assert.match(srcOf(s), /mainWindow\.once\('ready-to-show', \(\) => \{\n    closeSplash\(\);\n    mainWindow\.show\(\);\n    _linkMainShown = true;\n  \}\);/, s);
  }
  assert.match(srcOf("linux"), /const showMainWindow = \(\) => \{\n    if \(mainWindowShown\) return;\n    mainWindowShown = true;\n    closeSplash\(\);\n    mainWindow\.show\(\);\n    mainWindow\.focus\(\);\n    _linkMainShown = true;\n/);
});

test("no restart carries a link: every relaunch passes args through the filter", () => {
  let calls = 0;
  for (const s of SHELLS) {
    const all = srcOf(s).match(/app\.relaunch\([^)]*\)/g) || [];
    calls += all.length;
    for (const c of all) assert.match(c, /args: linkFreeArgs\(process\.argv\)/, s + ": " + c);
  }
  assert.equal(calls, 3, "the three relaunch calls in the Windows shell");
});

test("the filter: a command line with a link comes back without it and the -- before it, the rest unchanged", () => {
  const { ctx } = load();
  const L = "egmdownloader://send?v=2&t=1&url=x&sig=y";
  const f = (a) => [...ctx.linkFreeArgs(a)];
  assert.deepEqual(f(["exe", "--some-switch", "--", L]), ["--some-switch"]);
  assert.deepEqual(f(["exe", "C:\\app", "--", L.toUpperCase()]), ["C:\\app"], "capitals");
  assert.deepEqual(f(["exe", "a", "--", L, "--", L, "b"]), ["a", "b"], "two links");
  assert.deepEqual(f(["exe", "a", L, "b"]), ["a", "b"], "a link with no -- before it");
  assert.deepEqual(f(["exe", "a", "--", "b"]), ["a", "--", "b"], "a -- not followed by a link stays");
  assert.deepEqual(f(["exe", "--x=1", "folder", "--y"]), ["--x=1", "folder", "--y"], "no link: equal");
  assert.deepEqual(f(["exe"]), []);
});

// ── The contract ──

test("known answers: the signed text byte for byte, the signature, and the link as the extension builds it", () => {
  KNOWN.forEach(([code, action, t, address, sig, hex], i) => {
    assert.equal(Buffer.from(signedText(action, t, address), "utf8").toString("hex"), hex, "row " + (i + 1));
    assert.equal(sign(code, action, t, address), sig, "row " + (i + 1));
    assert.equal(build(code, action, t, address), KNOWN_LINKS[i], "row " + (i + 1));
  });
});

test("known answers: each row is taken with its action and the address as new URL writes it", () => {
  KNOWN.forEach(([code, action, , address], i) => {
    const s = load({ code, nowS: 1797300010 });
    s.ready();
    assert.equal(s.ctx.takeLink(KNOWN_LINKS[i]), true, "row " + (i + 1));
    assert.deepEqual(arrived(s.main).map(x => ({ ...x })), [{ url: new URL(address).href, fetch: action === "fetch" }], "row " + (i + 1));
  });
});

test("each known answer with one field changed is refused", () => {
  const swapHex = (h) => (h[0] === "a" ? "b" : "a") + h.slice(1);
  KNOWN.forEach(([code], i) => {
    const s = load({ code, nowS: 1797300010 });
    s.ready();
    const l = KNOWN_LINKS[i];
    const variants = [
      l.replace(/^egmdownloader:\/\/(send|fetch)/, (_, a) => "egmdownloader://" + (a === "send" ? "fetch" : "send")),
      l.replace(/&t=(\d+)/, (_, t) => "&t=" + (Number(t) + 1)),
      l.replace(/&url=https?%3A%2F%2F./, (m) => m.slice(0, -1) + (m.slice(-1) === "z" ? "y" : "z")),
      l.replace(/&sig=([0-9a-f]{64})/, (_, g) => "&sig=" + swapHex(g)),
    ];
    for (const v of variants) {
      assert.notEqual(v, l);
      assert.equal(s.ctx.takeLink(v), false, "row " + (i + 1) + ": " + v.slice(0, 60));
    }
    assert.deepEqual(arrived(s.main), []);
  });
});

test("the shape: v=1, a code parameter, upper case sig, bad t and bad sig are refused, and nothing throws", () => {
  const s = load();
  const base = link(s, "send", "https://example.com/");
  const sig = base.match(/sig=([0-9a-f]{64})/)[1];
  const p = (x) => s.ctx.parseLink(x);
  assert.ok(p(base));
  assert.equal(p(base.replace("v=2", "v=1")), null, "v=1");
  assert.equal(p(`egmdownloader://send?v=1&url=${extEnc("https://example.com/")}&code=${C1}`), null, "a well formed v=1 link");
  assert.equal(p(base + "&code=" + C1), null, "code as a parameter");
  assert.equal(p(base.replace(sig, sig.toUpperCase())), null, "upper case sig");
  for (const t of ["0797300000", "179730000", "17973000000", "+1797300000", "-1797300000", "1797300000.0", "1e9"]) {
    assert.equal(p(base.replace(/t=\d+/, "t=" + encodeURIComponent(t))), null, "t " + t);
  }
  for (const g of [sig.slice(1), sig + "a", sig.slice(1) + "g", sig.slice(1) + "z"]) {
    assert.doesNotThrow(() => assert.equal(p(base.replace(sig, g)), null), "sig " + g.length);
    assert.doesNotThrow(() => s.ctx.takeLink(base.replace(sig, g)));
  }
  // the length check in front of the compare holds on its own too
  const parsed = p(base);
  assert.doesNotThrow(() => assert.equal(s.ctx.linkVerify({ ...parsed, sig: sig.slice(2) }, C1), false));
  assert.doesNotThrow(() => assert.equal(s.ctx.linkVerify({ ...parsed, sig: sig + "00" }, C1), false));
});

test("the 4096 cap on the whole link holds with the v=2 shape, even with an address under 2048", () => {
  const s = load();
  const addrFor = (total) => {
    const base = "https://a.example/" + "/".repeat(1000);
    return base + "a".repeat(total - link(s, "send", base).length);
  };
  const at = addrFor(4096), over = addrFor(4097);
  assert.equal(link(s, "send", at).length, 4096);
  assert.equal(link(s, "send", over).length, 4097);
  assert.ok(over.length < 2048);
  assert.ok(s.ctx.parseLink(link(s, "send", at)), "4096 is taken");
  assert.equal(s.ctx.parseLink(link(s, "send", over)), null, "4097 is refused");
});

test("an apostrophe sent as %27 is taken; a raw quote or other unsafe character in the link is refused", () => {
  const s = load();
  s.ready();
  const addr = "https://example.com/it's-a-video_(live)!*";
  assert.ok(!/['!()*]/.test(link(s, "send", addr)));
  assert.equal(s.ctx.takeLink(link(s, "send", addr)), true);
  for (const bad of ["'", '"', "<", ">", "\\", "`", " ", "\x7f", "é"]) {
    assert.equal(s.ctx.parseLink(link(s, "send", "https://example.com/") + bad), null, JSON.stringify(bad));
  }
});

test("the compare covers all 32 bytes: a change in the last character of sig is refused", () => {
  KNOWN.forEach(([code], i) => {
    const s = load({ code, nowS: 1797300010 });
    s.ready();
    const l = KNOWN_LINKS[i];
    const last = l.slice(-1);
    const changed = l.slice(0, -1) + (last === "0" ? "1" : "0");
    assert.equal(s.ctx.takeLink(changed), false, "row " + (i + 1) + ": last character");
    const mid = l.length - 32;   // and one in the middle of the 64
    assert.equal(s.ctx.takeLink(l.slice(0, mid) + (l[mid] === "0" ? "1" : "0") + l.slice(mid + 1)), false, "row " + (i + 1) + ": middle");
    assert.deepEqual(arrived(s.main), []);
    assert.deepEqual(notices(s.main), ["ignored"]);
  });
});

test("the signature is checked before the time: a link both too old and wrongly signed gets ignored, never too late", () => {
  for (const dt of [-1000, 1000]) {
    const s = load();
    s.ready();
    s.ctx.takeLink(link(s, "send", "https://example.com/", C2, nowS(s) + dt));
    assert.deepEqual(notices(s.main), ["ignored"], String(dt));
    assert.equal(s.logs.filter(l => /too late/.test(l)).length, 0, String(dt));
  }
});

// ── Time ──

test("time: 300 s old and 60 s ahead are taken, 301 s old and 61 s ahead are refused with too late", () => {
  for (const [dt, ok] of [[-300, true], [-301, false], [60, true], [61, false]]) {
    const s = load();
    s.ready();
    assert.equal(s.ctx.takeLink(link(s, "send", "https://example.com/", C1, nowS(s) + dt)), ok, String(dt));
    assert.deepEqual(notices(s.main), ok ? [] : ["too_late"], String(dt));
  }
});

// ── Used once ──

test("a repeat is dropped silently, in any spelling, also at exactly t + 300", () => {
  const s = load();
  s.ready();
  const t = nowS(s), addr = "https://example.com/watch?v=x";
  const l = link(s, "send", addr, C1, t);
  assert.equal(s.ctx.takeLink(l), true);
  const sig = l.match(/sig=([0-9a-f]{64})/)[1];
  const spellings = [
    l, l.replace("egmdownloader:", "EGMDOWNLOADER:"), l.replace("://send?", "://send/?"),
    l.replace(/\?v=2&t=(\d+)&url=([^&]+)&sig=(\w+)/, "?sig=$3&url=$2&t=$1&v=2"), l.replace("?v=2", "?&v=2&") + "&",
    l.replace("?v=2", "?%76=2"), l.replace("&t=1", "&t=%31"), l.replace("&sig=" + sig[0], "&sig=%" + sig.charCodeAt(0).toString(16)),
    l + "#", l.replace("://send", "://@send"), l.replace("://send", "://send:"),
  ];
  for (const sp of spellings) { assert.notEqual(sp === l ? "same" : sp, l); assert.equal(s.ctx.takeLink(sp), false, sp.slice(0, 70)); }
  s.clock.now = (t + 300) * 1000;
  assert.equal(s.ctx.takeLink(l), false, "at exactly t + 300 the link is in time, and still a repeat");
  assert.equal(arrived(s.main).length, 1);
  assert.deepEqual(notices(s.main), [], "repeats are silent");
  assert.equal(ignoredLines(s.logs).filter(x => /repeat/.test(x)).length, spellings.length + 1);
});

test("the list keeps the last 500 signatures by count, never forgetting by time", () => {
  const s = load();
  s.ready();
  const first = link(s, "send", "https://example.com/0");
  const firstSig = first.match(/sig=(\w+)/)[1];
  assert.equal(s.ctx.takeLink(first), true);
  for (let i = 1; i < 500; i++) {
    if (i % 20 === 0) s.clock.now += 61000;
    assert.equal(s.ctx.takeLink(link(s, "send", "https://example.com/" + i)), true, String(i));
  }
  assert.equal(s.ctx.seen().size, 500);
  assert.ok(s.ctx.seen().has(firstSig), "500: the first is still there, long after its 5 minutes");
  s.clock.now += 61000;
  assert.equal(s.ctx.takeLink(link(s, "send", "https://example.com/500")), true);
  assert.equal(s.ctx.seen().size, 500);
  assert.ok(!s.ctx.seen().has(firstSig), "501: the first is out");
});

test("valid counter: the 21st link in a minute is dropped, not remembered, and the other counter is untouched", () => {
  const s = load();
  s.ready();
  for (let i = 0; i < 20; i++) assert.equal(s.ctx.takeLink(link(s, "send", "https://example.com/" + i)), true);
  const l21 = link(s, "send", "https://example.com/21");
  for (let i = 0; i < 5; i++) assert.equal(s.ctx.takeLink(l21), false);
  assert.deepEqual(notices(s.main), ["too_many"]);
  assert.equal(s.ctx.times().other.length, 0, "a flood of valid links leaves the other counter untouched");
  assert.equal(ignoredLines(s.logs).length, 0);
  s.clock.now += 60000;
  assert.equal(s.ctx.takeLink(l21), true, "sent again a minute later (still in time): taken");
});

// ── The code, read once ──

test("the code file is read once: with a code, and with no file", () => {
  const a = load();
  a.ready();
  for (let i = 0; i < 5; i++) a.ctx.takeLink(link(a, "send", "https://example.com/" + i));
  assert.equal(a.io.reads, 1);
  const b = load({ code: null });
  b.ready();
  for (let i = 0; i < 5; i++) b.ctx.takeLink(link(b, "send", "https://example.com/" + i));
  assert.equal(b.io.reads, 1, "no file: kept as no code");
});

test("a read error is not kept as no code: the next link reads again, and the dialog offers neither", async () => {
  const s = load();
  s.ready();
  s.io.failRead = true;
  const l = link(s, "send", "https://example.com/");
  assert.equal(s.ctx.takeLink(l), false);
  assert.equal(s.ctx.takeLink(l), false);
  assert.equal(s.io.reads, 2, "read again");
  assert.deepEqual({ ...await s.handlers["link-code-get"]({ trusted: true }) }, { supported: true, code: null, error: true });
  assert.deepEqual(notices(s.main), [], "silent");
  assert.equal(ignoredLines(s.logs).filter(x => /could not be read/.test(x)).length, 2);
  s.io.failRead = false;
  assert.equal(s.ctx.takeLink(l), true, "once the file reads, the same link is taken");
  assert.deepEqual({ ...await s.handlers["link-code-get"]({ trusted: true }) }, { supported: true, code: C1 });
});

test("New code refuses, and writes nothing, while the code file cannot be read", async () => {
  const s = load();
  s.ready();
  const file = path.join(s.dir, "browser-link-code");
  s.io.failRead = true;
  assert.deepEqual({ ...await s.handlers["link-code-new"]({ trusted: true }) }, { supported: true, error: true });
  assert.equal(readFileSync(file, "utf8"), C1, "the code that is there stays");
  assert.deepEqual(readdirSync(s.dir), ["browser-link-code"], "no temporary file either");
  assert.ok(!s.logs.some(l => /pairing code (made|renewed)/.test(l)));
  s.io.failRead = false;
  const r = await s.handlers["link-code-new"]({ trusted: true });
  assert.match(r.code, /^[A-Z2-7]{26}$/, "once the file reads again, New code works");
  assert.notEqual(r.code, C1);
});

test("Make code and New code put the new code in the cache without a read", async () => {
  const s = load({ code: null });
  s.ready();
  assert.equal(s.ctx.takeLink(link(s, "send", "https://example.com/0")), false);
  const reads = s.io.reads;
  const made = (await s.handlers["link-code-new"]({ trusted: true })).code;
  assert.equal(s.ctx.takeLink(link(s, "send", "https://example.com/1", made)), true, "after the first Make code, links are taken");
  const renewed = (await s.handlers["link-code-new"]({ trusted: true })).code;
  assert.equal(s.ctx.takeLink(link(s, "send", "https://example.com/2", made)), false, "the old code no longer signs");
  assert.equal(s.ctx.takeLink(link(s, "send", "https://example.com/3", renewed)), true);
  assert.equal(s.io.reads, reads, "no read after the first one");
  assert.equal((await s.handlers["link-code-get"]({ trusted: true })).code, renewed);
});

test("the pairing code: 26 base32 letters from 16 bytes, file mode 0600, two gated handlers only", async () => {
  const { ctx, dir, handlers } = load({ code: null });
  assert.equal(ctx.makeLinkCode(Buffer.alloc(16)), "A".repeat(26));
  assert.equal(ctx.makeLinkCode(Buffer.alloc(16, 255)), "7".repeat(25) + "4");
  assert.equal(await handlers["link-code-get"]({ trusted: false }), null);
  assert.equal(await handlers["link-code-new"]({ trusted: false }), null);
  assert.deepEqual(readdirSync(dir), [], "nothing made until asked");
  const made = await handlers["link-code-new"]({ trusted: true });
  assert.match(made.code, /^[A-Z2-7]{26}$/);
  const file = path.join(dir, "browser-link-code");
  assert.equal(readFileSync(file, "utf8"), made.code);
  if (process.platform !== "win32") assert.equal(statSync(file).mode & 0o777, 0o600);
  assert.deepEqual(readdirSync(dir), ["browser-link-code"]);
  assert.equal(Object.keys(handlers).length, 2, "no IPC sets a given code");
});

// ── The order of checks, counters and notices ──

test("the other counter comes before the log line for every failing step", () => {
  const cases = {
    malformed: () => "egmdownloader://send?v=2&url=x",
    "no code": (s) => link(s, "send", "https://example.com/"),
    "read error": (s) => link(s, "send", "https://example.com/"),
    "wrong signature": (s) => link(s, "send", "https://example.com/", C2),
    "too late": (s) => link(s, "send", "https://example.com/", C1, nowS(s) - 1000),
    "more than one": null,
  };
  for (const [name, make] of Object.entries(cases)) {
    const s = load({ code: name === "no code" ? null : C1 });
    s.ready();
    if (name === "read error") s.io.failRead = true;
    for (let i = 0; i < 25; i++) {
      if (make) s.ctx.takeLink(make(s));
      else s.ctx.linkFromArgs(["x", "--", link(s, "send", "https://a.example/"), link(s, "send", "https://b.example/")]);
    }
    assert.equal(ignoredLines(s.logs).length, 20, name);
  }
  const r = load();
  r.ready();
  const l = link(r, "send", "https://example.com/");
  r.ctx.takeLink(l);
  for (let i = 0; i < 25; i++) r.ctx.takeLink(l);
  assert.equal(ignoredLines(r.logs).length, 20, "repeat");
  const p = load({ unsupported: "portable" });
  p.ready();
  for (let i = 0; i < 25; i++) p.ctx.takeLink("junk");
  assert.equal(ignoredLines(p.logs).length, 20, "edition");
});

test("notices: silent for a malformed link and with no code; ignored only for a wrong signature, once a minute", () => {
  const s = load();
  s.ready();
  s.ctx.takeLink("egmdownloader://send?v=2&url=x");
  s.ctx.takeLink(link(s, "send", "https://example.com/").replace("v=2", "v=1"));
  assert.deepEqual(notices(s.main), [], "malformed: silent even with a code");
  s.ctx.takeLink(link(s, "send", "https://example.com/", C2));
  s.ctx.takeLink(link(s, "send", "https://example.com/x", C2));
  assert.deepEqual(notices(s.main), ["ignored"]);
  s.clock.now += 60000;
  s.ctx.takeLink(link(s, "send", "https://example.com/y", C2));
  assert.deepEqual(notices(s.main), ["ignored", "ignored"]);
  assert.deepEqual(arrived(s.main), []);
  assert.deepEqual(s.ctx.shown, [], "no window forward");
  const n = load({ code: null });
  n.ready();
  n.ctx.takeLink(link(n, "send", "https://example.com/"));
  assert.deepEqual(notices(n.main), [], "no code: silent");
  assert.equal(ignoredLines(n.logs).filter(x => /no pairing code made/.test(x)).length, 1);
});

test("portable and AppImage: any link, malformed included, gets the edition notice once a session; no code offered", async () => {
  for (const kind of ["portable", "appimage"]) {
    const s = load({ unsupported: kind });
    s.ready();
    s.ctx.takeLink("junk");
    assert.deepEqual(notices(s.main), ["edition_" + kind], kind + ": the junk link alone earns the notice (edition is checked first)");
    s.clock.now += 3600_000;
    s.ctx.takeLink(link(s, "send", "https://a.example/"));
    assert.deepEqual(arrived(s.main), [], kind);
    assert.deepEqual(notices(s.main), ["edition_" + kind], kind);
    assert.equal(s.io.reads, 0, kind + ": never reads the code file");
    assert.deepEqual({ ...await s.handlers["link-code-get"]({ trusted: true }) }, { supported: false, code: null });
    assert.equal(await s.handlers["link-code-new"]({ trusted: true }), null);
  }
});

test("never logged: the code, the signature, the time, or any part of the address", () => {
  const s = load();
  s.ready();
  const t = nowS(s);
  const good = link(s, "send", "https://secret.example/path/token?q=private", C1, t);
  s.ctx.takeLink(good);
  s.ctx.takeLink(link(s, "fetch", "https://secret.example/2", C1, t));
  s.ctx.takeLink(link(s, "send", "https://secret.example/", C2, t));
  const all = s.logs.join("\n");
  assert.ok(!all.includes(C1) && !all.includes(C2));
  assert.ok(!all.includes(good.match(/sig=(\w+)/)[1]));
  assert.ok(!all.includes(String(t)));
  assert.ok(!/secret|path\/token|private/.test(all));
  assert.match(all, /Browser extension: send$/m);
  assert.match(all, /Browser extension: fetch$/m);
});

// ── Delivery, carried over ──

test("send goes to the box and brings the main window forward; fetch asks for Fetch Info at most every 10 s", () => {
  const s = load();
  s.ready();
  s.ctx.takeLink(link(s, "send", "https://a.example/1"));
  s.ctx.takeLink(link(s, "fetch", "https://a.example/2"));
  s.clock.now += 9999;
  s.ctx.takeLink(link(s, "fetch", "https://a.example/3"));
  s.clock.now += 1;
  s.ctx.takeLink(link(s, "fetch", "https://a.example/4"));
  assert.deepEqual(arrived(s.main).map(x => x.fetch), [false, true, false, true]);
  assert.deepEqual(s.ctx.shown, ["main", "main", "main", "main"]);
});

test("Subscriptions open: the link goes to the hidden main window's box, never fetches, Subscriptions comes forward", () => {
  const s = load();
  s.ready();
  s.main.visible = false;
  const subs = win("subs");
  subs.minimized = true;
  s.ctx.setSubs(subs);
  s.ctx.takeLink(link(s, "fetch", "https://a.example/"));
  assert.deepEqual(arrived(s.main).map(x => ({ ...x })), [{ url: "https://a.example/", fetch: false }]);
  assert.deepEqual(s.ctx.shown, []);
  assert.deepEqual(subs.calls, ["restore", "show", "focus"]);
  assert.deepEqual(subs.sent, [["link-added-in-background"]]);
});

test("cold start queue: links wait for the page, in order, only the last fetch fetches, at most 20", () => {
  const s = load();
  s.ctx.takeLink(link(s, "fetch", "https://a.example/1"));
  s.ctx.takeLink(link(s, "send", "https://a.example/2"));
  s.ctx.takeLink(link(s, "fetch", "https://a.example/3"));
  s.ctx.takeLink(link(s, "send", "https://a.example/4"));
  assert.deepEqual(s.main.sent, []);
  s.ready();
  assert.deepEqual(arrived(s.main).map(x => [x.url, x.fetch]), [
    ["https://a.example/1", false], ["https://a.example/2", false], ["https://a.example/3", true], ["https://a.example/4", false],
  ]);
  const q = load();
  for (let i = 0; i < 20; i++) q.ctx.takeLink(link(q, "send", "https://a.example/" + i));
  q.clock.now += 60000;
  for (let i = 20; i < 25; i++) q.ctx.takeLink(link(q, "send", "https://a.example/" + i));
  q.ready();
  const urls = arrived(q.main).map(x => x.url);
  assert.equal(urls.length, 20);
  assert.equal(urls[0], "https://a.example/5");
});

test("a page reload waits again before links are handed over", () => {
  const s = load();
  s.ready();
  s.main.webContents.fire("did-navigate");
  s.ctx.takeLink(link(s, "send", "https://a.example/"));
  assert.deepEqual(arrived(s.main), []);
  s.main.webContents.fire("did-finish-load");
  assert.deepEqual(arrived(s.main).map(x => x.url), ["https://a.example/"]);
});

// ── Held notices and a failed load ──

test("notices are held while the main window is hidden, shown on show, one per kind, dropped after 300 s", () => {
  const s = load();
  s.ready();
  s.main.visible = false;
  s.ctx.takeLink(link(s, "send", "https://a.example/", C2));
  s.clock.now += 61000;
  s.ctx.takeLink(link(s, "send", "https://b.example/", C2));
  s.ctx.takeLink(link(s, "send", "https://c.example/", C1, nowS(s) - 1000));
  assert.deepEqual(notices(s.main), [], "nothing while hidden");
  s.main.show();
  assert.deepEqual(notices(s.main).sort(), ["ignored", "too_late"], "one per kind");
  const o = load();
  o.ready();
  o.main.visible = false;
  o.ctx.takeLink(link(o, "send", "https://a.example/", C2));
  o.clock.now += 300001;
  o.main.show();
  assert.deepEqual(notices(o.main), [], "older than 300 s at show: dropped");
  const k = load();
  k.ready();
  k.main.visible = false;
  k.ctx.takeLink(link(k, "send", "https://a.example/", C2));
  k.clock.now += 300000;
  k.main.show();
  assert.deepEqual(notices(k.main), ["ignored"], "exactly 300 s: still shown");
});

test("a minimized main window holds the notice too, and restore shows it, as show does", () => {
  const s = load();
  s.ready();
  s.main.minimized = true;   // visible stays true: what isVisible() says for a minimized window is not relied on
  s.ctx.takeLink(link(s, "send", "https://a.example/", C2));
  assert.deepEqual(notices(s.main), [], "held while minimized");
  s.main.restore();
  assert.deepEqual(notices(s.main), ["ignored"], "shown on restore");
});

test("a failed main load drops queued links and held notices, and the page is not ready until a new load", () => {
  const s = load();
  s.attach();
  s.ctx.takeLink(link(s, "send", "https://a.example/1"));
  s.main.webContents.fire("did-fail-load", -3, "aborted", "x", true);
  s.main.webContents.fire("did-finish-load");
  assert.deepEqual(arrived(s.main).map(x => x.url), ["https://a.example/1"], "-3 is not a failure");
  s.main.webContents.fire("did-navigate");
  s.ctx.takeLink(link(s, "send", "https://a.example/2"));
  s.main.webContents.fire("did-fail-load", -105, "name not resolved", "x", false);
  s.main.webContents.fire("did-finish-load");
  assert.deepEqual(arrived(s.main).map(x => x.url), ["https://a.example/1", "https://a.example/2"], "a sub frame failure is not one");
  s.main.webContents.fire("did-navigate");
  s.ctx.takeLink(link(s, "send", "https://a.example/3"));
  s.main.webContents.fire("did-fail-load", -102, "refused", "x", true);
  s.main.webContents.fire("did-finish-load");
  s.ctx.takeLink(link(s, "send", "https://a.example/4"));
  assert.equal(arrived(s.main).length, 2, "dropped, and not ready after the failed load");
  assert.ok(s.logs.some(l => /queued links dropped/.test(l)));
  s.main.webContents.fire("did-navigate");
  s.main.webContents.fire("did-finish-load");
  assert.deepEqual(arrived(s.main).map(x => x.url).slice(2), ["https://a.example/4"], "the next load delivers what waits");
});

// ── A clock set back while the app runs ──
// The counters, the fetch gap and the notices use the wall clock; a time from the future counts as
// expired, so nothing locks until the clock catches up. The link's own time keeps the wall clock.

test("a clock set back one hour: with the counter full a valid link is taken, and it may fetch", () => {
  const s = load();
  s.ready();
  assert.equal(s.ctx.takeLink(link(s, "fetch", "https://a.example/0")), true);
  for (let i = 1; i < 20; i++) assert.equal(s.ctx.takeLink(link(s, "send", "https://a.example/" + i)), true);
  assert.equal(s.ctx.takeLink(link(s, "send", "https://a.example/20")), false, "the counter is full");
  for (let i = 0; i < 25; i++) s.ctx.takeLink("junk");
  const lines = ignoredLines(s.logs).length;
  s.clock.now -= 3600_000;
  s.ctx.takeLink("junk");
  assert.equal(ignoredLines(s.logs).length, lines + 1, "the other counter is not locked either");
  assert.equal(s.ctx.takeLink(link(s, "fetch", "https://b.example/")), true, "taken after the clock went back");
  assert.deepEqual({ ...arrived(s.main).at(-1) }, { url: "https://b.example/", fetch: true }, "the fetch gap is not locked");
});

test("a clock set back by less than a minute: the times now in the future are dropped too, not only the oldest", () => {
  const s = load();
  s.ready();
  for (let i = 0; i < 20; i++) {
    assert.equal(s.ctx.takeLink(link(s, "send", "https://a.example/" + i)), true);
    s.clock.now += 1000;
  }
  // Taken at 0 to 19 s, now at 20 s. Back to 9.5 s: 0 to 9 s are still in the minute, 10 to 19 s are ahead.
  s.clock.now -= 10500;
  assert.equal(s.ctx.takeLink(link(s, "send", "https://b.example/")), true);
  assert.equal(s.ctx.times().valid.length, 11);
});

test("a clock set back: a notice from the future counts as expired, a held one is dropped, the edition notice stays once a session", () => {
  const s = load();
  s.ready();
  s.ctx.takeLink(link(s, "send", "https://a.example/", C2));
  s.clock.now -= 3600_000;
  s.ctx.takeLink(link(s, "send", "https://b.example/", C2));
  assert.deepEqual(notices(s.main), ["ignored", "ignored"], "not silenced for an hour");
  const h = load();
  h.ready();
  h.main.visible = false;
  h.ctx.takeLink(link(h, "send", "https://a.example/", C2));
  h.clock.now -= 3600_000;
  h.main.show();
  assert.deepEqual(notices(h.main), [], "a held notice from the future is dropped");
  for (const kind of ["portable", "appimage"]) {
    const e = load({ unsupported: kind });
    e.ready();
    e.ctx.takeLink("junk");
    e.clock.now -= 3600_000;
    e.ctx.takeLink("junk");
    assert.deepEqual(notices(e.main), ["edition_" + kind], kind + ": once a session");
  }
});

// ── The loose shapes ──

test("the loose shapes the v=2 parser takes are pinned, each with a valid signature", () => {
  const s = load();
  s.ready();
  const t = nowS(s);
  const one = (address) => { const l = link(s, "send", address, C1, t); return [l, l.match(/sig=(\w+)/)[1]]; };
  const shapes = [];
  let [l, sig] = one("https://example.com/1"); shapes.push(l.replace("egmdownloader:", "EGMDOWNLOADER:"));
  [l] = one("https://example.com/2"); shapes.push(l.replace("://send?", "://send/?"));
  [l] = one("https://example.com/3"); shapes.push(l.replace(/\?v=2&t=(\d+)&url=([^&]+)&sig=(\w+)/, "?sig=$3&url=$2&t=$1&v=2"));
  [l] = one("https://example.com/4"); shapes.push(l.replace("?v=2", "?&v=2&") + "&");
  [l] = one("https://example.com/5"); shapes.push(l.replace("?v=2", "?%76=2"));
  [l] = one("https://example.com/6"); shapes.push(l.replace("&t=1", "&t=%31"));
  [l, sig] = one("https://example.com/7"); shapes.push(l.replace("&sig=" + sig[0], "&sig=%" + sig.charCodeAt(0).toString(16)));
  [l] = one("https://example.com/8"); shapes.push(l + "#");
  [l] = one("https://example.com/9"); shapes.push(l.replace("://send", "://@send"));
  [l] = one("https://example.com/10"); shapes.push(l.replace("://send", "://:@send"));
  [l] = one("https://example.com/11"); shapes.push(l.replace("://send", "://send:"));
  const raw = (enc, address) => `egmdownloader://send?v=2&t=${t}&url=${enc}&sig=${sign(C1, "send", t, address)}`;
  shapes.push(raw("https://example.com/unencoded", "https://example.com/unencoded"));
  shapes.push(raw("https:%5C%5Cexample.com%5Cb", "https:\\\\example.com\\b"));
  shapes.push(raw("https:/example.com/c", "https:/example.com/c"));
  shapes.push(raw("https:example.com/d", "https:example.com/d"));
  shapes.push(raw("https://@example.com/e", "https://@example.com/e"));
  shapes.forEach((sh, i) => assert.equal(s.ctx.takeLink(sh), true, "shape " + i + ": " + sh.slice(0, 70)));
  assert.deepEqual(arrived(s.main).map(x => x.url).slice(-5), ["https://example.com/unencoded", "https://example.com/b",
    "https://example.com/c", "https://example.com/d", "https://example.com/e"]);
});

// ── What the signature does not excuse ──

test("a link of another shape is refused although it is signed with the right code", () => {
  const s = load();
  s.ready();
  const t = nowS(s), good = "https://example.com/a";
  // address: what the signature covers. The link is refused for its shape alone.
  const make = ({ action = "send", address = good, enc = extEnc(address), at = action, query }) =>
    `egmdownloader://${at}?` + (query || "v=2&t=T&url=U&sig=S").replace("T", t).replace("U", () => enc).replace("S", sign(C1, action, t, address));
  const shapes = {
    "another action": make({ action: "download" }),
    "a path after the action": make({ at: "send/x" }),
    "a user name": make({ at: "user@send" }),
    "a password": make({ at: ":secret@send" }),
    "a port": make({ at: "send:8899" }),
    "a fragment": make({}) + "#x",
    "no version": make({ query: "t=T&url=U&sig=S" }),
    "the address twice, the first one signed": make({ query: "v=2&t=T&url=U&url=" + extEnc("https://example.com/b") + "&sig=S" }),
    "the address twice, the last one signed": make({ query: "v=2&t=T&url=" + extEnc("https://example.com/b") + "&url=U&sig=S" }),
    "a broken percent sequence": make({ address: "https://example.com/%zz", enc: "https%3A%2F%2Fexample.com%2F%zz" }),
    "DEL in the address": make({ address: "https://example.com/\x7f" }),
    "a password alone in the address": make({ address: "https://:secret@example.com/" }),
    "another link type": make({}).replace("egmdownloader:", "https:"),
  };
  for (const c of ["'", '"', "<", ">", "\\", "`"]) {
    shapes["a raw " + c] = make({ address: good + c + "b", enc: extEnc(good) + c + "b" });
    if (c !== "\\") assert.ok(s.ctx.parseLink(make({ address: good + c + "b" })), "encoded, " + c + " is fine");
  }
  assert.ok(s.ctx.parseLink(make({})), "the plain shape is taken");
  for (const [what, l] of Object.entries(shapes)) {
    assert.equal(s.ctx.parseLink(l), null, what);
    assert.equal(s.ctx.takeLink(l), false, what);
  }
  assert.deepEqual(arrived(s.main), []);
});

test("a code file that holds anything but a code counts as no code: its text signs nothing", async () => {
  for (const text of ["", "\n", "A", C1.slice(1), C1 + "A", C1.toLowerCase(), C1.slice(1) + "1", "{}"]) {
    const s = load({ code: text });
    s.ready();
    if (text.trim()) assert.equal(s.ctx.takeLink(link(s, "send", "https://example.com/", text.trim())), false, JSON.stringify(text));
    assert.deepEqual({ ...await s.handlers["link-code-get"]({ trusted: true }) }, { supported: true, code: null }, JSON.stringify(text));
    assert.deepEqual(arrived(s.main), []);
  }
});

test("a new code comes from the system's random source, 16 bytes each time", async () => {
  const s = load({ code: null });
  const asked = [];
  s.ctx.crypto = { ...crypto, randomBytes: (n) => { asked.push(n); return Buffer.alloc(n, asked.length); } };
  for (const nth of [1, 2]) {
    assert.equal((await s.handlers["link-code-new"]({ trusted: true })).code, s.ctx.makeLinkCode(Buffer.alloc(16, nth)));
  }
  assert.deepEqual(asked, [16, 16]);
});

test("never logged either: a code when it is made or renewed, and any part of a link that is not one", async () => {
  const s = load({ code: null });
  s.ready();
  const codes = [];
  for (let i = 0; i < 2; i++) codes.push((await s.handlers["link-code-new"]({ trusted: true })).code);
  s.ctx.takeLink(`egmdownloader://send?v=1&url=${extEnc("https://secret.example/private")}&code=${codes[1]}`);
  s.ctx.takeLink("egmdownloader://secret.example/private");
  assert.equal(ignoredLines(s.logs).length, 2);
  for (const l of s.logs) assert.ok(!codes.some((c) => l.includes(c)) && !/secret|private|v=1/.test(l), l);
});

// ── Linux: the system log keeps the command line of whatever prints ──

test("Linux: a start by a link takes it off the command line before anything can print", { skip: process.platform !== "linux" && "needs /proc" }, () => {
  const src = srcOf("linux");
  const at = src.search(/^if \(process\.argv\.some\(.*process\.title = /m);
  assert.ok(at > 0, "the line is there");
  const line = src.slice(at, src.indexOf("\n", at));
  assert.doesNotMatch(src.slice(0, at).replace(/^\s*\/\/.*$/gm, ""), /console\.|app\.|spawn\(|process\.std/, "nothing before it prints");
  const run = (arg) => JSON.parse(execFileSync(process.execPath, ["-e", line +
    "\nprocess.stdout.write(JSON.stringify([require('fs').readFileSync('/proc/self/cmdline', 'latin1'), process.argv]));", "--", arg], { encoding: "utf8" }));
  for (const l of [KNOWN_LINKS[0], KNOWN_LINKS[0].replace("egmdownloader:", "EGMDOWNLOADER:")]) {
    const [cmdline, argv] = run(l);
    assert.equal(cmdline.replace(/\0+$/, ""), "egm-downloader");
    assert.ok(argv.includes(l), "the check still gets the link");
  }
  assert.ok(run("--some-switch")[0].includes("--some-switch"), "any other start is left alone");
});

// ── The quit at a cold start, never from a running app, never on the Mac ──

test("a cold start by a link that is not taken quits: lock released first, then quit, then exit", () => {
  const probe = load();
  const cases = {
    malformed: "egmdownloader://send?v=2",
    "wrong signature": link(probe, "send", "https://a.example/", C2),
    "301 s old": link(probe, "send", "https://a.example/", C1, nowS(probe) - 301),
    "61 s ahead": link(probe, "send", "https://a.example/", C1, nowS(probe) + 61),
  };
  for (const [name, l] of Object.entries(cases)) assert.deepEqual(load({ argv: ["exe", "--", l] }).calls, ["release", "quit", "exit:0"], name);
  assert.deepEqual(load({ code: null, argv: ["exe", "--", link(probe, "send", "https://a.example/")] }).calls,
    ["release", "quit", "exit:0"], "no code");
  assert.deepEqual(load({ argv: ["exe", "--", link(probe, "send", "https://a.example/"), link(probe, "send", "https://b.example/")] }).calls,
    ["release", "quit", "exit:0"], "two links");
});

test("a cold start quits on a read error of the code file too", () => {
  // the read error must exist before the block runs, so the code file is a folder here (EISDIR, not ENOENT)
  const probe = load();
  const l = link(probe, "send", "https://a.example/");
  const dir = mkdtempSync(path.join(tmpdir(), "egm-link-"));
  fs.mkdirSync(path.join(dir, "browser-link-code"));
  const calls = [];
  const ctx = {
    console: { log() {}, warn() {} }, path, fs, crypto, Buffer, URL, Date: { now: () => (T0 + 5) * 1000 },
    process: { argv: ["exe", "--", l], exit: (c) => calls.push("exit:" + c) },
    app: { on() {}, getPath: () => dir, releaseSingleInstanceLock: () => calls.push("release"), quit: () => calls.push("quit") },
    ipcMain: { handle() {} }, isTrustedSender: () => true,
  };
  vm.runInNewContext("var mainWindow = null, subsWindow = null; const LINK_UNSUPPORTED = null; const LINK_COLD_QUIT = true;\n" +
    "function linkShowMain() {}\n" + blockOf(srcOf("windows")), ctx);
  assert.deepEqual(calls, ["release", "quit", "exit:0"]);
});

test("no quit for a passing link, on the portable and AppImage, with the Mac's glue, or with no link", () => {
  const probe = load();
  const good = link(probe, "send", "https://a.example/");
  assert.deepEqual(load({ argv: ["exe", "--", good] }).calls, [], "a passing link");
  assert.deepEqual(load({ argv: ["exe"] }).calls, [], "a normal start");
  assert.deepEqual(load({ unsupported: "portable", argv: ["exe", "--", "egmdownloader://x"] }).calls, [], "portable");
  assert.deepEqual(load({ unsupported: "appimage", argv: ["exe", "--", "egmdownloader://x"] }).calls, [], "appimage");
  assert.deepEqual(load({ coldQuit: false, argv: ["exe", "--", "egmdownloader://x"] }).calls, [], "the Mac's glue");
});

test("a failing link never quits a running app: second-instance and open-url, at any time", () => {
  const s = load();
  const results = [
    s.ctx.linkFromArgs(["exe", "--", "egmdownloader://send?v=2"]),
    s.ctx.linkFromArgs(["exe", "--", link(s, "send", "https://a.example/", C2)]),
    s.ctx.linkFromArgs(["exe", "--", "egmdownloader://a", "egmdownloader://b"]),
    s.ctx.linkFromArgs(["exe", "--some-switch"]),
  ];
  assert.deepEqual(results, ["refused", "refused", "refused", "none"]);
  let prevented = 0;
  s.appEvents["open-url"]({ preventDefault: () => { prevented++; } }, "egmdownloader://send?v=2");
  s.ready();
  s.appEvents["open-url"]({ preventDefault: () => { prevented++; } }, link(s, "send", "https://a.example/", C2));
  assert.equal(prevented, 2);
  assert.deepEqual(s.calls, [], "no quit, no exit");
});

test("macOS open-url: the default is prevented and a good link is taken", () => {
  const s = load({ coldQuit: false });
  s.ready();
  let prevented = false;
  s.appEvents["open-url"]({ preventDefault: () => { prevented = true; } }, link(s, "send", "https://a.example/"));
  assert.ok(prevented);
  assert.deepEqual(arrived(s.main).map(x => x.url), ["https://a.example/"]);
});
