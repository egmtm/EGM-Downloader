// Subscriptions window: every way to remove a channel goes through the question, and a click beside it cancels.
// The second click of a double click on Delete lands on the backdrop of the question, so the backdrop must
// answer no. The Delete entry of a channel's menu in the list must ask like the Delete button does.
import { test, after } from "node:test";
import assert from "node:assert/strict";
import { bootSubsPage } from "./harness.mjs";

const windows = [];
after(() => windows.forEach((w) => w.close()));
const json = (body) => ({ ok: true, json: async () => body });
const tick = () => new Promise((r) => setTimeout(r, 20));
const asking = (t) => t.d.getElementById("egm-confirm-overlay").classList.contains("open");
const removed = (t) => t.calls.fetch.includes("/api/subscriptions/remove");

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

test("a click on the backdrop of the question cancels it and the channel stays", async () => {
  const t = await boot();
  t.d.querySelector('.fetch-btn[onclick*="removeSub"]').click();
  await tick();
  assert.equal(asking(t), true, "Delete did not ask");
  t.d.getElementById("egm-confirm-overlay").click();
  await tick();
  assert.equal(asking(t), false, "a click beside the question left it open");
  assert.equal(t.w.eval("subs.length"), 1, "a click beside the question removed the channel");
  assert.equal(removed(t), false, "the backend was asked to remove the channel");
});

test("the Delete entry of a channel's menu asks first, and nothing is removed until the answer", async () => {
  const t = await boot();
  t.w.eval("kebabDeleteSub('s1')");
  await tick();
  assert.equal(asking(t), true, "the menu entry removed the channel without asking");
  assert.equal(t.w.eval("subs.length"), 1);
  assert.equal(removed(t), false, "the backend was asked before the answer");
  t.d.getElementById("egm-confirm-cancel").click();
  await tick();
  assert.equal(t.w.eval("subs.length"), 1, "Cancel removed the channel");
  assert.equal(removed(t), false);
});
