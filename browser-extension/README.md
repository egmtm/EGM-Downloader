# Send to EGM Downloader

A small browser extension for EGM Downloader. On the page or playlist you are on, one click sends
that page's address from the browser to the EGM Downloader app, in place of copy and paste.

- **Send to app** puts the address in the app's links box.
- **Send and Fetch Info** does the same, then the app starts Fetch Info.

The extension downloads nothing. It reads nothing from the page except its address, and only when
you open it from the toolbar. The address leaves the browser only when you click one of the two
actions, and only to the app on your computer. It makes no network request of any kind. The pairing code is kept in the
browser's own storage for this extension and is not synced. The extension never sends it anywhere
and never puts it in a link: it uses the code only to sign the link it opens for the app.

Status: version 1.0.0. It is not in any store yet.

## Where it works, and where it does not

It works with the **installed** EGM Downloader, version 1.6 or newer, on Windows, on macOS, and on
Linux from the .deb or the .rpm package.

It does **not** work with the Linux AppImage or with the Windows portable.

The extension cannot see whether the app is installed. If nothing happens after a click, check that:

1. EGM Downloader is installed, version 1.6 or newer (not the AppImage, not the portable);
2. the browser was allowed to open the link (it asks the first time);
3. the code saved in the extension is the one the app shows (Advanced tab, **Pairing code**);
4. you answered the browser's question within five minutes of clicking. If it was later than that,
   click again.

Pages that cannot be sent: anything that is not a web page (an address that does not start with
`http` or `https`), an address longer than 2048 characters, an address that carries a user name or
password, an address with white space or a control character in it, and an address that holds the
pairing code itself. The popup says why.

Browsers keep extensions out of private windows unless the person allows it for that extension.

## Languages

The app's ten: Arabic, Dutch, English, French, German, Italian, Japanese, Portuguese, Russian and
Spanish. The extension follows the language of the browser, not the one chosen in the app, and is in
English when the browser's language is not one of these.

## Load it by hand in Firefox (for testing)

Needs Firefox 140 or newer.

1. Open `about:debugging` in the address bar.
2. Click **This Firefox**.
3. Click **Load Temporary Add-on…** and pick the file `manifest.json` in this folder.

The extension stays until you remove it there or close Firefox. Its button appears on the toolbar.

## Load it by hand in Chrome (for testing)

1. Open `chrome://extensions`.
2. Turn on **Developer mode** (top right).
3. Click **Load unpacked** and pick this folder.

Its button is in the Extensions menu (the puzzle piece); from that menu it can be pinned to the
toolbar.

## Pair it with the app

1. Open EGM Downloader, go to the **Advanced** tab and click **Pairing code**. If there is no code
   yet, click **Make code**. Copy the code.
2. Click the extension's button, then the gear (**Open settings**).
3. Paste the code and click **Save code**.

A code is 26 characters, the letters A to Z and the digits 2 to 7. Spaces are taken out and small
letters are made capital; anything else is refused and nothing is saved. The settings page shows
whether a code is saved (hidden until you click **Show**) and has **Remove**.

## Use it

Go to the page you want, click the extension's button, then **Send to app** or **Send and Fetch
Info**. The first time, the browser asks whether this extension may open the link in the app.
Allow it. Both browsers offer to remember that answer. The popup stays open and says that the link
is on its way, a line that fades after a few seconds; click anywhere else to close it.

Each link is signed with the pairing code. The code itself is not in the link. A link is good for
five minutes, and the app takes it once: while the app stays open, the same link does nothing a
second time.

## What it asks the browser for

- `activeTab`: to read the address of the tab you are on, when you open the extension from the toolbar.
- `storage`: to keep the pairing code in this browser's own storage for this extension.

Nothing else: no access to sites, nothing running inside pages, nothing running in the background.

Firefox also shows what data an extension sends out of the browser. This one says browsing activity,
because the address of the page you send goes to another program, the app. It goes nowhere else.

## Files

| File | What it does |
|---|---|
| `manifest.json` | Name, version, the two permissions, the popup and the settings page. |
| `popup.html`, `popup.js` | The menu behind the toolbar button. |
| `options.html`, `options.js` | The settings page with the pairing code. |
| `_locales/` | The texts, one folder for each language. |
| `lib/i18n.js` | Puts the texts of the two pages in the browser's language. |
| `lib/link.js` | Builds and signs the link for the app and checks a pasted code. |
| `style.css` | One style sheet for both pages, light or dark as the browser is. |
| `icons/` | The extension's icon in the sizes the browsers need, and the app's logo for the two pages. |
| `tests/link.test.js` | Unit tests for `lib/link.js`. |
| `tests/popup.test.js` | Unit tests for `popup.js`, run against a stand in for the page. |
| `tests/options.test.js` | Unit tests for `options.js`, run the same way. |
| `tests/i18n.test.js` | Unit tests for the texts and `lib/i18n.js`. |
| `LICENSE` | GNU Affero General Public License v3.0, the same as the app. |

There is no build step and there are no dependencies.

## Tests

From this folder (run here with Node 22):

```
node --test tests/link.test.js tests/popup.test.js tests/options.test.js tests/i18n.test.js
```

## Licence

GNU Affero General Public License v3.0, the same as EGM Downloader. See `LICENSE`.
