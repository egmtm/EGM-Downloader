// Subscriptions window: what "Download selected" sends to the backend.
import { test, after } from "node:test";
import assert from "node:assert/strict";
import { bootSubsPage } from "./harness.mjs";

const windows = [];
after(() => windows.forEach((w) => w.close()));
const json = (body, status = 200) => ({ ok: status < 400, status, json: async () => body });
const settle = (ms = 40) => new Promise((r) => setTimeout(r, ms));

// settings: what /api/settings answers when Download is clicked; null means it cannot be read
async function boot({ settings = {}, sub = {} } = {}) {
  const sent = [];
  let clicked = false;
  const t = await bootSubsPage({
    onFetch: (u, o) => {
      if (u === "/api/subscriptions") return json({ subscriptions: [{
        id: "s1", url: "https://www.youtube.com/@chan", name: "Chan", auto_fetch_on_open: false, format: "video", quality: "720",
        download_folder: "/chan", videos: [{ video_id: "v1", title: "A video", upload_date: "20261001" }], ...sub }] });
      if (u === "/api/settings" && clicked) {
        if (!settings) throw new Error("no answer");
        return json({ language: "en", ...settings });
      }
      if (u === "/api/download") { sent.push(JSON.parse(o.body)); return json({ job_id: "j" + sent.length }); }
    },
  });
  windows.push(t.w);
  t.w.eval("activeSub = subs[0]; renderDetail();");
  return {
    ...t, sent,
    download: async () => {
      const box = t.d.querySelector(".video-check");
      box.checked = true;
      box.dispatchEvent(new t.w.Event("change", { bubbles: true }));
      clicked = true;
      t.d.getElementById("dl-selected-btn").click(); await settle();
    },
  };
}
const pick = (o) => [o.output_format, o.concurrent_fragments, o.embed_metadata, o.subtitles];

test("a download follows the app's Settings: output format, fragments, metadata and subtitles", async () => {
  const t = await boot({ settings: { output_format: "mkv", fragments: 8, embed_metadata: false, subtitles: true, last_folder: "/main" } });
  await t.download();
  assert.equal(t.sent.length, 1);
  assert.deepEqual(pick(t.sent[0]), ["mkv", 8, false, true]);
  assert.equal(t.sent[0].video_height, "720", "the channel keeps its own quality");
  assert.equal(t.sent[0].download_dir, "/chan", "and its own folder");
});

test("with the settings as they come, a download asks for four fragments, as in the main window", async () => {
  const t = await boot({ settings: { output_format: "mp4_h264", fragments: 4, embed_metadata: true, subtitles: false } });
  await t.download();
  assert.deepEqual(pick(t.sent[0]), ["mp4_h264", 4, true, false]);
});

test("settings that cannot be read leave the format and the fragments to the backend, and the download still starts", async () => {
  const t = await boot({ settings: null });
  await t.download();
  assert.equal(t.sent.length, 1);
  assert.equal("output_format" in t.sent[0] || "concurrent_fragments" in t.sent[0], false);
  assert.deepEqual([t.sent[0].embed_metadata, t.sent[0].subtitles], [true, false]);
});
