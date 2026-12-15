// Send to EGM Downloader: the settings page, one field for the pairing code.
// Licence: GNU Affero General Public License v3.0 (see LICENSE).
//
// The code is kept in the extension's local storage area (never the synced one). It is written
// nowhere else.
(function () {
  "use strict";

  const api = globalThis.browser ?? globalThis.chrome;
  const { isValidCode, normalizeCode } = globalThis.EgmLink;
  const STORAGE_KEY = "pairingCode";
  const HIDDEN_CODE = "•".repeat(26);

  const byId = (id) => document.getElementById(id);
  let saved = null;      // the saved code, or null
  let shown = false;     // whether the saved code is shown in full

  function render() {
    byId("status").textContent = saved === null ? "No code is saved." : "A code is saved.";
    byId("saved-row").hidden = saved === null;
    byId("saved-code").textContent = saved === null ? "" : (shown ? saved : HIDDEN_CODE);
    byId("toggle-show").textContent = shown ? "Hide" : "Show";
  }

  function say(text) {
    byId("message").textContent = text;
  }

  async function load() {
    try {
      const stored = await api.storage.local.get(STORAGE_KEY);
      saved = isValidCode(stored[STORAGE_KEY]) ? stored[STORAGE_KEY] : null;
    } catch (error) {
      saved = null;
    }
    shown = false;
    render();
  }

  byId("code-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const input = byId("code-input");
    const code = normalizeCode(input.value);
    if (code === null) {
      say("That is not a valid code. A code is 26 characters: the letters A to Z and the digits 2 to 7. Nothing was saved.");
      return;
    }
    try {
      await api.storage.local.set({ [STORAGE_KEY]: code });
    } catch (error) {
      say("The browser could not save the code. Nothing was saved.");
      return;
    }
    input.value = "";
    await load();
    say("Code saved.");
  });

  byId("toggle-show").addEventListener("click", () => {
    shown = !shown;
    render();
  });

  byId("remove").addEventListener("click", async () => {
    try {
      await api.storage.local.remove(STORAGE_KEY);
    } catch (error) {
      say("The browser could not remove the code.");
      return;
    }
    await load();
    say("Code removed.");
  });

  load();
})();
