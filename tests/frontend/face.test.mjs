// The Face of the main window (egm_face): Circles by default, v2 and Classic on request; who
// was on v2 in 1.6 without choosing it stays there. Read before the page is
// drawn, switched with no reload, independent of the theme. jsdom has no layout and no view
// transitions, so how the switch looks is not covered here; what it does to the page and the storage is.
import { test } from "node:test";
import assert from "node:assert/strict";
import { bootPage, CURRENT_APP_VERSION, en } from "./harness.mjs";

const wait = (ms) => new Promise((r) => setTimeout(r, ms));

// Boots the page with egm_face set to `stored` (or absent), collecting uncaught errors.
async function boot(stored, opts = {}) {
  const errors = [];
  const page = await bootPage({
    ...opts,
    prep(w) {
      w.addEventListener("error", (e) => errors.push(e.message));
      if (stored !== undefined) w.localStorage.setItem("egm_face", stored);
      if (opts.prep) opts.prep(w);
    },
  });
  // the names live in one place in the page; the tests read them from there
  const { FACE_KEY: KEY, FACE_CLASSES: { v2: CLS, circles: CIRCLES } } = page.w;
  return { ...page, errors, KEY, CLS, CIRCLES, isV2: () => page.d.body.classList.contains(CLS) };
}

// The Face button that is pressed in the Themes tab; exactly one is.
function pressed(d) {
  const on = [...d.querySelectorAll('#face-seg button[aria-pressed="true"]')];
  assert.equal(on.length, 1, "one Face button is pressed");
  return on[0].dataset.face;
}

test("the names are the placeholders, and each is written once in the page's scripts", async () => {
  const { w, d, KEY, CLS, CIRCLES } = await boot(undefined);
  assert.equal(KEY, "egm_face");
  assert.equal(CLS, "face-v2");
  assert.equal(CIRCLES, "face-circles");
  assert.deepEqual(Object.keys(w.FACE_CLASSES), ["v2", "circles", "classic"]);
  const scripts = [...d.querySelectorAll("script")].map((s) => s.textContent).join("\n");
  assert.equal(w.FACE_PROMPT_KEY, "egm_face_prompt");
  for (const name of [KEY, CLS, CIRCLES, w.FACE_PROMPT_KEY]) {
    assert.equal(scripts.split(`'${name}'`).length - 1 + scripts.split(`"${name}"`).length - 1, 1, `${name} is a constant in one place`);
  }
  w.close();
});

test("no key gives Circles, each name gives its Face, and nothing is written at load", async () => {
  for (const stored of [undefined, "circles", "v2", "classic"]) {
    const { w, d, errors, KEY } = await boot(stored);
    const face = stored || "circles";
    assert.equal(w.faceNow(), face, `stored ${stored}`);
    assert.equal(d.body.className.trim(), w.FACE_CLASSES[face]);
    assert.equal(w.localStorage.getItem(KEY), stored === undefined ? null : stored, "the key is as it was");
    assert.equal(pressed(d), face, "its button is pressed");
    assert.deepEqual(errors, []);
    w.close();
  }
});

test("who was asked in 1.6 and chose nothing stays on v2, is asked once more, and keeps v2 after closing that too", async () => {
  const from16 = (w) => { w.localStorage.setItem("egm_face_prompt", "1"); };
  const first = await boot(undefined, { prep: from16 });
  assert.equal(first.w.faceNow(), "v2", "not moved to the new default");
  assert.equal(first.w.localStorage.getItem(first.KEY), null, "nothing is written at load");
  await gotIt(first.d);
  assert.equal(shown(first.d, PROMPT), true, "asked once more: Circles was not in the question of 1.6");
  first.d.getElementById("face-prompt-close-btn").click();
  const next = await nextLaunch(first.w);
  assert.equal(next.w.faceNow(), "v2", "still v2 at the next launch");
  await gotIt(next.d);
  assert.equal(shown(next.d, PROMPT), false, "and not asked a third time");
  first.w.close(); next.w.close();
  // a choice made in 1.6 stays too
  const chose = await boot("classic", { prep: from16 });
  assert.equal(chose.w.faceNow(), "classic");
  await gotIt(chose.d);
  assert.equal(shown(chose.d, PROMPT), true);
  chose.d.getElementById("face-prompt-close-btn").click();
  assert.equal(chose.w.localStorage.getItem(chose.KEY), "classic");
  chose.w.close();
});

// One value per kind of bad input: other case, spaces, the class itself, markup, JSON, the empty string.
const BAD = ["Circles", "face-circles", "toString", "constructor", "Classic", "CLASSIC", " classic", "classic ", "v1", "face-v2", "classic face-v2", "<img src=x onerror=alert(1)>", '"classic"', "null", "0", ""];

test("a bad stored value counts as no choice, throws nothing and is left as it was", async () => {
  for (const bad of BAD) {
    const { w, d, errors, KEY, CIRCLES } = await boot(bad);
    assert.equal(w.faceNow(), "circles", JSON.stringify(bad));
    assert.equal(d.body.className.split(/\s+/).filter(Boolean).join(" "), CIRCLES, `only the Face class is on body: ${JSON.stringify(bad)}`);
    assert.equal(w.localStorage.getItem(KEY), bad, "not rewritten at load");
    assert.equal(d.querySelectorAll("img[src=x]").length, 0);
    assert.deepEqual(errors, [], JSON.stringify(bad));
    w.close();
  }
});

test("storage that cannot be read gives Circles and throws nothing", async () => {
  const { w } = await boot("classic");
  const real = w.Storage.prototype.getItem;
  w.Storage.prototype.getItem = () => { throw new Error("storage is off"); };
  try { assert.equal(w.faceStored(), "circles"); } finally { w.Storage.prototype.getItem = real; }
  assert.equal(w.faceStored(), "classic");
  w.close();
});

test("the boot script is the first thing in body, before anything that is drawn", async () => {
  const { w, d } = await boot(undefined);
  const first = d.body.firstElementChild;
  assert.equal(first.tagName, "SCRIPT");
  assert.match(first.textContent, /faceBoot\(\);/);
  assert.equal(first.nextElementSibling.tagName, "HEADER");
  w.close();
});

test("applyFace changes the class, stores the value and presses its button, with no reload", async () => {
  const { dom, w, d, errors, KEY, isV2 } = await boot("v2");
  const jsdomErrors = [];
  dom.virtualConsole.on("jsdomError", (e) => jsdomErrors.push(e.message));   // a reload or a navigation is reported here
  const fetched = [];
  const realFetch = w.fetch;
  w.fetch = (u, o) => { fetched.push(u); return realFetch(u, o); };
  const timers = [];
  const realTimeout = w.setTimeout;
  w.setTimeout = (fn, ms) => { timers.push(String(fn)); return realTimeout(fn, ms); };
  w.__kept = { n: 1 };
  const urls = d.getElementById("urls");
  urls.value = "https://example.com/a";
  const href = w.location.href;

  w.applyFace("classic");
  assert.equal(isV2(), false);
  assert.equal(w.localStorage.getItem(KEY), "classic");
  assert.equal(pressed(d), "classic");
  assert.equal(d.documentElement.classList.contains("face-switching"), false, "the switching mark is gone");

  w.applyFace("v2");
  assert.equal(isV2(), true);
  assert.equal(w.localStorage.getItem(KEY), "v2", "v2 is stored as a value, not as no key");
  assert.equal(pressed(d), "v2");

  await wait(50);
  assert.deepEqual(w.__kept, { n: 1 }, "the page is the same page");
  assert.equal(d.getElementById("urls"), urls, "the same elements");
  assert.equal(urls.value, "https://example.com/a", "what was typed stays");
  assert.equal(w.location.href, href);
  assert.deepEqual(fetched, [], "the switch asks the backend nothing");
  assert.equal(timers.some((t) => t.includes("reload")), false, "no reload is scheduled");
  assert.deepEqual(jsdomErrors, []);
  assert.deepEqual(errors, []);
  w.close();
});

test("applyFace takes only the names of the Faces: anything else is Circles, and it never throws", async () => {
  const { w, errors, KEY, CIRCLES, d } = await boot("classic");
  for (const bad of [undefined, null, 5, {}, [], ...BAD]) {
    w.applyFace("classic");
    w.applyFace(bad);
    assert.equal(w.faceNow(), "circles", JSON.stringify(bad));
    assert.equal(w.localStorage.getItem(KEY), "circles", `stored as Circles: ${JSON.stringify(bad)}`);
    assert.equal(d.body.className.split(/\s+/).filter(Boolean).join(" "), CIRCLES);
  }
  assert.deepEqual(errors, []);
  w.close();
});

test("the same Face again changes nothing and starts no transition", async () => {
  const { w, d, isV2 } = await boot("v2");
  let started = 0;
  d.startViewTransition = (fn) => { started++; fn(); return { ready: Promise.resolve(), finished: Promise.resolve() }; };
  w.applyFace("v2");
  assert.equal(started, 0);
  assert.equal(isV2(), true);
  assert.equal(d.documentElement.classList.contains("face-switching"), false);
  w.close();
});

// A stand in for the browser's view transition: it runs the callback later, as the browser does
// (after it has captured the old look), and lets the test end the transition.
function fakeTransitions(d) {
  const made = [];
  d.startViewTransition = (fn) => {
    const t = { fn, ran: false };
    t.ready = new Promise((res, rej) => { t.skip = () => rej(new Error("skipped")); t.go = res; });
    t.finished = new Promise((res) => { t.end = res; });
    t.run = () => { if (!t.ran) { t.ran = true; fn(); } };
    made.push(t);
    return t;
  };
  return made;
}

test("with motion allowed the switch runs as a view transition, and the mark stays until it has finished", async () => {
  const { w, d, errors, KEY, isV2 } = await boot("v2");
  const made = fakeTransitions(d);
  w.applyFace("classic");
  assert.equal(made.length, 1, "one transition is started");
  assert.equal(w.localStorage.getItem(KEY), "classic", "the choice is stored at once");
  assert.equal(isV2(), true, "the class changes inside the transition, after the old look is captured");
  assert.equal(d.documentElement.classList.contains("face-switching"), true);
  made[0].run();
  assert.equal(isV2(), false);
  assert.equal(d.documentElement.classList.contains("face-switching"), true, "still on while it is drawn");
  made[0].go(); made[0].end();
  await wait(0);
  assert.equal(d.documentElement.classList.contains("face-switching"), false);
  assert.deepEqual(errors, []);
  w.close();
});

test("with reduced motion on the switch is instant: no view transition is started", async () => {
  const { w, d, isV2 } = await boot("v2", {
    prep(w) { w.matchMedia = (q) => ({ matches: /prefers-reduced-motion:\s*reduce/.test(q), addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {} }); },
  });
  const made = fakeTransitions(d);
  w.applyFace("classic");
  assert.equal(made.length, 0);
  assert.equal(isV2(), false, "changed in the same call");
  assert.equal(d.documentElement.classList.contains("face-switching"), false);
  w.applyFace("v2");
  assert.equal(made.length, 0);
  assert.equal(isV2(), true);
  w.close();
});

test("a second choice before the first one is drawn wins, and the page ends on what is stored", async () => {
  const { w, d, KEY, isV2 } = await boot("v2");
  const made = fakeTransitions(d);
  w.applyFace("classic");          // started, its callback has not run yet
  w.applyFace("v2");               // the person changes their mind
  assert.equal(w.localStorage.getItem(KEY), "v2");
  made.forEach((t) => t.run());
  assert.equal(isV2(), true, "the page shows the last choice");
  assert.equal(pressed(d), "v2");
  made.forEach((t) => { t.go(); t.end(); });
  await wait(0);
  assert.equal(d.documentElement.classList.contains("face-switching"), false);

  // and when the first one is already drawn, the second starts its own transition; the first one ending does not take the mark off early
  w.applyFace("classic"); made.at(-1).run();
  const first = made.at(-1);
  w.applyFace("v2");
  assert.notEqual(made.at(-1), first, "a new transition");
  first.go(); first.end();
  await wait(0);
  assert.equal(d.documentElement.classList.contains("face-switching"), true, "the newer switch keeps the mark");
  made.at(-1).run(); made.at(-1).go(); made.at(-1).end();
  await wait(0);
  assert.equal(isV2(), true);
  assert.equal(d.documentElement.classList.contains("face-switching"), false);
  w.close();
});

test("a transition the browser skips still switches, takes the mark off and leaves no unhandled rejection", async () => {
  const { w, d, isV2 } = await boot("v2");
  const unhandled = [];
  const onUnhandled = (reason) => unhandled.push(String(reason));
  process.on("unhandledRejection", onUnhandled);
  try {
    const made = fakeTransitions(d);
    w.applyFace("classic");
    made[0].run(); made[0].skip(); made[0].end();
    await wait(20);
    assert.equal(isV2(), false);
    assert.equal(d.documentElement.classList.contains("face-switching"), false);
    assert.deepEqual(unhandled, []);
  } finally { process.off("unhandledRejection", onUnhandled); }
  w.close();
});

test("a theme change keeps the Face, and a Face change keeps the theme", async () => {
  const { w, d, errors, CLS } = await boot("v2");
  const classes = () => [...d.body.classList].sort().join(" ");
  w.applyTheme("eclipse");
  assert.equal(classes(), ["eclipse", CLS].sort().join(" "), "v2 survives a theme change");
  w.applyFace("classic");
  assert.equal(classes(), "eclipse", "the theme survives a Face change");
  w.applyTheme("ghost");
  assert.equal(classes(), "ghost", "Classic survives a theme change");
  w.applyFace("v2");
  assert.equal(classes(), [CLS, "ghost"].sort().join(" "));
  w.applyTheme("void");
  assert.equal(classes(), CLS, "the default theme is no class, the Face stays");
  assert.equal(w.localStorage.getItem("egm-theme"), "void");
  assert.deepEqual(errors, []);
  w.close();
});

test("the Face buttons are the first controls of the Themes tab, above Create theme, and a click switches", async () => {
  const { w, d, KEY, isV2 } = await boot("v2");
  const tab = d.getElementById("hpanel-themes");
  const seg = d.getElementById("face-seg");
  const buttons = [...seg.querySelectorAll("button")];
  assert.ok(tab.contains(seg));
  assert.ok(seg.compareDocumentPosition(d.getElementById("theme-create-btn")) & w.Node.DOCUMENT_POSITION_FOLLOWING, "above Create theme");
  assert.equal(tab.querySelector("select, button, input"), buttons[0], "the first control in the tab");
  assert.deepEqual(buttons.map((b) => b.dataset.face), ["circles", "v2", "classic"]);
  assert.deepEqual(buttons.map((b) => b.type), ["button", "button", "button"]);
  assert.equal(pressed(d), "v2");
  for (const b of [buttons[2], buttons[0], buttons[1]]) {
    b.click();
    assert.equal(w.faceNow(), b.dataset.face);
    assert.equal(w.localStorage.getItem(KEY), b.dataset.face);
    assert.equal(pressed(d), b.dataset.face);
  }
  assert.equal(isV2(), true);
  seg.click();   // between the buttons: nothing
  assert.equal(w.faceNow(), "v2");
  w.close();
});

test("Circles: its class alone on body, kept at the next launch, by a theme change, by Export and by Import", async () => {
  const { w, d, errors, KEY, CIRCLES } = await boot("circles");
  assert.equal(d.body.className.trim(), CIRCLES);
  assert.equal(w.faceNow(), "circles");
  assert.equal(pressed(d), "circles");
  w.applyTheme("eclipse");
  assert.deepEqual([...d.body.classList].sort(), ["eclipse", CIRCLES].sort());
  w.applyFace("classic");
  assert.equal(d.body.className.trim(), "eclipse");
  w.applyFace("circles");
  assert.equal(w.localStorage.getItem(KEY), "circles");
  assert.deepEqual(errors, []);
  w.close();
  const file = await exportFile("circles");
  assert.equal(file.localStorage.egm_face, "circles");
  const clean = await boot("classic", { settings: seen });
  assert.equal(await importFile(clean, file), 1);
  const next = await nextLaunch(clean.w, { settings: seen });
  assert.equal(next.w.faceNow(), "circles");
  clean.w.close(); next.w.close();
});

// ── Circles changes size when the queue fills or empties (body.has-queue) ──
const card = (d) => { const c = d.createElement("div"); c.className = "vcard"; return c; };

test("has-queue follows the first and the last card in every Face, and only Circles draws a move for it", async () => {
  for (const face of ["v2", "circles", "classic"]) {
    const { w, d, errors } = await boot(face);
    const made = fakeTransitions(d);
    const has = () => d.body.classList.contains("has-queue");
    const root = d.documentElement.classList;
    const q = d.getElementById("results");
    const moves = face === "circles" ? 1 : 0;
    assert.equal(has(), false);
    const a = card(d), b = card(d);
    q.append(a); await wait(0);
    assert.equal(made.length, moves, face);
    if (moves) {
      assert.equal(has(), false, "the class changes inside the transition, after the old look is captured");
      assert.ok(root.contains("queue-moving") && root.contains("face-switching"));
      q.replaceChild(b, a); await wait(0);   // Fetching gives way to the video
      assert.equal(made.length, 1, "a card in place of another is no new move");
      made[0].run(); made[0].go(); made[0].end(); await wait(0);
    } else q.replaceChild(b, a);
    assert.equal(has(), true);
    assert.equal(root.contains("queue-moving") || root.contains("face-switching"), false, "the marks are gone");
    q.append(card(d)); await wait(0);
    assert.equal(made.length, moves, "a second card is no new move");
    q.innerHTML = ""; await wait(0);        // Clear
    assert.equal(made.length, 2 * moves);
    made.forEach((t) => { t.run(); t.go(); t.end(); }); await wait(0);
    assert.equal(has(), false);
    assert.deepEqual(errors, []);
    w.close();
  }
});

test("Circles: with reduced motion the size changes at once; a move overtaken by another ends on what the queue holds", async () => {
  {
    const { w, d } = await boot("circles", {
      prep(w) { w.matchMedia = (q) => ({ matches: /prefers-reduced-motion:\s*reduce/.test(q), addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {} }); },
    });
    const made = fakeTransitions(d);
    d.getElementById("results").append(card(d)); await wait(0);
    assert.equal(made.length, 0);
    assert.equal(d.body.classList.contains("has-queue"), true);
    assert.equal(d.documentElement.className.includes("moving"), false);
    w.close();
  }
  const { w, d, errors } = await boot("circles");
  const made = fakeTransitions(d);
  const q = d.getElementById("results");
  q.append(card(d)); await wait(0);
  q.innerHTML = ""; await wait(0);          // emptied before the first move was drawn
  assert.equal(made.length, 2);
  made.forEach((t) => { t.run(); t.go(); t.end(); }); await wait(0);
  assert.equal(d.body.classList.contains("has-queue"), false);
  // a Face switch right after a card: its own parts are named, not those of the queue's move
  q.append(card(d)); await wait(0);
  w.applyFace("v2");
  assert.equal(d.documentElement.classList.contains("queue-moving"), false);
  made.forEach((t) => { t.run(); t.go(); t.end(); }); await wait(0);
  assert.equal(w.faceNow(), "v2");
  assert.equal(d.body.classList.contains("has-queue"), true);
  assert.equal(d.documentElement.classList.contains("face-switching"), false);
  assert.deepEqual(errors, []);
  w.close();
});

test("the link box fits its height again when Circles changes size", async () => {
  const { w, d } = await boot("circles", { settings: { last_seen_version: CURRENT_APP_VERSION } });
  const ta = d.getElementById("urls");
  Object.defineProperty(ta, "scrollHeight", { configurable: true, get: () => (d.body.classList.contains("has-queue") ? 140 : 180) });
  ta.value = "https://example.org/1";
  ta.dispatchEvent(new w.Event("input"));
  assert.equal(ta.style.height, "180px");
  d.getElementById("results").append(card(d)); await wait(0);
  assert.equal(ta.style.height, "140px");
  d.getElementById("results").innerHTML = ""; await wait(0);
  assert.equal(ta.style.height, "180px", "nothing typed is hidden when it is large again");
  w.close();
});

// ── The recent themes ───────────────────────────────────────────────────────
test("the Themes tab shows the current theme and five more, as buttons, each name in a colour that reads on its band", async () => {
  const nine = ["eclipse", "ghost", "frost", "bone", "haze", "evergreen", "meadow", "abyssal", "canopy"];
  const { w, d, errors } = await boot(undefined, { prep(w) { w.localStorage.setItem("egm-recent-themes", JSON.stringify(nine)); w.localStorage.setItem("egm-theme", "eclipse"); } });
  const chips = () => [...d.querySelectorAll("#theme-list > button.theme-chip")];
  assert.deepEqual(chips().map((c) => c.dataset.theme), nine.slice(0, 6).filter((k, i) => i < 5).concat("void"), "a longer list from an older version is cut to five");
  assert.deepEqual(chips().filter((c) => c.getAttribute("aria-current")).map((c) => c.dataset.theme), ["eclipse"]);
  const lum = (h) => { const [r, g, b] = [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const low = [];
  for (const [key, t] of Object.entries(w.THEME_DATA)) {
    if (key === "custom") continue;
    w.applyTheme(key);
    const on = chips()[0].style.getPropertyValue("--on") === "#000" ? 0 : 1;
    for (const h of t.bg.match(/#[0-9a-f]{6}/gi)) {   // every colour of a gradient
      const l = lum(h);
      if ((Math.max(l, on) + 0.05) / (Math.min(l, on) + 0.05) < 4.5) low.push(key);
    }
  }
  assert.deepEqual(low, []);
  assert.equal(JSON.parse(w.localStorage.getItem("egm-recent-themes")).length, 5);
  chips()[2].click();
  assert.equal(chips()[0].getAttribute("aria-current"), "true");
  assert.deepEqual(errors, []);
  w.close();
});

test("a custom theme's band uses its own text colour, and its name is text, not markup", async () => {
  const { w, d, errors } = await boot(undefined, { prep(w) {
    w.localStorage.setItem("egm-theme", "custom");
    w.localStorage.setItem("egm-custom-theme", JSON.stringify({ name: "<img src=x onerror=alert(1)>", vars: { "--bg": "rgb(250,250,252)", "--surf": "#ffffff", "--acc": "#dd3333", "--text": "#111111" } }));
  } });
  const chip = d.querySelector("#theme-list .theme-chip");
  assert.equal(chip.dataset.theme, "custom");
  assert.equal(chip.style.getPropertyValue("--on"), "#111111");
  assert.equal(chip.querySelector("img"), null);
  assert.equal(chip.textContent, "<img src=x onerror=alert(1)>");
  assert.deepEqual(errors, []);
  w.close();
});

// ── The one time question after What's New ──────────────────────────────────
const shown = (d, id) => d.getElementById(id).style.display !== "none";
const gotIt = async (d) => { d.getElementById("whats-new-dismiss-btn").click(); await wait(0); };
// What's New shows by itself at load when this version has not been seen yet (the harness default).
const PROMPT = "face-prompt-modal";

test("the question shows once, right after What's New closes, and not before", async () => {
  const { w, d, errors, saved } = await boot(undefined);
  const SHOWN = w.FACE_PROMPT_KEY;
  assert.equal(shown(d, "whats-new-modal"), true, "What's New is up on a first launch");
  assert.equal(shown(d, PROMPT), false, "the question waits behind it");
  assert.equal(w.localStorage.getItem(SHOWN), null);
  await gotIt(d);
  assert.equal(shown(d, "whats-new-modal"), false);
  assert.equal(shown(d, PROMPT), true, "Got it brings the question");
  assert.equal(d.getElementById(PROMPT).style.display, "flex");
  assert.equal(w.localStorage.getItem(SHOWN), "2", "remembered as soon as it is shown");
  assert.equal(w.faceNow(), "circles", "the page stays as it is while it asks");
  assert.equal(w.localStorage.getItem("egm_face"), "circles", "the Face on the page is stored, so no later default can change it");
  assert.ok(saved.some((s) => s.last_seen_version === CURRENT_APP_VERSION), "Got it still marks the version as seen");
  assert.deepEqual(errors, []);
  w.close();
});

test("the question has three choices, Circles, v2 and Classic, a close button, and looks like the app's other questions", async () => {
  const { w, d } = await boot(undefined);
  const modal = d.getElementById(PROMPT);
  assert.ok(modal.classList.contains("modal-backdrop"));
  assert.equal(modal.style.display, "none", "hidden at load");
  assert.equal(modal.children.length, 1);
  assert.ok(modal.firstElementChild.classList.contains("modal"));
  const choices = [...modal.querySelectorAll(".modal-actions button")];
  assert.deepEqual(choices.map((b) => b.id), ["face-prompt-circles-btn", "face-prompt-v2-btn", "face-prompt-classic-btn"]);
  assert.deepEqual(choices.map((b) => b.classList.contains("btn-primary")), [true, false, false], "Circles, the default, is the main button");
  assert.deepEqual([...modal.querySelectorAll("button")].map((b) => b.id).sort(), ["face-prompt-circles-btn", "face-prompt-classic-btn", "face-prompt-close-btn", "face-prompt-v2-btn"]);
  assert.equal(modal.querySelectorAll("h3").length, 1);
  assert.equal(modal.querySelectorAll("p").length, 1);
  // a click beside the box is not an answer and does not close it
  await gotIt(d);
  modal.dispatchEvent(new w.MouseEvent("click", { bubbles: true }));
  assert.equal(shown(d, PROMPT), true);
  w.close();
});

test("choosing Classic switches to it, closes the question and it is not asked again", async () => {
  const { w, d, errors, isV2 } = await boot(undefined);
  await gotIt(d);
  d.getElementById("face-prompt-classic-btn").click();
  assert.equal(shown(d, PROMPT), false);
  assert.equal(isV2(), false);
  assert.equal(w.localStorage.getItem("egm_face"), "classic");
  assert.equal(pressed(d), "classic", "the button in Themes agrees");
  // What's New opened again from the footer, and closed: no second question
  d.getElementById("footer-version-pill").click();
  await wait(20);
  assert.equal(shown(d, "whats-new-modal"), true);
  await gotIt(d);
  assert.equal(shown(d, PROMPT), false);
  assert.equal(isV2(), false);
  assert.deepEqual(errors, []);
  w.close();
});

test("choosing v2 or Circles stores it, closes the question and it is not asked again", async () => {
  for (const face of ["v2", "circles"]) {
    const { w, d } = await boot(undefined);
    await gotIt(d);
    d.getElementById(`face-prompt-${face}-btn`).click();
    assert.equal(shown(d, PROMPT), false);
    assert.equal(w.faceNow(), face);
    assert.equal(w.localStorage.getItem("egm_face"), face);
    d.getElementById("footer-version-pill").click();
    await wait(20);
    await gotIt(d);
    assert.equal(shown(d, PROMPT), false);
    w.close();
  }
});

// Boots a second page with the storage the first one left, as the next launch would find it.
async function nextLaunch(prev, opts = {}) {
  const kept = {};
  for (let i = 0; i < prev.localStorage.length; i++) { const k = prev.localStorage.key(i); kept[k] = prev.localStorage.getItem(k); }
  return boot(undefined, { ...opts, prep(w) { for (const [k, v] of Object.entries(kept)) w.localStorage.setItem(k, v); } });
}

test("closing the question without a choice keeps Circles, and it is not asked again, not on the next launch either", async () => {
  const first = await boot(undefined);
  await gotIt(first.d);
  first.d.getElementById("face-prompt-close-btn").click();
  assert.equal(shown(first.d, PROMPT), false);
  assert.equal(first.w.faceNow(), "circles");
  assert.equal(first.w.localStorage.getItem("egm_face"), "circles");
  first.d.getElementById("footer-version-pill").click();
  await wait(20);
  await gotIt(first.d);
  assert.equal(shown(first.d, PROMPT), false, "not again in this session");
  // the next launch, with What's New up again (a newer version): still not asked
  const next = await nextLaunch(first.w);
  assert.equal(shown(next.d, "whats-new-modal"), true);
  await gotIt(next.d);
  assert.equal(shown(next.d, PROMPT), false, "not again on the next launch");
  assert.equal(next.w.faceNow(), "circles");
  first.w.close(); next.w.close();
});

test("with this version already seen there is no What's New at load and no question", async () => {
  const { w, d } = await boot(undefined, { settings: { last_seen_version: CURRENT_APP_VERSION } });
  assert.equal(shown(d, "whats-new-modal"), false);
  assert.equal(shown(d, PROMPT), false);
  assert.equal(w.localStorage.getItem(w.FACE_PROMPT_KEY), null, "not marked as shown: it will be asked after the next What's New");
  w.close();
});

test("after Reset settings the question is asked again", async () => {
  const first = await boot(undefined, {
    onFetch: (u) => (u === "/api/settings/reset" ? { ok: true, json: async () => ({ ok: true }) } : null),
  });
  await gotIt(first.d);
  first.d.getElementById("face-prompt-classic-btn").click();
  assert.equal(first.w.localStorage.getItem(first.w.FACE_PROMPT_KEY), "2");
  first.w.confirm = () => true;
  first.w.setTimeout = (fn, ms) => 0;   // jsdom cannot reload; the next launch is booted below
  first.d.getElementById("adv-reset-btn").click();
  await wait(300);
  assert.equal(first.w.localStorage.getItem(first.w.FACE_PROMPT_KEY), null, "Reset forgets that it was asked");
  const next = await nextLaunch(first.w);
  assert.equal(shown(next.d, "whats-new-modal"), true, "after a reset What's New shows again");
  assert.equal(shown(next.d, PROMPT), false);
  await gotIt(next.d);
  assert.equal(shown(next.d, PROMPT), true, "and the question follows it");
  first.w.close(); next.w.close();
});

test("when it cannot be remembered the question is not asked, and nothing throws", async () => {
  const { w, d, errors } = await boot(undefined);
  const real = w.Storage.prototype.setItem;
  w.Storage.prototype.setItem = () => { throw new Error("storage is full"); };
  try {
    await gotIt(d);
    assert.equal(shown(d, PROMPT), false);
  } finally { w.Storage.prototype.setItem = real; }
  assert.deepEqual(errors, []);
  w.close();
});

// ── Reset, Export and Import ────────────────────────────────────────────────
const seen = { last_seen_version: CURRENT_APP_VERSION };   // no What's New at load: these tests are not about the question

test("Reset settings leaves Circles on the page at once, with no theme class, and the next launch is Circles", async () => {
  for (const stored of ["classic", "v2", "circles", undefined]) {
    const first = await boot(stored, {
      settings: seen,
      onFetch: (u) => (u === "/api/settings/reset" ? { ok: true, json: async () => ({ ok: true }) } : null),
    });
    first.w.applyTheme("eclipse");
    const reloads = [];
    first.w.confirm = () => true;
    first.w.setTimeout = (fn, ms) => { if (String(fn).includes("location.reload")) reloads.push(ms); return 0; };   // jsdom cannot reload
    first.d.getElementById("adv-reset-btn").click();
    await wait(300);
    assert.equal(first.d.body.className.trim(), first.CIRCLES, `after Reset the page is Circles and nothing else (was ${stored})`);
    assert.equal(first.w.localStorage.getItem(first.KEY), null, "the stored Face is gone with the other egm_ keys");
    assert.equal(reloads.length, 1, "the reload Reset already did is still scheduled");
    const next = await nextLaunch(first.w);
    assert.equal(next.w.faceNow(), "circles", "the next launch is Circles");
    assert.deepEqual(first.errors, []);
    first.w.close(); next.w.close();
  }
});

// Runs Export with only Themes & preferences ticked (or only Settings) and returns the file's content.
async function exportFile(stored, { themes = true, before } = {}) {
  let content = null;
  const page = await boot(stored, {
    settings: seen,
    prep(w) { w.electronAPI = { saveFile: async (name, c) => { content = c; return { ok: true }; } }; },
  });
  if (before) before(page);
  const keysBefore = page.w.localStorage.getItem(page.KEY);
  page.w._egmSelectorModal = async () => ({ settings: !themes, history: false, themes, subscriptions: false });
  page.d.getElementById("adv-export-btn").click();
  await wait(300);
  assert.ok(content, "export wrote a file");
  assert.equal(page.w.localStorage.getItem(page.KEY), keysBefore, "exporting stores nothing");
  page.w.close();
  return JSON.parse(content);
}

test("Export always says which Face the page shows, the default with no key too", async () => {
  assert.equal((await exportFile(undefined)).localStorage.egm_face, "circles", "the default, stored as no key, is written by name");
  assert.equal((await exportFile("classic")).localStorage.egm_face, "classic");
  assert.equal((await exportFile("v2")).localStorage.egm_face, "v2");
  assert.equal((await exportFile("junk")).localStorage.egm_face, "circles", "a bad stored value is exported as what the page shows");
  // the page decides, not an old stored value
  assert.equal((await exportFile(undefined, { before: (p) => p.w.applyFace("classic") })).localStorage.egm_face, "classic");
  // without Themes & preferences it stays out
  assert.equal("egm_face" in (await exportFile("classic", { themes: false })).localStorage, false);
});

// Runs Import of `file` on `page` with Themes & preferences ticked; resolves with how many reloads were scheduled.
async function importFile(page, file) {
  const reloads = [];
  page.w.setTimeout = (fn, ms) => { if (String(fn).includes("location.reload")) reloads.push(ms); return 0; };   // jsdom cannot reload
  page.w.electronAPI = { openFile: async () => ({ content: JSON.stringify(file) }) };
  page.w._egmSelectorModal = async () => ({ settings: false, history: false, themes: true, subscriptions: false });
  page.d.getElementById("adv-import-btn").click();
  await wait(300);
  return reloads.length;
}

test("Export then Import on a clean profile carries the Face both ways: Classic to a clean profile, the default to a Classic profile", async () => {
  // a Classic machine exports; a clean profile (Circles, no key) imports and is Classic at its next launch
  {
    const file = await exportFile("classic");
    const clean = await boot(undefined, { settings: seen });
    assert.equal(clean.w.faceNow(), "circles", "a clean profile starts as Circles");
    assert.equal(await importFile(clean, file), 1, "the page reloads to show it");
    assert.equal(clean.w.localStorage.getItem(clean.KEY), "classic");
    const next = await nextLaunch(clean.w, { settings: seen });
    assert.equal(next.w.faceNow(), "classic", "Classic after the reload");
    assert.equal(pressed(next.d), "classic");
    clean.w.close(); next.w.close();
  }
  // a machine that never chose (no key) exports; a profile set to Classic imports and is Circles at its next launch
  {
    const file = await exportFile(undefined);
    const other = await boot("classic", { settings: seen });
    assert.equal(other.isV2(), false);
    assert.equal(await importFile(other, file), 1);
    assert.equal(other.w.localStorage.getItem(other.KEY), "circles", "the file's Circles replaces the stored Classic");
    const next = await nextLaunch(other.w, { settings: seen });
    assert.equal(next.w.faceNow(), "circles", "Circles after the reload");
    assert.equal(pressed(next.d), "circles");
    other.w.close(); next.w.close();
  }
});

test("Import of a file without a Face, or with one that is not text, leaves this machine's Face alone", async () => {
  for (const ls of [{ "egm-other": "x" }, { egm_face: 5, "egm-other": "x" }, { egm_face: null, "egm-other": "x" }, { egm_face: ["classic"], "egm-other": "x" }]) {
    const page = await boot("classic", { settings: seen });
    await importFile(page, { _egm_export_version: 4, localStorage: ls });
    assert.equal(page.w.localStorage.getItem(page.KEY), "classic", JSON.stringify(ls));
    assert.equal(page.w.localStorage.getItem("egm-other"), "x", "the other keys still come across");
    page.w.close();
  }
});

test("Import of a Face that is no name cannot break the page: the next launch is Circles and throws nothing", async () => {
  const page = await boot("classic", { settings: seen });
  await importFile(page, { _egm_export_version: 4, localStorage: { egm_face: "<img src=x onerror=alert(1)>" } });
  const next = await nextLaunch(page.w, { settings: seen });
  assert.equal(next.w.faceNow(), "circles");
  assert.equal(next.d.body.className.trim(), next.CIRCLES);
  assert.equal(next.d.querySelectorAll("img[src=x]").length, 0);
  assert.deepEqual(next.errors, []);
  page.w.close(); next.w.close();
});

// ── Strings ─────────────────────────────────────────────────────────────────
test("the Face buttons and the question read their texts from the language file", async () => {
  // a language file whose six Face texts are marked, so the page can only show them by reading the keys
  const KEYS = ["face.label", "face.option.v2", "face.option.circles", "face.option.classic", "face.prompt.title", "face.prompt.body"];
  const marked = { ...en, strings: { ...en.strings, ...Object.fromEntries(KEYS.map((k) => [k, `[${k}]`])) } };
  const { w, d } = await boot(undefined, {
    onFetch: (u) => (u === "/api/language/en" ? { ok: true, json: async () => marked } : null),
  });
  assert.equal(d.getElementById("face-label").textContent, "[face.label]");
  const buttons = [...d.querySelectorAll("#face-seg button")];
  assert.deepEqual(buttons.map((b) => b.textContent), ["[face.option.circles]", "[face.option.v2]", "[face.option.classic]"]);
  assert.deepEqual(buttons.map((b) => b.dataset.face), ["circles", "v2", "classic"], "the values stay the stored words in every language");
  const modal = d.getElementById("face-prompt-modal");
  assert.equal(modal.querySelector("h3").textContent, "[face.prompt.title]");
  assert.equal(modal.querySelector("p").textContent, "[face.prompt.body]");
  assert.equal(d.getElementById("face-prompt-circles-btn").textContent, "[face.option.circles]");
  assert.equal(d.getElementById("face-prompt-v2-btn").textContent, "[face.option.v2]");
  assert.equal(d.getElementById("face-prompt-classic-btn").textContent, "[face.option.classic]");
  // and English is what the file says
  assert.equal(en.strings["face.label"], "Face");
  assert.equal(en.strings["face.option.v2"], "v2");
  assert.equal(en.strings["face.option.circles"], "Circles");
  assert.equal(en.strings["face.option.classic"], "Classic");
  w.close();
});

// ── The link box after a switch ─────────────────────────────────────────────
// The link box fits its height to what is typed (autoGrow in _settings.html), and the two Faces
// set it in different type. Measured in Chromium with 8 lines typed: 158 px in Classic, 190 px in
// v2, so without a new fit after the switch 34 px of the text, the caret with it, were hidden until
// the next key. jsdom has no layout, so the test says how tall the content is in each Face.
test("the link box fits its height again after a switch, and what was typed, the focus and the caret stay", async () => {
  const { w, d, errors, CLS } = await boot("classic", { settings: { last_seen_version: CURRENT_APP_VERSION } });
  const ta = d.getElementById("urls");
  Object.defineProperty(ta, "scrollHeight", { configurable: true, get: () => (d.body.classList.contains(CLS) ? 190 : 158) });
  ta.focus();
  ta.value = "https://example.org/1\nhttps://example.org/2\nhttps://exam";
  ta.dispatchEvent(new w.Event("input"));
  assert.equal(ta.style.height, "158px", "fitted for Classic while typing");
  const caret = ta.selectionStart;

  w.applyFace("v2");
  assert.equal(ta.style.height, "190px", "fitted for v2 right after the switch");
  w.applyFace("classic");
  assert.equal(ta.style.height, "158px", "and for Classic on the way back");
  assert.equal(ta.value, "https://example.org/1\nhttps://example.org/2\nhttps://exam");
  assert.equal(d.activeElement, ta, "the box keeps the focus");
  assert.equal(ta.selectionStart, caret);

  // with a view transition the new fit happens with the class change, inside the transition, not before
  const made = fakeTransitions(d);
  w.applyFace("v2");
  assert.equal(ta.style.height, "158px", "not yet: the old look is still to be captured");
  made[0].run();
  assert.equal(ta.style.height, "190px", "fitted when the class changes");
  made[0].go(); made[0].end();
  await wait(0);
  assert.deepEqual(errors, []);
  w.close();
});

test("a click while a switch is drawn leaves the menu open; the same click with no switch closes it", async () => {
  // During the switch the browser draws the page as a picture over it, so a click meant for an item in the
  // menu reaches html, outside the menu, and used to close it.
  const { w, d, errors } = await boot(undefined);
  const panel = d.getElementById("hamburger-panel");
  panel.classList.add("open");
  d.documentElement.classList.add("face-switching");
  d.documentElement.dispatchEvent(new w.MouseEvent("click", { bubbles: true }));
  assert.equal(panel.classList.contains("open"), true, "a click during the switch closed the menu");
  d.documentElement.classList.remove("face-switching");
  d.documentElement.dispatchEvent(new w.MouseEvent("click", { bubbles: true }));
  assert.equal(panel.classList.contains("open"), false, "a click outside the menu no longer closes it");
  assert.deepEqual(errors, []);
  w.close();
});

test("the second click of a double click on Got it answers nothing; a single click and the keyboard still answer", async () => {
  // The question opens on the first click on Got it, so the second click of a double click lands on the question.
  const click = (w, el, detail) => el.dispatchEvent(new w.MouseEvent("click", { bubbles: true, detail }));
  let { w, d, errors, isV2 } = await boot(undefined);
  await gotIt(d);
  for (const id of ["face-prompt-circles-btn", "face-prompt-v2-btn", "face-prompt-classic-btn", "face-prompt-close-btn"]) {
    click(w, d.getElementById(id), 2);
    assert.equal(shown(d, PROMPT), true, `the second click of a double click on ${id} answered the question`);
  }
  assert.equal(w.localStorage.getItem("egm_face"), "circles", "a double click stored a choice");
  click(w, d.getElementById("face-prompt-classic-btn"), 1);
  assert.equal(shown(d, PROMPT), false, "a single click no longer answers");
  assert.equal(isV2(), false);
  assert.equal(w.localStorage.getItem("egm_face"), "classic");
  assert.deepEqual(errors, []);
  w.close();
  ({ w, d, errors } = await boot(undefined));
  await gotIt(d);
  // Enter or Space on a focused button gives a click with detail 0
  click(w, d.getElementById("face-prompt-v2-btn"), 0);
  assert.equal(shown(d, PROMPT), false, "the keyboard no longer answers");
  assert.equal(w.localStorage.getItem("egm_face"), "v2");
  assert.deepEqual(errors, []);
  w.close();
});
