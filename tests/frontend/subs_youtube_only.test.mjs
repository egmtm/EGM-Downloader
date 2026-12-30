// Subscriptions window: YouTube only. Adding another site's channel says so, and so does Download on a channel
// of another site that was saved before; that channel stays in the list.
import { test, after } from "node:test";
import assert from "node:assert/strict";
import { bootSubsPage, en } from "./harness.mjs";

const windows = [];
after(() => windows.forEach((w) => w.close()));
const json = (body, status = 200) => ({ ok: status < 400, status, json: async () => body });
const settle = (ms = 40) => new Promise((r) => setTimeout(r, ms));
const MESSAGE = en.strings["subscriptions.error.youtube_only"];

async function boot({ url = "https://vimeo.com/channels/staffpicks", refuse } = {}) {
  const downloads = [];
  const t = await bootSubsPage({
    onFetch: (u, o) => {
      if (u === "/api/subscriptions") return json({ subscriptions: [{ id: "s1", url, name: "Chan", auto_fetch_on_open: false, format: "video", videos: [{ video_id: "v1", title: "A video", upload_date: "20261001" }] }] });
      if (u === "/api/subscriptions/add") return json(refuse, 400);
      if (u === "/api/download") { downloads.push(JSON.parse(o.body).url); return json({ job_id: "j1" }); }
    },
  });
  windows.push(t.w);
  t.w.eval("activeSub = subs[0]; renderDetail();");
  return {
    ...t, downloads,
    says: () => t.d.getElementById("egm-confirm-overlay").classList.contains("open") ? t.d.getElementById("egm-confirm-msg").textContent : null,
    ok: async () => { t.d.getElementById("egm-confirm-ok").click(); await settle(); },
    download: async () => {
      const box = t.d.querySelector(".video-check");
      box.checked = true;
      box.dispatchEvent(new t.w.Event("change", { bubbles: true }));
      t.d.getElementById("dl-selected-btn").click(); await settle();
    },
  };
}

test("a refused channel of another site says why, and the link stays in the box to correct", async () => {
  const t = await boot({ refuse: { error: MESSAGE, error_key: "subscriptions.error.youtube_only" } });
  const box = t.d.getElementById("add-url");
  box.value = "https://vimeo.com/channels/x";
  t.d.getElementById("add-btn").click(); await settle();
  assert.equal(t.says(), MESSAGE);
  await t.ok();
  assert.equal(t.says(), null);
  assert.equal(box.value, "https://vimeo.com/channels/x");
  assert.equal(box.disabled, false);
});

test("another refusal keeps the red border alone", async () => {
  const t = await boot({ refuse: { error: "Already subscribed" } });
  t.d.getElementById("add-url").value = "https://www.youtube.com/@a";
  t.d.getElementById("add-btn").click(); await settle();
  assert.equal(t.says(), null);
  assert.notEqual(t.d.getElementById("add-url").style.borderColor, "");
});

test("Download on a saved channel of another site says why, starts nothing and leaves the channel and the choice as they are", async () => {
  const t = await boot();
  await t.download();
  assert.equal(t.says(), MESSAGE);
  assert.deepEqual(t.downloads, []);
  await t.ok();
  assert.equal(t.w.eval("subs.length"), 1);
  assert.equal(t.d.querySelector(".video-check").checked, true);
  assert.equal(t.d.getElementById("dl-selected-btn").disabled, false);
  assert.equal(t.calls.fetch.includes("/api/subscriptions/remove"), false);
});

for (const url of ["https://www.youtube.com/@chan", "https://m.youtube.com/@chan", "https://youtu.be/abc?list=PL1", "https://www.youtubekids.com/channel/UC123"]) {
  test(`Download works for ${url}`, async () => {
    const t = await boot({ url });
    await t.download();
    assert.equal(t.says(), null);
    assert.deepEqual(t.downloads, ["https://www.youtube.com/watch?v=v1"]);
  });
}

test("a look alike address is another site", async () => {
  const t = await boot();
  for (const url of ["https://youtube.com.example.com/@c", "https://notyoutube.com/@c", "https://notyoutubekids.com/@c", "https://example.com/youtube.com", "https://www.youtube.com@example.com/", "https://example.com\\.youtube.com/", "", "x"]) {
    assert.equal(t.w.eval(`isYouTubeUrl(${JSON.stringify(url)})`), false, url);
  }
});
