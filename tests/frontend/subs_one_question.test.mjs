// Subscriptions window: one question at a time. The page's questions share one box and its buttons. With the
// question before channel 1 is removed still open, the Tab key reaches the page behind it. A second question
// opened there (the Delete entry of channel 2's menu, or a message that arrives late) took over the text, and
// its button answered both: channel 1 was removed by a question that named only channel 2, or by the OK of a
// message. Now a question that opens answers the open one as Cancel first.
import { test, after } from "node:test";
import assert from "node:assert/strict";
import { bootSubsPage } from "./harness.mjs";

const windows = [];
after(() => windows.forEach((w) => w.close()));
const json = (body) => ({ ok: true, json: async () => body });
const tick = () => new Promise((r) => setTimeout(r, 20));
const chan = (n) => ({ id: `s${n}`, url: `https://example.com/@chan${n}`, name: `Chan ${n}`, auto_fetch_on_open: false, format: "video", videos: [{ video_id: `v${n}`, title: "A video", upload_date: "20261001" }] });
const open = (t) => t.d.getElementById("egm-confirm-overlay").classList.contains("open");
const text = (t) => t.d.getElementById("egm-confirm-msg").textContent;
const left = (t) => t.w.eval("subs.map(s => s.id).join(',')");

async function boot() {
  const removed = [];
  const t = await bootSubsPage({
    onFetch: (u, o) => {
      if (u === "/api/subscriptions") return json({ subscriptions: [chan(1), chan(2)] });
      if (u === "/api/subscriptions/remove") { removed.push(JSON.parse(o.body).id); return json({ ok: true }); }
    },
  });
  windows.push(t.w);
  t.w.eval("activeSub = subs[0]; renderDetail();");
  return { ...t, removed };
}

test("a second Delete question cancels the open one: its Delete button removes only the channel it names", async () => {
  const t = await boot();
  t.d.querySelector('.fetch-btn[onclick*="removeSub"]').click();   // channel 1
  await tick();
  assert.match(text(t), /Chan 1/);
  t.w.eval("kebabDeleteSub('s2')");                                 // the Delete entry of channel 2's menu, behind the question
  await tick();
  assert.equal(open(t), true, "the second question did not open");
  assert.match(text(t), /Chan 2/, "the question on screen is not the last one asked");
  t.d.getElementById("egm-confirm-ok").click();
  await tick();
  assert.equal(left(t), "s1", "the Delete button of the question about channel 2 removed channel 1 too");
  assert.deepEqual(t.removed, ["s2"], "the backend was asked to remove a channel the question did not name");
});

test("a message that arrives over the Delete question does not answer it: its OK keeps the channel", async () => {
  const t = await boot();
  t.d.querySelector('.fetch-btn[onclick*="removeSub"]').click();
  await tick();
  t.w.eval("egmAlert('Could not save the folder')");
  await tick();
  assert.equal(text(t), "Could not save the folder");
  t.d.getElementById("egm-confirm-ok").click();
  await tick();
  assert.equal(open(t), false);
  assert.equal(left(t), "s1,s2", "the OK of a message removed the channel");
  assert.deepEqual(t.removed, [], "the backend was asked to remove the channel");
});

test("the question that was open answers Cancel at once, and one Escape listener is left for the new one", async () => {
  const t = await boot();
  let listening = 0;
  const add = t.d.addEventListener.bind(t.d), remove = t.d.removeEventListener.bind(t.d);
  t.d.addEventListener = (type, fn, o) => { if (type === "keydown") listening++; return add(type, fn, o); };
  t.d.removeEventListener = (type, fn, o) => { if (type === "keydown") listening--; return remove(type, fn, o); };
  t.w.eval("window.__first = 'none'; window.__second = 'none'; egmPrompt('Folder?', 'abc').then(v => { window.__first = v; });");
  await tick();
  t.w.eval("egmConfirm('Remove?').then(v => { window.__second = v; });");
  await tick();
  assert.equal(t.w.eval("window.__first"), null, "the open question was not answered Cancel when the next one opened");
  assert.equal(t.w.eval("window.__second"), "none", "the new question was answered before anyone answered it");
  assert.equal(open(t), true);
  assert.equal(listening, 1, "two questions listen for Escape");
  assert.equal(t.d.activeElement.id, "egm-confirm-cancel", "the new question does not open as its own kind does");
  t.d.getElementById("egm-confirm-ok").click();
  await tick();
  assert.equal(t.w.eval("window.__second"), true);
  assert.equal(listening, 0, "a closed question still listens for keys");
  // and a question asked after all that works as before
  t.w.eval("egmConfirm('Again?').then(v => { window.__second = v; });");
  await tick();
  t.d.getElementById("egm-confirm-cancel").click();
  await tick();
  assert.equal(t.w.eval("window.__second"), false);
  assert.equal(open(t), false);
});
