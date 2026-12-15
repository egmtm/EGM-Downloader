// Unit tests for the things that must never be wrong: building and signing the link, and checking
// a pasted pairing code. Node's built in test runner, no dependencies.
// Run from the browser-extension folder:   node --test tests/link.test.js tests/popup.test.js
// Licence: GNU Affero General Public License v3.0 (see LICENSE).
"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const nodeCrypto = require("node:crypto");
const link = require("../lib/link.js");
const { REASON, MAX_LINK, MAX_ADDRESS, isValidCode, normalizeCode, encodeAddress, checkAddress, signedBytes, buildLink } = link;

const CODE = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"; // 26 letters
const CODE2 = "A2B3C4D5E6F7G2H3I4J5K6L7MN"; // letters and the digits 2 to 7
const PAGE = "https://example.com/watch?v=abc123";
const TIME = 1797300000; // a fixed clock for the tests: whole seconds since 1970

// Take a link apart the way the contract describes it, without any URL library.
function parts(link) {
  const m = /^egmdownloader:\/\/([a-z]+)\?(.*)$/.exec(link);
  assert.ok(m, "the link does not start as the contract says");
  const params = m[2].split("&").map((pair) => pair.split("="));
  return { action: m[1], names: params.map((p) => p[0]), values: Object.fromEntries(params) };
}

// The signature the contract asks for, worked out a second way: Node's own HMAC, not crypto.subtle.
function expectedSignature(code, action, time, address) {
  return nodeCrypto.createHmac("sha256", Buffer.from(code, "ascii"))
    .update(Buffer.from("egmdownloader/v2\n" + action + "\n" + time + "\n" + address, "utf8"))
    .digest("hex");
}

function assertNoCodeIn(link, code) {
  assert.ok(!link.includes(code), "the link holds the pairing code");
  assert.ok(!link.toUpperCase().includes(code), "the link holds the pairing code in another letter case");
}

async function linkOf(action, address, code = CODE, time = TIME) {
  const built = await buildLink(action, address, code, time);
  assert.deepEqual(Object.keys(built).sort(), ["link", "ok"], `no link for this address: ${built.reason}`);
  assert.equal(built.ok, true);
  assertNoCodeIn(built.link, code);
  return built.link;
}

async function refused(action, address, code, reason, time = TIME) {
  const built = await buildLink(action, address, code, time);
  assert.deepEqual(built, { ok: false, reason });
}

// The app's rule for the address it reads back out of the link: no white space, no control character.
const APP_REFUSES_IN_ADDRESS = /[\s\x00-\x1f\x7f]/;

// What the app refuses in a link: longer than 4096, anything but printable ASCII, spaces, quotes, < or >,
// any parameter but v, t, url and sig in this order, v other than 2, a signature that is not the one
// for this action, time and address under this code. And in the address inside it: any white space
// or control character.
function assertTheAppWouldTakeIt(link, code = CODE) {
  assert.doesNotMatch(decodeURIComponent(parts(link).values.url), APP_REFUSES_IN_ADDRESS, "white space or a control character in the address");
  assert.ok(link.length <= 4096, "longer than 4096");
  assert.match(link, /^[\x21-\x7E]+$/, "something that is not printable ASCII, or a space");
  assert.doesNotMatch(link, /["'<>`]/, "a quote, < or >");
  const { action, names, values } = parts(link);
  assert.deepEqual(names, ["v", "t", "url", "sig"], "exactly the four parameters, each once, in this order");
  assert.equal(values.v, "2");
  assert.match(values.t, /^[1-9][0-9]{9}$/, "the time is ten digits with no leading zero");
  assert.match(values.url, /^[A-Za-z0-9\-_.~%]+$/, "the address part holds only letters, digits and - _ . ~ %");
  assert.match(values.sig, /^[0-9a-f]{64}$/, "the signature is 64 lower case hexadecimal characters");
  assert.equal(values.sig, expectedSignature(code, action, values.t, decodeURIComponent(values.url)), "the signature is not the one the contract asks for");
  assertNoCodeIn(link, code);
}

// Run body with another object in the place of globalThis.crypto, then put the real one back.
async function withCrypto(fake, body) {
  const real = Object.getOwnPropertyDescriptor(globalThis, "crypto");
  Object.defineProperty(globalThis, "crypto", { value: fake, configurable: true, writable: true });
  try {
    return await body();
  } finally {
    Object.defineProperty(globalThis, "crypto", real);
  }
}

const hex = (bytes) => Buffer.from(bytes).toString("hex");

// ── The six known answers ────────────────────────────────────────────────────

// Each row: code, action, time, the address as the tab gives it, the signature, the whole link,
// and the bytes of the signed text in hexadecimal.
const KNOWN = [
  ["ABCDEFGHIJKLMNOPQRSTUVWXYZ", "send", 1797300000, "https://example.com/watch?v=abc&t=1",
    "2b67df999b4bc2de68b0ecff6744fb6a61be35633b8e444561b2205a95232196",
    "egmdownloader://send?v=2&t=1797300000&url=https%3A%2F%2Fexample.com%2Fwatch%3Fv%3Dabc%26t%3D1&sig=2b67df999b4bc2de68b0ecff6744fb6a61be35633b8e444561b2205a95232196",
    "65676d646f776e6c6f616465722f76320a73656e640a313739373330303030300a68747470733a2f2f6578616d706c652e636f6d2f77617463683f763d61626326743d31"],
  ["ABCDEFGHIJKLMNOPQRSTUVWXYZ", "fetch", 1797300000, "https://example.com/watch?v=abc&t=1",
    "7bbd52d3fe137d037d05f45342d8416c44494e744a80e1226aab6f009fd1b1b5",
    "egmdownloader://fetch?v=2&t=1797300000&url=https%3A%2F%2Fexample.com%2Fwatch%3Fv%3Dabc%26t%3D1&sig=7bbd52d3fe137d037d05f45342d8416c44494e744a80e1226aab6f009fd1b1b5",
    "65676d646f776e6c6f616465722f76320a66657463680a313739373330303030300a68747470733a2f2f6578616d706c652e636f6d2f77617463683f763d61626326743d31"],
  ["MZXW6YTBOI2DSNRTGQZDKMRUHE", "send", 1797300001, "https://example.com/it's_(live)!*#top",
    "9726160f2ec6d981346d2ff69a5e3b04e81150ecb794866e2e0b9ee2bc88472e",
    "egmdownloader://send?v=2&t=1797300001&url=https%3A%2F%2Fexample.com%2Fit%27s_%28live%29%21%2A%23top&sig=9726160f2ec6d981346d2ff69a5e3b04e81150ecb794866e2e0b9ee2bc88472e",
    "65676d646f776e6c6f616465722f76320a73656e640a313739373330303030310a68747470733a2f2f6578616d706c652e636f6d2f697427735f286c69766529212a23746f70"],
  ["MZXW6YTBOI2DSNRTGQZDKMRUHE", "fetch", 1797300002, "https://例え.jp/パス?q=ü&list=PL1+2",
    "9f0909bbc0b6aa287eeb59555263c3dc9871115ad1f45320cd00bef2f510b88c",
    "egmdownloader://fetch?v=2&t=1797300002&url=https%3A%2F%2F%E4%BE%8B%E3%81%88.jp%2F%E3%83%91%E3%82%B9%3Fq%3D%C3%BC%26list%3DPL1%2B2&sig=9f0909bbc0b6aa287eeb59555263c3dc9871115ad1f45320cd00bef2f510b88c",
    "65676d646f776e6c6f616465722f76320a66657463680a313739373330303030320a68747470733a2f2fe4be8be381882e6a702fe38391e382b93f713dc3bc266c6973743d504c312b32"],
  ["234567ABCDEFGHIJKLMNOPQRST", "send", 1797300003, "http://Example.COM",
    "caed201e2b06c38303e92675d34212e56cc6b0d0a5db18c43f38eb9380c42f83",
    "egmdownloader://send?v=2&t=1797300003&url=http%3A%2F%2FExample.COM&sig=caed201e2b06c38303e92675d34212e56cc6b0d0a5db18c43f38eb9380c42f83",
    "65676d646f776e6c6f616465722f76320a73656e640a313739373330303030330a687474703a2f2f4578616d706c652e434f4d"],
  ["MZXW6YTBOI2DSNRTGQZDKMRUHE", "send", 1797300004, "https://example.com/a%20b%2Fc?q=%E2%9C%93&r=50%25+1",
    "dc4ea9a5bd19ab07406c5e5035568bb6ff3c15ebfda39ed5b717d1b7130f578a",
    "egmdownloader://send?v=2&t=1797300004&url=https%3A%2F%2Fexample.com%2Fa%2520b%252Fc%3Fq%3D%25E2%259C%2593%26r%3D50%2525%2B1&sig=dc4ea9a5bd19ab07406c5e5035568bb6ff3c15ebfda39ed5b717d1b7130f578a",
    "65676d646f776e6c6f616465722f76320a73656e640a313739373330303030340a68747470733a2f2f6578616d706c652e636f6d2f6125323062253246633f713d25453225394325393326723d35302532352b31"],
];

test("the six known answers: each link exactly", async () => {
  assert.equal(KNOWN.length, 6);
  for (const [code, action, time, address, signature, whole] of KNOWN) {
    const built = await buildLink(action, address, code, time);
    assert.deepEqual(built, { ok: true, link: whole }, address);
    assert.equal(parts(built.link).values.sig, signature);
    assert.ok(whole.endsWith("&sig=" + signature));
    assertTheAppWouldTakeIt(built.link, code);
  }
});

test("the six known answers: each signed text byte for byte", async () => {
  for (const [code, action, time, address, signature, , textHex] of KNOWN) {
    assert.equal(hex(signedBytes(action, time, address)), textHex, address);
    // And these are the bytes that really go into the signing call, under the code's 26 ASCII bytes as the key.
    const seen = { keys: [], texts: [] };
    const real = nodeCrypto.webcrypto.subtle;
    const watching = {
      subtle: {
        importKey: (format, keyBytes, algorithm, extractable, uses) => {
          seen.keys.push({ format, key: hex(keyBytes), algorithm, extractable, uses });
          return real.importKey(format, keyBytes, algorithm, extractable, uses);
        },
        sign: (algorithm, key, bytes) => {
          seen.texts.push({ algorithm, text: hex(bytes) });
          return real.sign(algorithm, key, bytes);
        },
      },
    };
    const built = await withCrypto(watching, () => buildLink(action, address, code, time));
    assert.equal(parts(built.link).values.sig, signature);
    assert.deepEqual(seen.texts, [{ algorithm: "HMAC", text: textHex }]);
    assert.deepEqual(seen.keys, [{ format: "raw", key: Buffer.from(code, "ascii").toString("hex"), algorithm: { name: "HMAC", hash: "SHA-256" }, extractable: false, uses: ["sign"] }]);
    assert.equal(seen.keys[0].key.length, 52, "the key is the 26 characters, not the 16 bytes they stand for");
  }
});

test("the known answers again, by Node's own HMAC: the two ways agree", () => {
  for (const [code, action, time, address, signature, , textHex] of KNOWN) {
    assert.equal(expectedSignature(code, action, time, address), signature);
    assert.equal(nodeCrypto.createHmac("sha256", code).update(Buffer.from(textHex, "hex")).digest("hex"), signature);
  }
});

test("the signed text has no line end after the address, and the address goes in as given", () => {
  const bytes = signedBytes("send", TIME, "https://example.com/a%20b");
  assert.equal(Buffer.from(bytes).toString("utf8"), "egmdownloader/v2\nsend\n1797300000\nhttps://example.com/a%20b");
  assert.equal(bytes.filter((b) => b === 0x0a).length, 3);
  assert.equal(bytes.includes(0x0d), false);
});

test("signing a decoded address, or the encoded url value, would give another signature (row 6)", async () => {
  const [code, action, time, address, signature] = KNOWN[5];
  const built = await linkOf(action, address, code, time);
  assert.equal(parts(built).values.sig, signature);
  assert.ok(expectedSignature(code, action, time, decodeURIComponent(address)).startsWith("cde49dee"));
  assert.ok(expectedSignature(code, action, time, encodeAddress(address)).startsWith("4391c8a8"));
  assert.ok(!signature.startsWith("cde49dee") && !signature.startsWith("4391c8a8"));
});

// ── What the signature covers ────────────────────────────────────────────────

test("changing any one of action, time, address or code changes the signature", async () => {
  const sig = async (action, address, code, time) => parts(await linkOf(action, address, code, time)).values.sig;
  const base = await sig("send", PAGE, CODE, TIME);
  const others = [
    await sig("fetch", PAGE, CODE, TIME),
    await sig("send", PAGE, CODE, TIME + 1),
    await sig("send", PAGE, CODE, TIME - 1),
    await sig("send", PAGE + "4", CODE, TIME),
    await sig("send", PAGE.replace("https:", "http:"), CODE, TIME),
    await sig("send", PAGE.replace("example", "Example"), CODE, TIME),
    await sig("send", PAGE, CODE2, TIME),
    await sig("send", PAGE, "BBCDEFGHIJKLMNOPQRSTUVWXYZ", TIME),
    await sig("send", PAGE, "ABCDEFGHIJKLMNOPQRSTUVWXY2", TIME),
  ];
  assert.equal(new Set([base, ...others]).size, others.length + 1, "two different inputs gave the same signature");
  assert.equal(await sig("send", PAGE, CODE, TIME), base, "the same inputs give the same signature");
});

test("the time in the link is the time given, and the same time is in the signed text", async () => {
  for (const time of [1000000000, 1797300000, 1797300001, 2147483647, 2147483648, 4294967296, 9999999999]) {
    const built = await linkOf("send", PAGE, CODE, time);
    assert.equal(parts(built).values.t, String(time));
    assertTheAppWouldTakeIt(built);
  }
});

test("a time that is not a whole number of ten digits gives no link", async () => {
  for (const time of [undefined, null, "1797300000", "", 0, -1797300000, 999999999, 10000000000, 1797300000.5, 1797300000999,
    NaN, Infinity, -Infinity, 1797300000n, [1797300000], {}, new Date(1797300000000), true]) {
    // Called directly: the helper above would put the fixed clock in the place of a missing time.
    assert.deepEqual(await buildLink("send", PAGE, CODE, time), { ok: false, reason: REASON.BAD_TIME }, String(time));
    assert.deepEqual(await buildLink("fetch", PAGE, CODE, time), { ok: false, reason: REASON.BAD_TIME }, String(time));
  }
});

// ── The old kind of link is gone ─────────────────────────────────────────────

test("no v=1 link can be built: the old call, without a time, gives no link", async () => {
  assert.deepEqual(await buildLink("send", PAGE, CODE), { ok: false, reason: REASON.BAD_TIME });
  assert.deepEqual(await buildLink("fetch", PAGE, CODE), { ok: false, reason: REASON.BAD_TIME });
});

test("no v=1 link can be built: nothing in the shipped scripts can write one, or a code parameter", () => {
  const folder = path.join(__dirname, "..");
  for (const name of ["lib/link.js", "popup.js", "options.js", "popup.html", "options.html"]) {
    const text = fs.readFileSync(path.join(folder, name), "utf8");
    assert.doesNotMatch(text, /v=1/, name + " still names v=1");
    assert.doesNotMatch(text, /code=/, name + " still names a code parameter");
  }
  assert.deepEqual(Object.keys(link).sort(),
    ["MAX_ADDRESS", "MAX_LINK", "REASON", "buildLink", "checkAddress", "encodeAddress", "isValidCode", "normalizeCode", "signedBytes"],
    "one builder only");
});

test("buildLink gives a promise, and a refusal is an answer, never a rejection", async () => {
  for (const args of [["send", PAGE, CODE, TIME], ["open", PAGE, CODE, TIME], ["send", "about:blank", CODE, TIME], ["send", PAGE, "", TIME], ["send", PAGE, CODE], []]) {
    const promise = buildLink(...args);
    assert.ok(promise instanceof Promise);
    const built = await promise;
    assert.equal(typeof built.ok, "boolean");
  }
});

// ── The pairing code is never in a link ──────────────────────────────────────

test("no link ever holds the code: an address that holds the code, in any letter case, gives no link", async () => {
  for (const code of [CODE, CODE2, "MZXW6YTBOI2DSNRTGQZDKMRUHE", "22222222222222222222222222"]) {
    for (const held of [code, code.toLowerCase(), code.slice(0, 13) + code.slice(13).toLowerCase()]) {
      for (const address of [
        "https://example.com/" + held,
        "https://example.com/?code=" + held,
        "https://example.com/search?q=x" + held + "y#top",
        "https://example.com/#" + held,
        "https://" + held.toLowerCase() + ".example.com/",
        "https://example.com/" + held + held,
      ]) {
        if (!address.toUpperCase().includes(code)) continue; // the all digits code has no other letter case
        await refused("send", address, code, REASON.HOLDS_CODE);
        await refused("fetch", address, code, REASON.HOLDS_CODE);
      }
    }
  }
});

test("no link ever holds the code: the same address under another code is sent, and a broken up code is sent", async () => {
  const address = "https://example.com/?q=" + CODE;
  assertTheAppWouldTakeIt(await linkOf("send", address, CODE2), CODE2);
  for (const broken of [CODE.slice(0, 25), CODE.slice(1), CODE.slice(0, 13) + "-" + CODE.slice(13), CODE.slice(0, 13) + "%41" + CODE.slice(14)]) {
    assertTheAppWouldTakeIt(await linkOf("send", "https://example.com/?q=" + broken));
  }
});

test("no link ever holds the code: a signature that would spell the code gives no link", async () => {
  // A code made only of letters and digits that also are hexadecimal, and a signing call made to answer with it.
  const code = "ABCDEF234567ABCDEF234567AB";
  assert.equal(isValidCode(code), true);
  const spelled = Buffer.from(code.toLowerCase() + "0".repeat(38), "hex");
  assert.equal(spelled.length, 32);
  const answer = spelled.buffer.slice(spelled.byteOffset, spelled.byteOffset + 32);
  const fake = { subtle: { importKey: async () => ({}), sign: async () => answer } };
  assert.deepEqual(await withCrypto(fake, () => buildLink("send", PAGE, code, TIME)), { ok: false, reason: REASON.HOLDS_CODE });
  // The same made up answer under a code it does not spell is a link, so the refusal above is about the code.
  const other = await withCrypto(fake, () => buildLink("send", PAGE, CODE, TIME));
  assert.equal(other.ok, true);
  assert.ok(other.link.endsWith("&sig=" + code.toLowerCase() + "0".repeat(38)));
});

test("no link ever holds the code: many made up codes and addresses", async () => {
  // A small fixed generator, so every run tries the same inputs.
  let seed = 20261215;
  const next = () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  const pick = (text) => text[Math.floor(next() * text.length)];
  const some = (text, n) => Array.from({ length: n }, () => pick(text)).join("");
  let sent = 0;
  let held = 0;
  for (let i = 0; i < 3000; i++) {
    const code = some("ABCDEFGHIJKLMNOPQRSTUVWXYZ234567", 26);
    const filler = some("abcXYZ234567-_.~!'()*%20&=?#/+é日", Math.floor(next() * 40));
    const kind = Math.floor(next() * 6);
    const inside = [code, code.toLowerCase(), code.slice(0, 25), code.slice(1), encodeURIComponent(code).replace("A", "%41"), ""][kind];
    const address = "https://example.com/" + filler + inside + some("abc234", 3);
    const time = 1000000000 + Math.floor(next() * 8999999999);
    const action = next() < 0.5 ? "send" : "fetch";
    const built = await buildLink(action, address, code, time);
    if (encodeAddress(address).toUpperCase().includes(code)) {
      assert.deepEqual(built, { ok: false, reason: REASON.HOLDS_CODE }, address);
      held++;
    } else {
      assert.equal(built.ok, true, address + " " + built.reason);
      assertTheAppWouldTakeIt(built.link, code);
      sent++;
    }
  }
  assert.ok(sent > 1000 && held > 500, `sent ${sent}, refused for holding the code ${held}`);
});

// ── Signing that fails ───────────────────────────────────────────────────────

test("signing that fails gives no link", async () => {
  const real = nodeCrypto.webcrypto.subtle;
  const realKey = (...args) => real.importKey(...args);
  const bytes = (n) => new Uint8Array(n).fill(7).buffer;
  const fakes = {
    "no crypto at all": undefined,
    "crypto is null": null,
    "crypto without subtle": {},
    "subtle is null": { subtle: null },
    "subtle without its calls": { subtle: {} },
    "importKey throws": { subtle: { importKey: () => { throw new Error("no"); }, sign: real.sign.bind(real) } },
    "importKey rejects": { subtle: { importKey: () => Promise.reject(new Error("no")), sign: real.sign.bind(real) } },
    "sign throws": { subtle: { importKey: realKey, sign: () => { throw new Error("no"); } } },
    "sign rejects": { subtle: { importKey: realKey, sign: () => Promise.reject(new Error("no")) } },
    "sign answers with nothing": { subtle: { importKey: realKey, sign: async () => undefined } },
    "sign answers with null": { subtle: { importKey: realKey, sign: async () => null } },
    "sign answers with 31 bytes": { subtle: { importKey: realKey, sign: async () => bytes(31) } },
    "sign answers with 33 bytes": { subtle: { importKey: realKey, sign: async () => bytes(33) } },
    "sign answers with no bytes": { subtle: { importKey: realKey, sign: async () => bytes(0) } },
    "sign answers with the number 32": { subtle: { importKey: realKey, sign: async () => 32 } },
    "sign answers with text": { subtle: { importKey: realKey, sign: async () => "2b".repeat(32) } },
    "sign answers with a list": { subtle: { importKey: realKey, sign: async () => Array(32).fill(7) } },
    "sign answers with a view, not the bytes themselves": { subtle: { importKey: realKey, sign: async () => new Uint8Array(32) } },
  };
  for (const [name, fake] of Object.entries(fakes)) {
    for (const action of ["send", "fetch"]) {
      const built = await withCrypto(fake, () => buildLink(action, PAGE, CODE, TIME));
      assert.deepEqual(built, { ok: false, reason: REASON.NOT_SIGNED }, name);
    }
  }
  // With the real one back, the same call gives a link again.
  assertTheAppWouldTakeIt(await linkOf("send", PAGE));
});

test("a signature that never comes gives no link: nothing before the signature is there", async () => {
  const fake = { subtle: { importKey: async () => ({}), sign: () => new Promise(() => {}) } };
  const outcome = await withCrypto(fake, () => Promise.race([
    buildLink("send", PAGE, CODE, TIME),
    new Promise((resolve) => setTimeout(() => resolve("still waiting"), 50)),
  ]));
  assert.equal(outcome, "still waiting");
});

test("an address that cannot be sent is refused before anything is signed", async () => {
  let calls = 0;
  const fake = { subtle: { importKey: async () => { calls++; return {}; }, sign: async () => { calls++; return new ArrayBuffer(32); } } };
  await withCrypto(fake, async () => {
    await refused("send", "about:blank", CODE, REASON.NOT_WEB);
    await refused("send", "https://example.com/a b", CODE, REASON.UNREADABLE);
    await refused("send", "https://user:password@example.com/", CODE, REASON.CREDENTIALS);
    await refused("send", "https://example.com/" + "a".repeat(2048), CODE, REASON.ADDRESS_TOO_LONG);
    await refused("send", "https://e.co/" + '"'.repeat(1400), CODE, REASON.LINK_TOO_LONG);
    await refused("send", "https://example.com/" + CODE, CODE, REASON.HOLDS_CODE);
    await refused("send", PAGE, "", REASON.NO_CODE);
    await refused("open", PAGE, CODE, REASON.BAD_ACTION);
    await refused("send", PAGE, CODE, REASON.BAD_TIME, 12);
  });
  assert.equal(calls, 0);
});

// ── Both actions ─────────────────────────────────────────────────────────────

test("send: the exact link", async () => {
  assert.equal(
    await linkOf("send", PAGE),
    "egmdownloader://send?v=2&t=1797300000&url=https%3A%2F%2Fexample.com%2Fwatch%3Fv%3Dabc123&sig=" + expectedSignature(CODE, "send", TIME, PAGE));
});

test("fetch: the exact link", async () => {
  assert.equal(
    await linkOf("fetch", PAGE, CODE2),
    "egmdownloader://fetch?v=2&t=1797300000&url=https%3A%2F%2Fexample.com%2Fwatch%3Fv%3Dabc123&sig=" + expectedSignature(CODE2, "fetch", TIME, PAGE));
});

test("both actions give the same link apart from the action's name and the signature", async () => {
  const send = await linkOf("send", PAGE);
  const fetch = await linkOf("fetch", PAGE);
  assert.equal(parts(send).action, "send");
  assert.equal(parts(fetch).action, "fetch");
  assert.equal(send.replace("://send?", "://fetch?").slice(0, -64), fetch.slice(0, -64));
  assert.notEqual(parts(send).values.sig, parts(fetch).values.sig);
  assertTheAppWouldTakeIt(send);
  assertTheAppWouldTakeIt(fetch);
});

test("an http address is sent too", async () => {
  assert.equal(parts(await linkOf("send", "http://example.com/")).values.url, "http%3A%2F%2Fexample.com%2F");
});

test("any other action gives no link", async () => {
  for (const action of ["", "SEND", "Send", "open", "send ", "fetch&x=1", "send\n", "send\nfetch", undefined, null, 1, ["send"]]) {
    await refused(action, PAGE, CODE, REASON.BAD_ACTION);
  }
});

// ── Encoding the address ─────────────────────────────────────────────────────

test("an address with an apostrophe, quotes, &, #, non ASCII characters and an emoji", async () => {
  const address = "https://example.com/a_b/it's\"q\"?x=1&y=2#frag-ñ-日本-😀";
  const link = await linkOf("send", address);
  assert.equal(
    parts(link).values.url,
    "https%3A%2F%2Fexample.com%2Fa_b%2Fit%27s%22q%22%3Fx%3D1%26y%3D2%23frag-%C3%B1-%E6%97%A5%E6%9C%AC-%F0%9F%98%80");
  assertTheAppWouldTakeIt(link);
  assert.equal(decodeURIComponent(parts(link).values.url), address, "decoding gives the address back");
});

test("! ' ( ) and * are percent encoded too", async () => {
  const address = "https://example.com/(a)*b!'c";
  assert.equal(encodeAddress(address), "https%3A%2F%2Fexample.com%2F%28a%29%2Ab%21%27c");
  const link = await linkOf("fetch", address);
  assertTheAppWouldTakeIt(link);
  assert.equal(decodeURIComponent(parts(link).values.url), address);
});

test("an & or = in the address cannot add a parameter", async () => {
  const address = "https://example.com/?a=1&code=ZZZZZZZZZZZZZZZZZZZZZZZZZZ&v=1&t=1&url=x&sig=" + "0".repeat(64);
  const link = await linkOf("send", address);
  const { names, values } = parts(link);
  assert.deepEqual(names, ["v", "t", "url", "sig"]);
  assert.equal(values.v, "2");
  assert.equal(values.t, String(TIME));
  assert.equal(values.sig, expectedSignature(CODE, "send", TIME, address));
  assertTheAppWouldTakeIt(link);
});

test("a line end cannot be slipped into the signed text through the address", async () => {
  // A real line end is white space and is refused; a percent encoded one is three plain characters.
  await refused("send", "https://example.com/\nfetch\n1797300000\nhttps://other.example/", CODE, REASON.UNREADABLE);
  const address = "https://example.com/%0Afetch%0A1797300000%0Ahttps://other.example/";
  const bytes = signedBytes("send", TIME, address);
  assert.equal(bytes.filter((b) => b === 0x0a).length, 3);
  assertTheAppWouldTakeIt(await linkOf("send", address));
});

test("every character from 0x21 to 0x7E in the address leaves only the allowed characters", async () => {
  let all = "";
  for (let c = 0x21; c <= 0x7e; c++) all += String.fromCharCode(c);
  const address = "https://example.com/?" + all;
  // This address spells the letters A to Z in a row, which is the first test code: under that
  // code no link is built (see "no link ever holds the code"). So it is sent under the other one.
  await refused("send", address, CODE, REASON.HOLDS_CODE);
  const link = await linkOf("send", address, CODE2);
  assertTheAppWouldTakeIt(link, CODE2);
  assert.equal(decodeURIComponent(parts(link).values.url), address);
});

test("< and > in the address are encoded", async () => {
  const link = await linkOf("send", "https://example.com/<b>x</b>");
  assertTheAppWouldTakeIt(link);
  assert.match(parts(link).values.url, /%3Cb%3Ex%3C%2Fb%3E$/);
});

test("an address the encoder cannot encode (half of a character pair) gives no link", async () => {
  await refused("send", "https://example.com/\ud83d", CODE, REASON.UNREADABLE);
});

// ── White space and control characters in the address ────────────────────────

// Every character JavaScript's \s names, written out so the list does not depend on the engine.
const WHITE_SPACE = [0x09, 0x0a, 0x0b, 0x0c, 0x0d, 0x20, 0xa0, 0x1680, 0x2000, 0x2001, 0x2002, 0x2003, 0x2004, 0x2005,
  0x2006, 0x2007, 0x2008, 0x2009, 0x200a, 0x2028, 0x2029, 0x202f, 0x205f, 0x3000, 0xfeff];
const CONTROLS = [...Array(0x20).keys(), 0x7f];
// The places in an address where such a character could sit.
const PLACES = [
  (c) => c + "https://example.com/page",
  (c) => "https://example.com/page" + c,
  (c) => "https://exa" + c + "mple.com/page",
  (c) => "https://example.com/pa" + c + "ge",
  (c) => "https://example.com/page?q=a" + c + "b",
  (c) => "https://example.com/page#fr" + c + "ag",
  (c) => "https:" + c + "//example.com/page",
];

async function refusedEverywhere(codePoint) {
  const c = String.fromCharCode(codePoint);
  for (const place of PLACES) {
    const address = place(c);
    const label = "U+" + codePoint.toString(16).toUpperCase().padStart(4, "0") + " in " + JSON.stringify(address);
    assert.deepEqual(checkAddress(address), { ok: false, reason: REASON.UNREADABLE }, label);
    assert.deepEqual(await buildLink("send", address, CODE, TIME), { ok: false, reason: REASON.UNREADABLE }, label);
    assert.deepEqual(await buildLink("fetch", address, CODE, TIME), { ok: false, reason: REASON.UNREADABLE }, label);
  }
}

test("an address with a space in it gives no link", async () => {
  for (const address of [
    "https://example.com/a b",
    "https://example.com/a b/it's \"q\"?x=1&y=2#frag ñ 日本 😀",
    "https://example.com/?q=two words",
    "https://example.com/#two words",
    "https://example.com/page ",
    " https://example.com/page",
    "https://exam ple.com/",
  ]) {
    assert.deepEqual(checkAddress(address), { ok: false, reason: REASON.UNREADABLE }, address);
    await refused("send", address, CODE, REASON.UNREADABLE);
    await refused("fetch", address, CODE, REASON.UNREADABLE);
  }
});

test("white space of any kind, anywhere in the address, gives no link", async () => {
  for (const codePoint of WHITE_SPACE) await refusedEverywhere(codePoint);
});

test("a control character, anywhere in the address, gives no link", async () => {
  for (const codePoint of CONTROLS) await refusedEverywhere(codePoint);
});

test("the list of white space above is the app's rule, character for character", () => {
  const named = new Set([...WHITE_SPACE, ...CONTROLS]);
  for (let codePoint = 0; codePoint <= 0xffff; codePoint++) {
    assert.equal(APP_REFUSES_IN_ADDRESS.test(String.fromCharCode(codePoint)), named.has(codePoint), "U+" + codePoint.toString(16));
  }
});

test("every single character: refused exactly when the app's rule refuses it, sent otherwise", async () => {
  // One address for each character of the basic plane, with the character in the path.
  // U+0085 is the one character refused here that the rule as written does not name (see lib/link.js).
  // U+D800 to U+DFFF are halves of character pairs, which cannot be encoded on their own.
  let sent = 0;
  let refusedCount = 0;
  for (let codePoint = 0; codePoint <= 0xffff; codePoint++) {
    const c = String.fromCharCode(codePoint);
    const address = "https://example.com/a" + c + "b";
    const built = await buildLink("send", address, CODE, TIME);
    const half = codePoint >= 0xd800 && codePoint <= 0xdfff;
    if (APP_REFUSES_IN_ADDRESS.test(c) || codePoint === 0x85 || half) {
      assert.deepEqual(built, { ok: false, reason: REASON.UNREADABLE }, "U+" + codePoint.toString(16));
      refusedCount++;
    } else {
      assert.equal(built.ok, true, "U+" + codePoint.toString(16));
      assert.equal(decodeURIComponent(parts(built.link).values.url), address);
      assert.doesNotMatch(decodeURIComponent(parts(built.link).values.url), APP_REFUSES_IN_ADDRESS);
      sent++;
    }
  }
  // Tab, the line ends and two more are both white space and control characters: count each once.
  assert.equal(refusedCount, new Set([...WHITE_SPACE, ...CONTROLS]).size + 1 + 0x800);
  assert.equal(sent, 0x10000 - refusedCount);
});

test("the same characters, percent encoded by the browser, are sent as they are", async () => {
  // A browser reports a space in a page's address as %20. That is three plain characters, not white space.
  for (const address of [
    "https://example.com/a%20b",
    "https://example.com/?q=two%20words&t=a%09b",
    "https://example.com/line%0Aend%0D%0A",
    "https://example.com/%00%1F%7F",
    "https://example.com/#frag%20%C2%A0%E3%80%80",
    "https://example.com/a+b",
  ]) {
    assert.deepEqual(checkAddress(address), { ok: true }, address);
    const link = await linkOf("send", address);
    assertTheAppWouldTakeIt(link);
    assert.equal(decodeURIComponent(parts(link).values.url), address, "decoding once gives the address back, still encoded");
  }
  assert.equal(parts(await linkOf("send", "https://example.com/a%20b")).values.url, "https%3A%2F%2Fexample.com%2Fa%2520b");
});

// ── How long ─────────────────────────────────────────────────────────────────

test("an address of 2048 characters is sent, one of 2049 is not", async () => {
  const start = "https://example.com/";
  const at2048 = start + "a".repeat(2048 - start.length);
  const at2049 = at2048 + "a";
  assert.equal(at2048.length, 2048);
  assert.equal(at2049.length, 2049);
  assert.equal(MAX_ADDRESS, 2048);
  assert.deepEqual(checkAddress(at2048), { ok: true });
  assertTheAppWouldTakeIt(await linkOf("fetch", at2048));
  assert.deepEqual(checkAddress(at2049), { ok: false, reason: REASON.ADDRESS_TOO_LONG });
  await refused("send", at2049, CODE, REASON.ADDRESS_TOO_LONG);
  await refused("fetch", at2049, CODE, REASON.ADDRESS_TOO_LONG);
});

test("a non ASCII address is counted the strictest way: 2048 characters that are more than 2048 bytes are not sent", async () => {
  const start = "https://example.com/";
  const address = start + "é".repeat(2048 - start.length);
  assert.equal(address.length, 2048);
  await refused("send", address, CODE, REASON.ADDRESS_TOO_LONG);
});

test("a link of exactly 4096 characters is sent, one that would pass 4096 is not", async () => {
  // Each quote becomes three characters in the link, so a short address can make a long link.
  // Around the encoded address a "send" link has 111 characters: 16 + 4 + 7 + 10 + 5 + 5 + 64.
  const address = "https://e.co/a" + '"'.repeat(1321);
  assert.ok(address.length <= 2048);
  assert.deepEqual(checkAddress(address), { ok: true });
  assert.equal(encodeAddress(address).length, 4096 - 111);
  const send = await linkOf("send", address);
  assert.equal(send.length, 4096);
  assert.equal(MAX_LINK, 4096);
  assertTheAppWouldTakeIt(send);
  // "fetch" is one character longer than "send": the same address now gives 4097.
  await refused("fetch", address, CODE, REASON.LINK_TOO_LONG);
  await refused("send", address + "a", CODE, REASON.LINK_TOO_LONG);
  await refused("send", address + '"', CODE, REASON.LINK_TOO_LONG);
  // One character less, and "fetch" is at 4096 exactly.
  const fetch = await linkOf("fetch", address.replace("/a", "/"));
  assert.equal(fetch.length, 4096);
  assertTheAppWouldTakeIt(fetch);
});

test("the new kind of link is 50 characters longer than the old kind for the same address", async () => {
  const old = "egmdownloader://send?v=1&url=" + encodeAddress(PAGE) + "&code=" + CODE; // the old shape, for its length only
  assert.equal((await linkOf("send", PAGE)).length, old.length + 50);
});

test("an address full of emoji is within 2048 bytes and still makes too long a link", async () => {
  const address = "https://e.co/" + "😀".repeat(400); // 13 + 1600 bytes, but 12 link characters for each emoji
  assert.deepEqual(checkAddress(address), { ok: true });
  await refused("send", address, CODE, REASON.LINK_TOO_LONG);
});

// ── Addresses that are not web pages ─────────────────────────────────────────

test("file:, about:, chrome:, javascript: and data: addresses give no link", async () => {
  const addresses = [
    "file:///home/someone/video.html",
    "file://server/share/page.html",
    "about:blank",
    "about:newtab",
    "about:addons",
    "chrome://extensions/",
    "chrome://newtab/",
    "javascript:alert(1)",
    "javascript:void(0)",
    "data:text/html,<h1>x</h1>",
    "data:text/html;base64,PGgxPng8L2gxPg==",
  ];
  for (const address of addresses) {
    assert.deepEqual(checkAddress(address), { ok: false, reason: REASON.NOT_WEB }, address);
    await refused("send", address, CODE, REASON.NOT_WEB);
    await refused("fetch", address, CODE, REASON.NOT_WEB);
  }
});

test("other kinds of address give no link either", async () => {
  const addresses = [
    "moz-extension://0d3c1a2b-0000-4000-8000-000000000000/options.html",
    "chrome-extension://abcdefghijklmnopabcdefghijklmnop/options.html",
    "view-source:https://example.com/",
    "ftp://example.com/file",
    "blob:https://example.com/0d3c1a2b-0000-4000-8000-000000000000",
    "egmdownloader://send?v=1&url=x&code=" + CODE,
    "edge://settings/",
    "resource://gre/",
    "ws://example.com/",
    "mailto:someone@example.com",
  ];
  for (const address of addresses) await refused("send", address, CODE, REASON.NOT_WEB);
});

test("no address, or text that is not an address, gives no link", async () => {
  for (const address of [undefined, null, "", " ", "example.com", "not an address", 42, {}, ["https://example.com/"]]) {
    assert.deepEqual(checkAddress(address), { ok: false, reason: REASON.UNREADABLE });
    await refused("send", address, CODE, REASON.UNREADABLE);
  }
});

test("an address that does not start with http:// or https:// as written gives no link", async () => {
  for (const address of [" https://example.com/", "http:example.com", "https:/example.com/", "http:\\\\example.com\\", "\thttps://example.com/"]) {
    await refused("send", address, CODE, REASON.UNREADABLE);
  }
});

test("upper case HTTPS:// is still a web address", async () => {
  assertTheAppWouldTakeIt(await linkOf("send", "HTTPS://EXAMPLE.COM/Path"));
});

// ── User name and password, and no host ──────────────────────────────────────

test("an address with a user name and password gives no link", async () => {
  const addresses = [
    "https://user:password@example.com/",
    "https://user@example.com/page",
    "http://:password@example.com/",
    "https://user:p%40ss@example.com/",
    "https://@example.com/",
    "https://example.com\\@other.example/",
    "https://user:password@example.com:8443/a?b#c",
  ];
  for (const address of addresses) {
    assert.deepEqual(checkAddress(address), { ok: false, reason: REASON.CREDENTIALS }, address);
    await refused("send", address, CODE, REASON.CREDENTIALS);
    await refused("fetch", address, CODE, REASON.CREDENTIALS);
  }
});

test("an @ after the host is not a user name: the page is sent", async () => {
  for (const address of ["https://example.com/@someone", "https://example.com/?to=a@b.example", "https://example.com/#@x"]) {
    const link = await linkOf("send", address);
    assertTheAppWouldTakeIt(link);
    assert.equal(decodeURIComponent(parts(link).values.url), address);
  }
});

test("an address with no host gives no link", async () => {
  await refused("send", "http:///path", CODE, REASON.NO_HOST);
  // These the address reader refuses outright; what matters is that no link comes out.
  for (const address of ["https:///", "http://", "https://?x=1", "http://:80/", "https://#x"]) {
    assert.equal((await buildLink("send", address, CODE, TIME)).ok, false, address);
  }
});

test("hosts of every usual kind are sent", async () => {
  for (const address of ["http://localhost:8080/x", "http://127.0.0.1/", "http://[::1]:3000/", "https://xn--bcher-kva.example/", "https://sub.example.co.uk:8443/a/b?c=d#e"]) {
    const link = await linkOf("fetch", address);
    assertTheAppWouldTakeIt(link);
    assert.equal(decodeURIComponent(parts(link).values.url), address);
  }
});

// ── The pairing code in a link ───────────────────────────────────────────────

test("no code, or a code of the wrong shape, gives no link at all", async () => {
  const codes = [
    undefined, null, "", 0, {},
    "ABCDEFGHIJKLMNOPQRSTUVWXY",        // 25: too short
    "ABCDEFGHIJKLMNOPQRSTUVWXYZA",      // 27: too long
    "abcdefghijklmnopqrstuvwxyz",        // lower case
    "ABCDE FGHIJKLMNOPQRSTUVWXYZ",      // a space inside (27)
    "ABCDEFGHIJKLM NOPQRSTUVWXY",        // a space inside (26)
    " ABCDEFGHIJKLMNOPQRSTUVWXY",        // a space in front
    "ABCDEFGHIJKLMNOPQRSTUVWXY\n",       // a line end
    "ABCDEFGHIJKLMNOPQRSTUVWXY0",        // 0 is outside the alphabet
    "ABCDEFGHIJKLMNOPQRSTUVWXY1",        // 1
    "ABCDEFGHIJKLMNOPQRSTUVWXY8",        // 8
    "ABCDEFGHIJKLMNOPQRSTUVWXY9",        // 9
    "ABCDEFGHIJKLMNOPQRSTUVWX-Z",        // a hyphen
    "ABCDEFGHIJKLMNOPQRSTUVWXY=",        // padding
    "ABCDEFGHIJKLMNOPQRSTUVWXYÉ",        // a letter outside A to Z
    "ABCDEFGHIJKLMNOPQRSTUVWXY&",        // would start a new parameter
    "ＡBCDEFGHIJKLMNOPQRSTUVWXYZ",       // a full width A
  ];
  for (const code of codes) {
    assert.equal(isValidCode(code), false, String(code));
    await refused("send", PAGE, code, REASON.NO_CODE);
    await refused("fetch", PAGE, code, REASON.NO_CODE);
  }
});

test("a code of every allowed character is taken", async () => {
  for (const code of [CODE, CODE2, "22222222222222222222222222", "77777777777777777777777777", "AAAAAAAAAAAAAAAAAAAAAAAAAA", "ZZZZZZZZZZZZZZZZZZZZZZZZZZ", "ABCDEFGHIJKLMNOPQRSTUV2345", "WXYZ234567ABCDEFGHIJKLMNOP"]) {
    assert.equal(isValidCode(code), true, code);
    assertTheAppWouldTakeIt(await linkOf("send", PAGE, code), code);
  }
});

// ── The pasted code (the settings page) ──────────────────────────────────────

test("a pasted code: spaces are taken out and letters made upper case", () => {
  assert.equal(normalizeCode(CODE), CODE);
  assert.equal(normalizeCode("abcdefghijklmnopqrstuvwxyz"), CODE);
  assert.equal(normalizeCode("a2b3c4d5e6f7g2h3i4j5k6l7mn"), CODE2);
  assert.equal(normalizeCode("  ABCDEFGHIJKLMNOPQRSTUVWXYZ  "), CODE);
  assert.equal(normalizeCode("ABCD EFGH IJKL MNOP QRST UVWX YZ"), CODE);
  assert.equal(normalizeCode("abcd efgh ijkl mnop qrst uvwx yz\n"), CODE);
  assert.equal(normalizeCode("\tABCDEFGHIJKLM\r\nNOPQRSTUVWXYZ "), CODE);
});

test("a pasted code that is too short or too long is not valid", () => {
  assert.equal(normalizeCode(""), null);
  assert.equal(normalizeCode("   "), null);
  assert.equal(normalizeCode("A"), null);
  assert.equal(normalizeCode("ABCDEFGHIJKLMNOPQRSTUVWXY"), null);           // 25
  assert.equal(normalizeCode("ABCDEFGHIJKLMNOPQRSTUVWXYZ2"), null);         // 27
  assert.equal(normalizeCode("ABCD EFGH IJKL MNOP QRST UVWX Y"), null);     // 25 after the spaces are out
  assert.equal(normalizeCode(CODE + CODE), null);                           // 52
});

test("a pasted code with characters outside the alphabet is not valid", () => {
  for (const pasted of [
    "ABCDEFGHIJKLMNOPQRSTUVWXY0", "ABCDEFGHIJKLMNOPQRSTUVWXY1", "ABCDEFGHIJKLMNOPQRSTUVWXY8", "ABCDEFGHIJKLMNOPQRSTUVWXY9",
    "ABCD-EFGH-IJKL-MNOP-QRST-UVWX-YZ", "ABCDEFGHIJKLMNOPQRSTUVWXY=", "ABCDEFGHIJKLMNOPQRSTUVWXY_", "ABCDEFGHIJKLMNOPQRSTUVWXY.",
    "ABCDEFGHIJKLMNOPQRSTUVWXYÉ", "ABCDEFGHIJKLMNOPQRSTUVWXYé", "ＡBCDEFGHIJKLMNOPQRSTUVWXYZ", "ABCDEFGHIJKLMNOPQRSTUVWXY😀",
    "egmdownloader://send?v=1&url=x&code=" + CODE,
  ]) {
    assert.equal(normalizeCode(pasted), null, pasted);
  }
});

test("a letter of another alphabet never turns into a valid one", () => {
  // In JavaScript "ı".toUpperCase() is "I" and "ß".toUpperCase() is "SS": only a to z may be changed.
  assert.equal(normalizeCode("ABCDEFGHıJKLMNOPQRSTUVWXYZ"), null);
  assert.equal(normalizeCode("ABCDEFGHIJKLMNOPQRßTUVWXY"), null);
  assert.equal(normalizeCode("ABCDEFGHIJKLMNOPQRſTUVWXYZ"), null); // long s
});

test("what is pasted must be text", () => {
  for (const pasted of [undefined, null, 0, 26, {}, [CODE]]) assert.equal(normalizeCode(pasted), null);
});

test("a pasted code, once made ready, always builds a link", async () => {
  const code = normalizeCode(" abcd efgh ijkl mnop qrst uvwx yz ");
  assert.equal(isValidCode(code), true);
  assertTheAppWouldTakeIt(await linkOf("send", PAGE, code), code);
});
