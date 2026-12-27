// Send to EGM Downloader: the popup behind the toolbar button.
// Licence: GNU Affero General Public License v3.0 (see LICENSE).
//
// It reads the address of the active tab (the click on the toolbar button allows that, through
// the activeTab permission) and the pairing code saved in this browser. It reads nothing else,
// makes no network request, and writes the address and the code nowhere. The code is used only
// to sign the link; it is never put in a link.
(function () {
  "use strict";

  const api = globalThis.browser ?? globalThis.chrome;
  const { REASON, isValidCode, checkAddress, buildLink } = globalThis.EgmLink;
  const STORAGE_KEY = "pairingCode";

  // One plain line for each reason a page cannot be sent.
  const PAGE_LINES = {
    [REASON.NOT_WEB]: "This page cannot be sent: only web pages (addresses that start with http or https) can be sent.",
    [REASON.ADDRESS_TOO_LONG]: "This page cannot be sent: its address is too long.",
    [REASON.LINK_TOO_LONG]: "This page cannot be sent: its address is too long.",
    [REASON.CREDENTIALS]: "This page cannot be sent: its address carries a user name or password.",
    [REASON.NO_HOST]: "This page cannot be sent: the browser gave no usable address for it.",
    [REASON.UNREADABLE]: "This page cannot be sent: the browser gave no usable address for it.",
    [REASON.HOLDS_CODE]: "This page cannot be sent: this website may have seen your pairing code. In the app, open Advanced, Pairing code, click New code, then paste it in the settings.",
  };

  const byId = (id) => document.getElementById(id);
  const buttons = { send: byId("send"), fetch: byId("fetch") };

  async function savedCode() {
    try {
      const stored = await api.storage.local.get(STORAGE_KEY);
      return isValidCode(stored[STORAGE_KEY]) ? stored[STORAGE_KEY] : null;
    } catch (error) {
      return null;
    }
  }

  async function activeTab() {
    try {
      const tabs = await api.tabs.query({ active: true, currentWindow: true });
      return tabs[0] ?? null;
    } catch (error) {
      return null;
    }
  }

  function setButtons(enabled) {
    buttons.send.disabled = !enabled;
    buttons.fetch.disabled = !enabled;
  }

  // Show what can be done for this code and this page. Returns true when both actions are open.
  // With no code saved, only the line about the pairing code is shown, whatever the page is.
  // The page's address is shown only while it can be sent: a refused one can hold a password or
  // the pairing code.
  function show(code, pageReason, tab) {
    byId("no-code").hidden = code !== null;
    const line = byId("page-problem");
    const pageLine = code !== null && pageReason !== null;
    line.hidden = !pageLine;
    byId("page-problem-text").textContent = pageLine ? (PAGE_LINES[pageReason] ?? PAGE_LINES[REASON.UNREADABLE]) : "";
    byId("page-problem-settings").hidden = pageReason !== REASON.HOLDS_CODE;
    const ready = code !== null && pageReason === null;
    byId("address").hidden = !ready;
    byId("address").textContent = ready ? tab.url.replace(/^https:\/\/(?:www\.)?/i, "") : "";
    setButtons(ready);
    return ready;
  }

  function pageReason(tab, code) {
    const checked = checkAddress(tab ? tab.url : undefined);
    if (!checked.ok) return checked.reason;
    // buildLink refuses this too, but only at the click: by then the address would be on show.
    return code !== null && tab.url.toUpperCase().includes(code) ? REASON.HOLDS_CODE : null;
  }

  async function refresh() {
    const [code, tab] = await Promise.all([savedCode(), activeTab()]);
    show(code, pageReason(tab, code), tab);
  }

  // How the link for the app is opened. Both ways were tested in Firefox and in Chrome. The
  // project owner chose "frame"; the "tab" way is kept behind this constant.
  //   "frame": in a hidden frame inside this popup. The page the person is on is never touched.
  //            The browser's question "open this link?" is shown in or over this popup, which
  //            stays open.
  //   "tab":   in the tab the person is on, with tabs.update(), the documented call for taking a
  //            tab to an address. The browser's question is shown on the page, and the page stays.
  //            But when no application is registered for the link, Firefox replaces the page with
  //            an error page that shows the whole link.
  const OPEN_LINK_IN = "frame";
  if (OPEN_LINK_IN === "frame") document.body.classList.add("frame-way");

  function openInFrame(link) {
    const old = byId("handoff");
    if (old) old.remove();
    const frame = document.createElement("iframe");
    frame.id = "handoff";
    frame.hidden = true;
    frame.src = link;
    document.body.appendChild(frame);
  }

  function openInTab(tab, link) {
    return api.tabs.update(tab.id, { url: link });
  }

  // "On its way" fades away after 7 seconds. Every other line stays: those are problems to read.
  let fade = null;
  function showHandedOver() {
    const line = byId("handed-over");
    line.hidden = false;
    fade = line.animate({ opacity: [1, 0] }, { delay: 6500, duration: 500 });
    fade.onfinish = () => { line.hidden = true; };
  }

  async function act(action) {
    // The time that goes into the link: whole seconds since 1970, at the moment of the click.
    const time = Math.floor(Date.now() / 1000);
    setButtons(false);
    byId("open-problem").hidden = true;
    byId("sign-problem").hidden = true;
    if (fade) fade.cancel();
    byId("handed-over").hidden = true;
    // Read both again at the moment of the click, so what is sent is the page as it is now.
    const [code, tab] = await Promise.all([savedCode(), activeTab()]);
    if (!show(code, pageReason(tab, code), tab)) return;
    // Nothing is opened before the whole link is there, signature included. If the popup is closed
    // while the signature is being made, this stops here and nothing is sent. The two actions stay
    // disabled until then.
    setButtons(false);
    let built;
    try {
      built = await buildLink(action, tab.url, code, time);
    } catch (error) {
      built = { ok: false, reason: REASON.NOT_SIGNED };
    }
    if (!built.ok) {
      if (built.reason === REASON.NOT_SIGNED || built.reason === REASON.BAD_TIME) {
        byId("sign-problem").hidden = false;
        setButtons(true);
        return;
      }
      show(code, built.reason, tab);
      return;
    }
    try {
      if (OPEN_LINK_IN === "tab") await openInTab(tab, built.link);
      else openInFrame(built.link);
    } catch (error) {
      byId("open-problem").hidden = false;
      setButtons(true);
      return;
    }
    if (OPEN_LINK_IN === "tab") {
      window.close();
      return;
    }
    // The popup stays: the browser may show its question here, and this extension cannot see the answer.
    showHandedOver();
    setButtons(true);
  }

  buttons.send.addEventListener("click", () => act("send"));
  buttons.fetch.addEventListener("click", () => act("fetch"));
  async function openSettings() {
    try {
      await api.runtime.openOptionsPage();
    } catch (error) {
      return;
    }
    window.close();
  }
  for (const id of ["open-settings", "no-code-settings", "page-problem-settings"]) byId(id).addEventListener("click", openSettings);

  refresh();
})();
