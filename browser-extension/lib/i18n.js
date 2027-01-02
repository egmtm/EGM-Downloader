// Send to EGM Downloader: puts the texts of the two pages in the browser's language.
// Licence: GNU Affero General Public License v3.0 (see LICENSE).
//
// The texts are in _locales, one folder for each language. The browser picks the one that fits its
// own language, and English when there is none. The English in the pages is the same as in
// _locales/en (a test holds them equal).
(function () {
  "use strict";

  const api = globalThis.browser ?? globalThis.chrome;
  const text = (key) => api.i18n.getMessage(key);

  for (const element of document.querySelectorAll("[data-i18n]")) {
    element.textContent = text(element.dataset.i18n);
  }
  for (const element of document.querySelectorAll("[data-i18n-label]")) {
    element.title = text(element.dataset.i18nLabel);
    element.setAttribute("aria-label", element.title);
  }
  // The language that is shown, which is not always the browser's own.
  const language = text("htmlLang");
  document.documentElement.lang = language;
  document.documentElement.dir = language === "ar" ? "rtl" : "ltr";
})();
