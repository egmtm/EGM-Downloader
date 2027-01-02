// Unit tests for the texts in _locales: every language has every text, the pages and the scripts use
// texts that exist, and the English in the pages is the English in _locales.
// Node's built in test runner, no dependencies.
// Run from the browser-extension folder:   node --test tests/i18n.test.js
// Licence: GNU Affero General Public License v3.0 (see LICENSE).
"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const FOLDER = path.join(__dirname, "..");
const read = (name) => fs.readFileSync(path.join(FOLDER, name), "utf8");
const LANGUAGES = fs.readdirSync(path.join(FOLDER, "_locales")).sort();
const TEXTS = Object.fromEntries(LANGUAGES.map((l) => [l, JSON.parse(read(`_locales/${l}/messages.json`))]));
const ENGLISH = TEXTS.en;
const KEYS = Object.keys(ENGLISH);
const PAGES = ["popup.html", "options.html"];
const unescape = (html) => html.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&amp;/g, "&");

test("the app's ten languages are there, Portuguese for Brazil and for Portugal with the same texts", () => {
  assert.deepEqual(LANGUAGES, ["ar", "de", "en", "es", "fr", "it", "ja", "nl", "pt_BR", "pt_PT", "ru"]);
  assert.deepEqual(TEXTS.pt_PT, TEXTS.pt_BR);
  assert.equal(JSON.parse(read("manifest.json")).default_locale, "en");
});

test("every language has every text, and none is empty or left in English", () => {
  for (const language of LANGUAGES) {
    assert.deepEqual(Object.keys(TEXTS[language]), KEYS, language);
    assert.equal(TEXTS[language].htmlLang.message, language.startsWith("pt") ? "pt-BR" : language);
    for (const key of KEYS) {
      const text = TEXTS[language][key].message;
      assert.ok(text.trim() === text && text !== "", `${language} ${key}`);
      // $ starts a placeholder in these files, and the texts are never read as HTML.
      assert.doesNotMatch(text, /[$<>]/, `${language} ${key}`);
      if (language !== "en") assert.notEqual(text, ENGLISH[key].message, `${language} ${key}`);
    }
    // The browsers take 132 characters at most.
    assert.ok(TEXTS[language].extDescription.message.length <= 132, language);
  }
});

test("names and numbers are in every language", () => {
  for (const key of KEYS) {
    for (const word of ENGLISH[key].message.match(/EGM Downloader|AppImage|https?\b|\b(?:1\.6|26)\b/g) ?? []) {
      for (const language of LANGUAGES) assert.ok(TEXTS[language][key].message.includes(word), `${language} ${key} ${word}`);
    }
  }
});

test("the English in the pages is the same as in _locales/en", () => {
  for (const page of PAGES) {
    const html = read(page);
    const marked = [...html.matchAll(/<\w+[^>]* data-i18n="([^"]+)"[^>]*>([^<]*)</g)];
    assert.equal(marked.length, html.match(/ data-i18n="/g).length, page);
    for (const [, key, text] of marked) assert.equal(unescape(text), ENGLISH[key]?.message, `${page} ${key}`);
    for (const [, title, label, key] of html.matchAll(/ title="([^"]*)" aria-label="([^"]*)" data-i18n-label="([^"]+)"/g)) {
      assert.deepEqual([title, label], [ENGLISH[key].message, ENGLISH[key].message]);
    }
    // No other text in the page, apart from the name.
    const rest = html.replace(/<(svg|script)[\s\S]*?<\/\1>/g, "").replace(/<(\w+)[^>]* data-i18n="[^>]*>[^<]*<\/\1>/g, "");
    assert.deepEqual([...rest.matchAll(/>([^<]+)</g)].map((m) => m[1].trim()).filter((t) => t && t !== "Send to EGM Downloader"), [], page);
  }
});

test("every text is used, and every text that is asked for exists", () => {
  const used = new Set(["htmlLang"]);
  for (const page of PAGES) for (const [, key] of read(page).matchAll(/ data-i18n(?:-label)?="([^"]+)"/g)) used.add(key);
  for (const [, key] of read("manifest.json").matchAll(/__MSG_(\w+)__/g)) used.add(key);
  for (const [, key] of read("popup.js").matchAll(/\[REASON\.\w+\]: "(\w+)"/g)) used.add(key);
  for (const [, key] of read("options.js").matchAll(/say\("(\w+)"/g)) used.add(key);
  for (const [, a, b] of read("options.js").matchAll(/text\([^()]* \? "(\w+)" : "(\w+)"\)/g)) used.add(a).add(b);
  assert.deepEqual([...used].sort(), [...KEYS].sort());
});

test("lib/i18n.js fills the page, its labels, its language and its direction", () => {
  for (const language of LANGUAGES) {
    const marked = { dataset: { i18n: "sendToApp" }, textContent: "" };
    const gear = { dataset: { i18nLabel: "openSettings" }, title: "", setAttribute(name, value) { this[name] = value; } };
    const root = {};
    const sandbox = {
      document: { documentElement: root, querySelectorAll: (what) => ({ "[data-i18n]": [marked], "[data-i18n-label]": [gear] })[what] },
      browser: { i18n: { getMessage: (key) => TEXTS[language][key].message } },
    };
    sandbox.globalThis = sandbox;
    vm.runInNewContext(read("lib/i18n.js"), sandbox);
    assert.equal(marked.textContent, TEXTS[language].sendToApp.message);
    assert.equal(gear.title, TEXTS[language].openSettings.message);
    assert.equal(gear["aria-label"], gear.title);
    assert.equal(root.lang, TEXTS[language].htmlLang.message);
    assert.equal(root.dir, language === "ar" ? "rtl" : "ltr");
  }
});

test("both pages load lib/i18n.js before their own script; the address and the code run from left to right", () => {
  for (const [page, script] of [["popup.html", "popup.js"], ["options.html", "options.js"]]) {
    const html = read(page);
    assert.ok(html.indexOf('src="lib/i18n.js"') > 0 && html.indexOf('src="lib/i18n.js"') < html.indexOf(`src="${script}"`), page);
  }
  assert.match(read("popup.html"), /<p id="address" dir="ltr"/);
  assert.match(read("options.html"), /<span id="saved-code" dir="ltr"/);
  assert.match(read("options.html"), /<input id="code-input" type="text" dir="ltr"/);
});
