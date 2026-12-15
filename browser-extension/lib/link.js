// Send to EGM Downloader: the link the extension opens, and the check of a pasted pairing code.
// Licence: GNU Affero General Public License v3.0 (see LICENSE).
//
// This file has no extension calls. The popup and the settings page load it with a script tag, and
// the unit tests load it with require(). Its one call into the platform is globalThis.crypto.subtle,
// which is there in a browser page and in Node 22 alike.
//
// The contract with the app:
//   egmdownloader://send?v=2&t=<time>&url=<address>&sig=<signature>
//   egmdownloader://fetch?v=2&t=<time>&url=<address>&sig=<signature>
// <time> is whole seconds since 1970, ten digits. <signature> is HMAC-SHA256, as 64 lower case
// hexadecimal characters, of these bytes (UTF-8, "\n" is the one byte 0x0A, no line end after):
//   egmdownloader/v2\n<action>\n<time>\n<address>
// with the address exactly as the tab gives it, and the 26 characters of the pairing code, as
// ASCII bytes, as the key. The pairing code itself is never put in a link.
// Nothing here writes the address or the code anywhere.
(function (root) {
  "use strict";

  const SCHEME = "egmdownloader";
  const SIGNED_TEXT_START = "egmdownloader/v2";
  const ACTIONS = ["send", "fetch"];
  const MAX_LINK = 4096;      // the app refuses a longer link
  const MAX_ADDRESS = 2048;   // the app refuses a longer address
  const CODE_SHAPE = /^[A-Z2-7]{26}$/;
  // The app refuses an address that holds any white space or control character: its rule is
  // /[\s\x00-\x1f\x7f]/ on the address as it reads it back out of the link. The same rule here,
  // plus U+0085 (a line end that some readers count as white space and JavaScript's \s does not).
  const NOT_SENDABLE = /[\s\x00-\x1f\x7f\x85]/;
  // What a finished link may look like, checked once more before it leaves this file.
  const LINK_SHAPE = /^egmdownloader:\/\/(?:send|fetch)\?v=2&t=[1-9][0-9]{9}&url=[A-Za-z0-9\-_.~%]+&sig=[0-9a-f]{64}$/;
  // The time in a link: whole seconds since 1970 in exactly ten digits with no leading zero.
  const MIN_TIME = 1000000000;
  const MAX_TIME = 9999999999;
  const SIGNATURE_BYTES = 32;   // HMAC-SHA256

  // Why an address or a link is refused. The popup turns each into one plain line.
  const REASON = Object.freeze({
    NO_CODE: "no-code",                    // no code, or not 26 characters of A to Z and 2 to 7
    BAD_ACTION: "bad-action",              // neither "send" nor "fetch"
    UNREADABLE: "unreadable",              // not text, empty, not an address, or with white space or a control character in it
    NOT_WEB: "not-web",                    // not http: or https:
    NO_HOST: "no-host",                    // no host
    CREDENTIALS: "credentials",            // carries a user name or password
    ADDRESS_TOO_LONG: "address-too-long",  // longer than 2048
    LINK_TOO_LONG: "link-too-long",        // the finished link would pass 4096 characters
    BAD_TIME: "bad-time",                  // the time is not a whole number of ten digits
    NOT_SIGNED: "not-signed",              // crypto.subtle is missing, or signing failed
    HOLDS_CODE: "holds-code",              // the address itself holds the pairing code, so the link would too
  });

  // True only for exactly 26 characters of A to Z and 2 to 7.
  function isValidCode(code) {
    return typeof code === "string" && CODE_SHAPE.test(code);
  }

  // What the person pasted, made ready to save: every white space taken out and the letters a to z
  // made upper case. Returns the code, or null when the result is not a valid code. Only the plain
  // letters a to z are changed, so a letter of another alphabet can never turn into a valid one.
  function normalizeCode(input) {
    if (typeof input !== "string") return null;
    const code = input.replace(/\s+/g, "").replace(/[a-z]/g, (letter) => letter.toUpperCase());
    return isValidCode(code) ? code : null;
  }

  // How long an address is, counted the strictest way (its bytes as UTF-8), so the result is never
  // below a count of characters. For an address of plain ASCII, all counts are the same.
  function addressLength(address) {
    return new TextEncoder().encode(address).length;
  }

  // The address, percent encoded: encodeURIComponent, then ! ' ( ) * as well, so that only letters,
  // digits and - _ . ~ % remain. Throws URIError for text encodeURIComponent cannot encode.
  function encodeAddress(address) {
    return encodeURIComponent(address).replace(/[!'()*]/g, (c) => "%" + c.charCodeAt(0).toString(16).toUpperCase());
  }

  // Can this address be sent? { ok: true } or { ok: false, reason }.
  // Stricter than the browser's own reading where the two could differ: the address must start
  // with http:// or https:// as written, and an @ before the path is refused in every case.
  function checkAddress(address) {
    if (typeof address !== "string" || address === "") return { ok: false, reason: REASON.UNREADABLE };
    if (NOT_SENDABLE.test(address)) return { ok: false, reason: REASON.UNREADABLE };
    let parsed;
    try {
      parsed = new URL(address);
    } catch (error) {
      return { ok: false, reason: REASON.UNREADABLE };
    }
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return { ok: false, reason: REASON.NOT_WEB };
    const written = /^https?:\/\/([^/?#]*)/i.exec(address);
    if (!written) return { ok: false, reason: REASON.UNREADABLE };
    const authority = written[1];
    if (authority.includes("@") || parsed.username !== "" || parsed.password !== "") {
      return { ok: false, reason: REASON.CREDENTIALS };
    }
    if (authority === "" || parsed.hostname === "") return { ok: false, reason: REASON.NO_HOST };
    if (addressLength(address) > MAX_ADDRESS) return { ok: false, reason: REASON.ADDRESS_TOO_LONG };
    return { ok: true };
  }

  // The bytes that are signed: egmdownloader/v2\n<action>\n<time>\n<address>, as UTF-8.
  // The address goes in exactly as given: not decoded, not encoded, not rewritten.
  function signedBytes(action, time, address) {
    return new TextEncoder().encode(SIGNED_TEXT_START + "\n" + action + "\n" + String(time) + "\n" + address);
  }

  // The signature as 64 lower case hexadecimal characters, or null when it cannot be made: no
  // crypto.subtle here, a call that fails, or an answer that is not the 32 bytes of HMAC-SHA256.
  async function sign(action, time, address, code) {
    try {
      const subtle = root.crypto.subtle;
      const key = await subtle.importKey("raw", new TextEncoder().encode(code), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
      const answer = await subtle.sign("HMAC", key, signedBytes(action, time, address));
      if (Object.prototype.toString.call(answer) !== "[object ArrayBuffer]") return null;
      const bytes = new Uint8Array(answer);
      if (bytes.length !== SIGNATURE_BYTES) return null;
      return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
    } catch (error) {
      return null;
    }
  }

  // The link to open. A promise of { ok: true, link } or { ok: false, reason }; it never rejects.
  // Never a link the app refuses, and never a link that holds the pairing code.
  // time: whole seconds since 1970, taken by the caller at the moment of the click.
  async function buildLink(action, address, code, time) {
    if (!ACTIONS.includes(action)) return { ok: false, reason: REASON.BAD_ACTION };
    if (!isValidCode(code)) return { ok: false, reason: REASON.NO_CODE };
    // Number.isInteger is false for anything that is not a number: text, nothing, a date.
    if (!Number.isInteger(time) || time < MIN_TIME || time > MAX_TIME) {
      return { ok: false, reason: REASON.BAD_TIME };
    }
    const checked = checkAddress(address);
    if (!checked.ok) return checked;
    let encoded;
    try {
      encoded = encodeAddress(address);
    } catch (error) {
      return { ok: false, reason: REASON.UNREADABLE };
    }
    const start = SCHEME + "://" + action + "?v=2&t=" + String(time) + "&url=" + encoded + "&sig=";
    if (start.length + 2 * SIGNATURE_BYTES > MAX_LINK) return { ok: false, reason: REASON.LINK_TOO_LONG };
    // An address that holds the code, in any letter case, would carry it into the link.
    if (start.toUpperCase().includes(code)) return { ok: false, reason: REASON.HOLDS_CODE };
    const signature = await sign(action, time, address, code);
    if (signature === null) return { ok: false, reason: REASON.NOT_SIGNED };
    const link = start + signature;
    if (link.length > MAX_LINK || !LINK_SHAPE.test(link)) return { ok: false, reason: REASON.NOT_SIGNED };
    if (link.toUpperCase().includes(code)) return { ok: false, reason: REASON.HOLDS_CODE };
    return { ok: true, link };
  }

  const api = Object.freeze({
    REASON, MAX_LINK, MAX_ADDRESS, isValidCode, normalizeCode, encodeAddress, checkAddress, signedBytes, buildLink,
  });
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.EgmLink = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
