// Subscriptions window: the question before a channel is removed opens with the focus on Cancel.
// Delete is the first stop of the Tab key after the sort select. With the focus on the question's own Delete
// button, Enter held a moment too long on Delete (or pressed twice) answered the question unseen, and the
// channel was gone. Now that same key lands on Cancel.
import { test, after } from "node:test";
import assert from "node:assert/strict";
import { bootSubsPage } from "./harness.mjs";

const windows = [];
after(() => windows.forEach((w) => w.close()));
const json = (body) => ({ ok: true, json: async () => body });
const tick = () => new Promise((r) => setTimeout(r, 20));

async function boot() {
  const t = await bootSubsPage({
    onFetch: (u) => {
      if (u === "/api/subscriptions") return json({ subscriptions: [{ id: "s1", url: "https://example.com/@chan", name: "Chan", auto_fetch_on_open: false, format: "video", videos: [{ video_id: "v1", title: "A video", upload_date: "20261001" }] }] });
      if (u === "/api/subscriptions/remove") return json({ ok: true });
    },
  });
  windows.push(t.w);
  t.w.eval("activeSub = subs[0]; renderDetail();");
  const del = t.d.querySelector('.fetch-btn[onclick*="removeSub"]');
  assert.ok(del, "the channel panel has no Delete button");
  del.focus();
  del.click();
  await tick();
  assert.equal(t.d.getElementById("egm-confirm-overlay").classList.contains("open"), true, "Delete did not ask");
  return t;
}
const removed = (t) => t.calls.fetch.includes("/api/subscriptions/remove");

test("the key that pressed Delete, still down or pressed again, cancels the question and the channel stays", async () => {
  const t = await boot();
  assert.equal(t.d.activeElement.id, "egm-confirm-cancel", "the question opens with the focus on the button that removes the channel");
  t.d.activeElement.click();   // what Enter does on the focused button
  await tick();
  assert.equal(t.d.getElementById("egm-confirm-overlay").classList.contains("open"), false);
  assert.equal(t.w.eval("subs.length"), 1, "the channel was removed");
  assert.equal(removed(t), false, "the backend was asked to remove the channel");
});

test("the question's own Delete button still removes the channel", async () => {
  const t = await boot();
  t.d.getElementById("egm-confirm-ok").click();
  await tick();
  assert.equal(t.w.eval("subs.length"), 0, "the channel is still there");
  assert.equal(removed(t), true, "the backend was not asked to remove the channel");
});
