// The two halves of the browser extension's links, joined: links built by the extension's own
// browser-extension/lib/link.js are fed to the app's own check (main.js, the "Browser extension
// links" block: parseLink and linkVerify, and the whole takeLink for rows 1 to 6). Every link the
// extension builds must be taken as the same action and address; every address it refuses must be
// one the app refuses too, or be one of the extension's own stricter rules, named below; no link may
// hold the pairing code; and the extension's "five minutes" must be the app's limit.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import crypto from "node:crypto";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const repo = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const require = createRequire(import.meta.url);
const ext = require(path.join(repo, "browser-extension", "lib", "link.js"));

// The app's block, run against stubs (as in browser_link.test.mjs).
function appCheck() {
  const src = readFileSync(path.join(repo, "windows", "electron", "main.js"), "utf8");
  const a = src.indexOf("// ── Browser extension links (egmdownloader://) · BEGIN");
  const b = src.indexOf("// ── Browser extension links · END");
  assert.ok(a > 0 && b > a);
  const ctx = {
    console: { log() {}, warn() {} }, path, fs: { readFileSync() { throw Object.assign(new Error(), { code: "ENOENT" }); } },
    crypto, Buffer, URL, Date: { now: () => T * 1000 }, process: { argv: ["exe"], exit() {} },
    app: { on() {}, getPath: () => "/nowhere", releaseSingleInstanceLock() {}, quit() {} },
    ipcMain: { handle() {} }, isTrustedSender: () => false,
  };
  vm.runInNewContext("var mainWindow = null, subsWindow = null; const LINK_UNSUPPORTED = null; const LINK_COLD_QUIT = false;\n" +
    "function linkShowMain() {}\n" + src.slice(a, b) + "\nthis.parseLink = parseLink; this.linkVerify = linkVerify;", ctx);
  return ctx;
}
const app = appCheck();
const T = 1797300000;
const CODE = "MZXW6YTBOI2DSNRTGQZDKMRUHE";

// What the app does with a link: null, or { action, url } when its shape and signature pass.
function appTakes(linkText, code = CODE) {
  const l = app.parseLink(linkText);
  if (!l || !app.linkVerify(l, code)) return null;
  return { action: l.action, url: l.url, t: l.t };
}
// The link the app would get for this address if the extension built it with none of its own
// stricter rules: the same encoding and signature, done here with Node's own crypto.
function plainLink(action, address, code = CODE) {
  let enc;
  try { enc = encodeURIComponent(address).replace(/[!'()*]/g, c => "%" + c.charCodeAt(0).toString(16).toUpperCase()); }
  catch { return null; }   // half of a character pair: no link can carry it
  const sig = crypto.createHmac("sha256", Buffer.from(code, "ascii"))
    .update(Buffer.from(`egmdownloader/v2\n${action}\n${T}\n${address}`, "utf8")).digest("hex");
  return `egmdownloader://${action}?v=2&t=${T}&url=${enc}&sig=${sig}`;
}
const holdsCode = (s, code = CODE) => s.toUpperCase().includes(code);

// The app's whole takeLink: a code file that holds `code`, a clock set by the test and a main window
// that has loaded, so what reaches the page is what was taken (time and used once included).
function appWhole(code) {
  const src = readFileSync(path.join(repo, "windows", "electron", "main.js"), "utf8");
  const a = src.indexOf("// ── Browser extension links (egmdownloader://) · BEGIN");
  const b = src.indexOf("// ── Browser extension links · END");
  const clock = { now: 0 }, appEvents = {}, wc = {}, sent = [];
  const ctx = {
    console: { log() {}, warn() {} }, path, fs: { readFileSync: () => code },
    crypto, Buffer, URL, Date: { now: () => clock.now }, process: { argv: ["exe"], exit() {} },
    app: { on: (ev, fn) => { appEvents[ev] = fn; }, getPath: () => "/nowhere", releaseSingleInstanceLock() {}, quit() {} },
    ipcMain: { handle() {} }, isTrustedSender: () => false,
  };
  vm.runInNewContext("var mainWindow = null, subsWindow = null; const LINK_UNSUPPORTED = null; const LINK_COLD_QUIT = false;\n" +
    "function linkShowMain() {}\n" + src.slice(a, b) +
    "\nthis.takeLink = takeLink; this.LINK_MAX_AGE_S = LINK_MAX_AGE_S; this.setMain = (w) => { mainWindow = w; };", ctx);
  const main = {
    isDestroyed: () => false, isVisible: () => true, isMinimized: () => false, on() {},
    webContents: { send: (ch, arg) => sent.push([ch, arg]), on: (ev, fn) => { wc[ev] = fn; } },
  };
  ctx.setMain(main);
  appEvents["browser-window-created"]({}, main);
  wc["did-finish-load"]();
  const arrived = () => sent.filter(s => s[0] === "link-arrived").map(s => ({ ...s[1] }));
  return { takeLink: ctx.takeLink, maxAgeS: ctx.LINK_MAX_AGE_S, clock, arrived };
}

// Rows 1 to 6: code, action, time, address, and the signature both halves must make.
const ROWS = [
  ["ABCDEFGHIJKLMNOPQRSTUVWXYZ", "send", 1797300000, "https://example.com/watch?v=abc&t=1", "2b67df999b4bc2de68b0ecff6744fb6a61be35633b8e444561b2205a95232196"],
  ["ABCDEFGHIJKLMNOPQRSTUVWXYZ", "fetch", 1797300000, "https://example.com/watch?v=abc&t=1", "7bbd52d3fe137d037d05f45342d8416c44494e744a80e1226aab6f009fd1b1b5"],
  ["MZXW6YTBOI2DSNRTGQZDKMRUHE", "send", 1797300001, "https://example.com/it's_(live)!*#top", "9726160f2ec6d981346d2ff69a5e3b04e81150ecb794866e2e0b9ee2bc88472e"],
  ["MZXW6YTBOI2DSNRTGQZDKMRUHE", "fetch", 1797300002, "https://例え.jp/パス?q=ü&list=PL1+2", "9f0909bbc0b6aa287eeb59555263c3dc9871115ad1f45320cd00bef2f510b88c"],
  ["234567ABCDEFGHIJKLMNOPQRST", "send", 1797300003, "http://Example.COM", "caed201e2b06c38303e92675d34212e56cc6b0d0a5db18c43f38eb9380c42f83"],
  ["MZXW6YTBOI2DSNRTGQZDKMRUHE", "send", 1797300004, "https://example.com/a%20b%2Fc?q=%E2%9C%93&r=50%25+1", "dc4ea9a5bd19ab07406c5e5035568bb6ff3c15ebfda39ed5b717d1b7130f578a"],
];

// The extension's own rules that are stricter than the app's. An address the extension refuses
// while the app would take it must fall under one of these, with the reason the extension gives.
const STRICTER = {
  "the address counted in bytes, not characters": (addr, reason) =>
    reason === "address-too-long" && addr.length <= 2048 && new TextEncoder().encode(addr).length > 2048,
  "any @ before the path": (addr, reason) =>
    reason === "credentials" && /^https?:\/\/[^/?#]*@/i.test(addr),
  "U+0085 refused as white space": (addr, reason) => reason === "unreadable" && addr.includes("\u0085"),
  "an address that holds the pairing code": (addr, reason) => reason === "holds-code" && holdsCode(addr),
  "http:// or https:// as written (not https:x, https:/x or back slashes)": (addr, reason) =>
    (reason === "unreadable" || reason === "no-host") && !/^https?:\/\//i.test(addr),
  "a host as written (not http:///x, where new URL takes the path for the host)": (addr, reason) =>
    reason === "no-host" && /^https?:\/\/([/?#\\]|$)/i.test(addr),
};

async function join(address, action = "send", code = CODE) {
  const r = await ext.buildLink(action, address, code, T);
  if (r.ok) {
    const got = appTakes(r.link, code);
    assert.ok(got, "the app takes what the extension built: " + JSON.stringify(address).slice(0, 120));
    assert.equal(got.action, action);
    assert.equal(got.url, new URL(address).href, "the same address: " + JSON.stringify(address).slice(0, 120));
    assert.equal(got.t, T);
    assert.ok(!holdsCode(r.link, code), "no link holds the code");
    return { built: true };
  }
  const plain = plainLink(action, address, code);
  const appWould = plain ? appTakes(plain, code) : null;
  if (!appWould) return { built: false, bothRefuse: true };
  const rule = Object.entries(STRICTER).find(([, f]) => f(address, r.reason));
  assert.ok(rule, `the extension refused (${r.reason}) an address the app takes, under no named stricter rule: ` +
    JSON.stringify(address).slice(0, 160));
  return { built: false, stricter: rule[0] };
}

test("the six known answers, built by the extension's own code, are taken by the app's own check", async () => {
  for (const [code, action, t, address, sig] of ROWS) {
    const r = await ext.buildLink(action, address, code, t);
    assert.ok(r.ok, address);
    assert.ok(r.link.endsWith("&sig=" + sig), "the extension's signature equals the known answer");
    const l = app.parseLink(r.link);
    assert.ok(l && app.linkVerify(l, code), "the app's check passes");
    assert.deepEqual([l.action, l.url, l.t], [action, new URL(address).href, t]);
    assert.ok(!holdsCode(r.link, code));
    assert.equal(Buffer.from(ext.signedBytes(action, t, address)).toString("utf8"), `egmdownloader/v2\n${action}\n${t}\n${address}`);
  }
});

test("the six known answers through the app's whole takeLink at a fixed clock: taken once, as sent, up to 300 s old", async () => {
  for (const [code, action, t, address] of ROWS) {
    const r = await ext.buildLink(action, address, code, t);
    assert.ok(r.ok, address);
    const now = appWhole(code);
    now.clock.now = t * 1000;
    assert.equal(now.takeLink(r.link), true, "taken at its own time: " + address);
    assert.deepEqual(now.arrived(), [{ url: new URL(address).href, fetch: action === "fetch" }]);
    assert.equal(now.takeLink(r.link), false, "used once: " + address);
    assert.equal(now.arrived().length, 1);
    const edge = appWhole(code);
    edge.clock.now = (t + edge.maxAgeS) * 1000 + 999;
    assert.equal(edge.takeLink(r.link), true, edge.maxAgeS + " s old: still taken");
    const late = appWhole(code);
    late.clock.now = (t + late.maxAgeS + 1) * 1000;
    assert.equal(late.takeLink(r.link), false, (late.maxAgeS + 1) + " s old: too late");
    assert.deepEqual(late.arrived(), []);
  }
});

test("the extension says a link is good for as long as the app takes it: \"five minutes\" is the app's 300 s", () => {
  const words = { one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10 };
  const maxAgeS = appWhole(CODE).maxAgeS;
  // Every place in the popup and the README that states minutes; a new one makes this count fail on purpose.
  for (const [file, places] of [["popup.html", 1], ["README.md", 2]]) {
    const text = readFileSync(path.join(repo, "browser-extension", file), "utf8");
    const found = [...text.matchAll(/\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+minutes?\b/gi)];
    assert.equal(found.length, places, file + ": places that state minutes");
    for (const m of found) {
      const n = /^\d+$/.test(m[1]) ? Number(m[1]) : words[m[1].toLowerCase()];
      assert.equal(n * 60, maxAgeS, `${file}: "${m[0]}" is not the app's ${maxAgeS} s`);
    }
  }
});

test("the reviewers' awkward addresses: taken as the same address, or refused by both, or a named stricter rule", async () => {
  const long = (n) => "https://example.com/" + "a".repeat(n - "https://example.com/".length);
  const addresses = [
    "https://例え.jp/", "https://xn--r8jz45g.jp/", "https://bücher.example/straße", "http://[::1]:3000/x", "http://[2001:db8::1]/",
    "http://127.0.0.1:8899/api", "http://0x7f.1:8899/", "https://example.com/%FF", "https://example.com/%", "https://example.com/50%",
    "https://example.com/it's", "https://example.com/(a)[b]{c}", "https://example.com/?x=1&code=" + CODE.replace(/./g, "A"),
    "https://example.com/?next=egmdownloader://send?v=2%26t=1", "https://example.com/#egmdownloader:send",
    long(2025), long(2030), long(2048), long(2049), "https://example.com/" + "é".repeat(1100), long(2047) + "é",   // 2048 characters, 2049 bytes: only the bytes rule decides
    "https://example.com/a\u0085b", "https://example.com/a b", "https://example.com/a\tb", "https://example.com/ ",
    "https://user:pw@example.com/", "https://@example.com/", "https://example.com/@x", "https://example.com/#@x",
    "https:example.com/a", "https:/example.com/b", "http:///example.com/c", "https:\\\\example.com\\c", "HTTPS://EXAMPLE.COM/D",
    "javascript:alert(1)", "file:///etc/passwd", "data:text/html,x", "ftp://example.com/", "about:blank", "",
    "https://example.com/?q=" + CODE, "https://example.com/?q=" + CODE.toLowerCase(), "https://example.com/" + CODE.slice(0, 13) + "-" + CODE.slice(13),
    "https://example.com/😀", "https://example.com/\ud83d", "https://example.com/<script>", 'https://example.com/"q"',
  ];
  const seen = { built: 0, bothRefuse: 0, stricter: {} };
  for (const a of addresses) for (const action of ["send", "fetch"]) {
    const r = await join(a, action);
    if (r.built) seen.built++;
    else if (r.bothRefuse) seen.bothRefuse++;
    else seen.stricter[r.stricter] = (seen.stricter[r.stricter] || 0) + 1;
  }
  assert.ok(seen.built > 40, JSON.stringify(seen));
  assert.ok(seen.bothRefuse > 10, JSON.stringify(seen));
  // every stricter rule is met at least once, so the list above stays honest
  assert.deepEqual(Object.keys(seen.stricter).sort(), Object.keys(STRICTER).sort(), JSON.stringify(seen.stricter));
});

test("a seeded random set of addresses: same address when built, refused by both or a named rule when not", async () => {
  let seed = 0x5eed2026;
  const rand = () => { seed = (seed + 0x6D2B79F5) | 0; let x = Math.imul(seed ^ (seed >>> 15), 1 | seed); x ^= x + Math.imul(x ^ (x >>> 7), 61 | x); return ((x ^ (x >>> 14)) >>> 0) / 4294967296; };
  const pick = (arr) => arr[Math.floor(rand() * arr.length)];
  const starts = ["https://", "http://", "HTTPS://", "https:/", "https:", "https://@", "ftp://"];
  const hosts = ["example.com", "例え.jp", "[::1]:8080", "127.0.0.1", "sub.example.co.uk:8443", "xn--bcher-kva.example", ""];
  const bits = ["a", "Z", "0", "-", "_", ".", "~", "/", "?", "&", "=", "#", "%", "%20", "%FF", "%2F", "'", "(", ")", "*", "!",
    "+", ",", ";", "@", ":", "$", "[", "]", "é", "ü", "日本", "😀", " ", "\t", "\u0085", " ", "\\", '"', "<", ">", "`",
    "{", "}", "|", "^", CODE, CODE.toLowerCase(), "egmdownloader:", "&sig=", "&t=1", "\ud83d"];
  const counts = { built: 0, bothRefuse: 0, stricter: 0 };
  for (let i = 0; i < 4000; i++) {
    let addr = pick(starts) + pick(hosts) + "/";
    const n = Math.floor(rand() * 24);
    for (let j = 0; j < n; j++) addr += pick(bits);
    if (rand() < 0.03) addr += "x".repeat(2000);
    const r = await join(addr, rand() < 0.5 ? "send" : "fetch");
    counts[r.built ? "built" : r.bothRefuse ? "bothRefuse" : "stricter"]++;
  }
  assert.ok(counts.built > 400 && counts.bothRefuse > 400 && counts.stricter > 40, JSON.stringify(counts));
});

test("no link the extension builds holds the code, in any letter case, for many codes and addresses", async () => {
  let n = 0;
  for (let i = 0; i < 300; i++) {
    const code = Array.from(crypto.randomBytes(26), b => "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"[b & 31]).join("");
    for (const address of ["https://example.com/" + i, "https://example.com/?q=" + code.slice(0, 20), "https://example.com/" + code.toLowerCase()]) {
      const r = await ext.buildLink("fetch", address, code, T);
      if (!r.ok) { assert.ok(r.reason === "holds-code" ? holdsCode(address, code) : true); continue; }
      n++;
      assert.ok(!holdsCode(r.link, code), r.link);
      assert.ok(appTakes(r.link, code));
    }
  }
  assert.ok(n >= 600, String(n));
});
