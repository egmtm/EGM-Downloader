// Advanced -> Plugins, the mutagen card. The Mac and Linux apps never update mutagen (their
// /api/run-update has no part for it), so a switch there would end in "Update complete" with nothing
// done: the card shows the version only, no switch and no badge. Windows updates it and keeps both.
import { test } from "node:test";
import assert from "node:assert/strict";
import { bootPage } from "./harness.mjs";

const json = (o) => ({ ok: true, json: async () => o });

async function check(platform, mutagen) {
  const { w, d } = await bootPage({
    prep(win) { win.electronAPI = new Proxy({ platform }, { get: (o, k) => (k in o ? o[k] : async () => ({})) }); },
    onFetch(u) {
      if (u === "/api/deno/status?latest=1") return json({ installed: true, version: "2.9.10", up_to_date: true });
      if (u === "/api/check-updates") return json({
        ytdlp: { current: "2026.12.12", latest: "2026.12.12", up_to_date: true, channel: "stable" },
        ffmpeg: { current: "9.0", latest: "9.0", up_to_date: true, channel: "stable" },
        mutagen,
        optlibs: { current: {}, latest: {}, updates_available: 0, up_to_date: true },
      });
    },
  });
  d.getElementById("check-updates-btn").click();
  await new Promise((r) => setTimeout(r, 100));
  const card = [...d.querySelectorAll("#update-grid .upd-item")].find((c) => c.textContent.includes("mutagen"));
  const out = {
    version: card.querySelector(".upd-ver").textContent.trim(),
    badge: card.querySelector(".vbadge")?.textContent ?? null,
    switches: [...d.querySelectorAll("#update-grid input.sw")].map((i) => i.id),
    install: d.getElementById("run-update-btn").style.display !== "none",
  };
  w.close();
  return out;
}

test("Mac and Linux: the mutagen card shows its version only, the others keep their switch", async () => {
  for (const platform of ["mac", "linux"]) {
    const r = await check(platform, { current: "1.48.1", latest: null, up_to_date: null });
    assert.deepEqual(r, { version: "1.48.1", badge: null, switches: ["sw-ytdlp", "sw-ffmpeg", "sw-deno", "sw-optlibs"], install: false }, platform);
  }
});

test("Windows: the mutagen card keeps its switch and badge, and an update turns the switch on", async () => {
  const r = await check("win", { current: "1.48.0", latest: "1.48.1", up_to_date: false });
  assert.deepEqual(r, { version: "1.48.0 → 1.48.1", badge: "↑ Update available", switches: ["sw-ytdlp", "sw-mutagen", "sw-ffmpeg", "sw-deno", "sw-optlibs"], install: true });
});
