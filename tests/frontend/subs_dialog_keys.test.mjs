// Subscriptions window: the page's own question box (_egmDialog). Escape answers Cancel while it is open, with
// or without a text box, and leaves no key listener behind. Only the question before a channel is removed opens
// with the focus on Cancel; every other one opens on OK (or on its text box).
import { test, after } from "node:test";
import assert from "node:assert/strict";
import { bootSubsPage } from "./harness.mjs";

const windows = [];
after(() => windows.forEach((w) => w.close()));
const json = (body) => ({ ok: true, json: async () => body });
const tick = () => new Promise((r) => setTimeout(r, 20));
const open = (t) => t.d.getElementById("egm-confirm-overlay").classList.contains("open");
const key = (t, k) => (t.d.activeElement || t.d.body).dispatchEvent(new t.w.KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true }));

async function boot() {
  const t = await bootSubsPage({
    onFetch: (u) => {
      if (u === "/api/subscriptions") return json({ subscriptions: [{ id: "s1", url: "https://example.com/@chan", name: "Chan", auto_fetch_on_open: false, format: "video", videos: [{ video_id: "v1", title: "A video", upload_date: "20261001" }] }] });
      if (u === "/api/subscriptions/remove") return json({ ok: true });
    },
  });
  windows.push(t.w);
  t.w.eval("activeSub = subs[0]; renderDetail();");
  return t;
}
// Opens a question from the page's own code and keeps its answer in window.__answer
const ask = (t, call) => t.w.eval(`window.__answer = 'none'; ${call}.then(v => { window.__answer = v; });`);

test("Escape on the question before a channel is removed answers Cancel and the channel stays", async () => {
  const t = await boot();
  t.d.querySelector('.fetch-btn[onclick*="removeSub"]').click();
  await tick();
  assert.equal(open(t), true, "Delete did not ask");
  key(t, "a");
  await tick();
  assert.equal(open(t), true, "a key other than Escape closed the question");
  key(t, "Escape");
  await tick();
  assert.equal(open(t), false, "Escape left the question open");
  assert.equal(t.w.eval("subs.length"), 1, "Escape removed the channel");
  assert.equal(t.calls.fetch.includes("/api/subscriptions/remove"), false, "the backend was asked to remove the channel");
});

test("Escape closes a question with a text box as Cancel, and Enter there still answers with the text", async () => {
  const t = await boot();
  ask(t, "egmPrompt('Folder?', 'abc')");
  await tick();
  key(t, "Escape");
  await tick();
  assert.equal(open(t), false);
  assert.equal(t.w.eval("window.__answer"), null, "Escape in the text box did not answer Cancel");
  ask(t, "egmPrompt('Folder?', 'abc')");
  await tick();
  key(t, "Enter");
  await tick();
  assert.equal(t.w.eval("window.__answer"), "abc", "Enter in the text box no longer answers with the text");
});

test("Escape closes a message with one button", async () => {
  const t = await boot();
  ask(t, "egmAlert('Done')");
  await tick();
  key(t, "Escape");
  await tick();
  assert.equal(open(t), false, "Escape left the message open");
});

test("a closed question leaves no key listener on the page", async () => {
  const t = await boot();
  let listening = 0;
  const add = t.d.addEventListener.bind(t.d), remove = t.d.removeEventListener.bind(t.d);
  t.d.addEventListener = (type, fn, o) => { if (type === "keydown") listening++; return add(type, fn, o); };
  t.d.removeEventListener = (type, fn, o) => { if (type === "keydown") listening--; return remove(type, fn, o); };
  for (const close of [() => t.d.getElementById("egm-confirm-cancel").click(), () => t.d.getElementById("egm-confirm-ok").click(), () => key(t, "Escape")]) {
    ask(t, "egmConfirm('Remove?')");
    await tick();
    assert.equal(listening, 1, "the open question does not listen for Escape");
    close();
    await tick();
    assert.equal(listening, 0, "the closed question still listens for keys");
  }
});

test("only the question before something is removed opens on Cancel; every other one opens on OK", async () => {
  const t = await boot();
  const cases = [
    ["egmAlert('Done')", "egm-confirm-ok", "a message with one button"],
    ["_egmDialog('Go on?', { showCancel: true, danger: false })", "egm-confirm-ok", "a question that removes nothing"],
    ["_egmDialog('Gone.', { showCancel: false, danger: true })", "egm-confirm-ok", "a red button with no Cancel"],
    ["egmConfirm('Remove?')", "egm-confirm-cancel", "the question before something is removed"],
  ];
  for (const [call, focused, what] of cases) {
    ask(t, call);
    await tick();
    assert.equal(t.d.activeElement.id, focused, `${what} opens with the focus on the wrong button`);
    t.d.getElementById("egm-confirm-ok").click();
    await tick();
  }
});
