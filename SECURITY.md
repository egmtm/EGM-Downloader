# Security Policy

## Reporting a Vulnerability

The EGM Downloader team takes security seriously. We appreciate your efforts to responsibly disclose your findings.

**Scope:** This policy applies to the official EGM Downloader application and its official distribution channels (egerena.com and this GitHub repository). Third-party forks or unofficial distributions are not covered.

### How to Report

**Please do NOT open a public issue for security vulnerabilities.**

Instead, report security concerns through one of these methods:

#### Option 1: Email (Preferred)
Send details to: **help@egmdownloader.app**

#### Option 2: GitHub Private Vulnerability Reporting
Use GitHub's [private vulnerability reporting feature](https://github.com/egmtm/EGM-Downloader/security/advisories/new)

### What to Include

Please include the following information in your report:

- **Description** - Clear description of the vulnerability
- **Steps to Reproduce** - Detailed steps to reproduce the issue
- **Impact** - What could an attacker accomplish?
- **Affected Versions** - Which versions are vulnerable?
- **Suggested Fix** - (Optional) If you have ideas for a fix
- **Your Contact** - How we can reach you for follow-up

### Example Report

```
Subject: [SECURITY] Potential XSS vulnerability in filename display

Description:
User-supplied filenames are displayed in the UI without proper sanitization,
potentially allowing XSS attacks through malicious filenames.

Steps to Reproduce:
1. Download a file with filename: <script>alert('xss')</script>.mp4
2. Observe the filename displayed in the download list
3. Script executes in the context of the application

Impact:
An attacker could craft a malicious URL that, when downloaded, executes
arbitrary JavaScript in the application context.

Affected Versions:
v0.91 and earlier

Suggested Fix:
Sanitize filenames using DOMPurify or similar before displaying in UI.
```

## Response Timeline

- **Acknowledgment** - Within 48 hours of receiving your report
- **Initial Assessment** - Within 1 week of acknowledgment
- **Status Updates** - Every 2 weeks until resolution
- **Fix Development** - Depends on severity (critical issues prioritized)
- **Disclosure** - Coordinated with reporter after fix is released

## Security Update Process

When a security vulnerability is confirmed:

1. **Private Fix** - We develop a fix in a private branch
2. **Testing** - Thorough testing to ensure fix works and doesn't break functionality
3. **Release** - Emergency release with security patch
4. **Disclosure** - Public disclosure after users have time to update (typically 7-14 days)
5. **Credit** - Reporter credited in release notes (unless they prefer to remain anonymous)

## Supported Versions

| Version | Supported |
|---------|-----------|
| Latest  | ✅ Yes    |
| < Latest | ❌ No — please update to the latest version |

We provide security updates for the latest stable release only. Users on older versions should upgrade to the latest version available at https://egerena.com or https://github.com/egmtm/EGM-Downloader/releases.

## Security Best Practices for Users

### General Recommendations

- ✅ **Download from official sources only** - https://egerena.com or https://github.com/egmtm/EGM-Downloader
- ✅ **Keep software updated** - Turn on Advanced → Check updates on launch (Windows installs the update for you; on Mac and Linux it tells you and opens the download page)
- ✅ **Verify checksums** - When available, verify file integrity
- ✅ **Use antivirus software** - Keep your system protected
- ✅ **Review permissions** - Understand what access the application requests

### Official sites

These are the official addresses of EGM Downloader:

- **Websites:** [egerena.com](https://egerena.com), [egmdownloader.app](https://egmdownloader.app) and [egmdownloader.com](https://egmdownloader.com). The last two both lead to the EGM Downloader page on egerena.com.
- **Source code:** the GitHub repository at https://github.com/egmtm/EGM-Downloader ([repo.egmdownloader.app](https://repo.egmdownloader.app) leads there).
- **Downloads** come only from egerena.com and from the release pages of this repository, which link to egerena.com. Any other site offering EGM Downloader is not ours.

### What EGM Downloader Does NOT Do

- ❌ We never ask for passwords (except your own ZIP password if you set one)
- ❌ We never collect personal information
- ❌ We never send your download history to any server
- ❌ We never execute arbitrary code from downloaded videos
- ❌ We never read your other files

### Red Flags (Potential Scams)

If you encounter any of the following, you may have downloaded a fake or compromised version:

- 🚫 Requests for credit card information
- 🚫 Asks for admin/root password on every launch
- 🚫 Shows unexpected ads or pop-ups
- 🚫 Tries to install additional software without permission
- 🚫 Requests access to your email or social media accounts
- 🚫 Has a different icon or branding than shown on official site

**If you see any of these, DO NOT USE and report to help@egmdownloader.app**

## Known Security Considerations

### Third-Party Dependencies

EGM Downloader relies on several third-party components:

- **yt-dlp** - Download engine (updated via plugin system)
- **FFmpeg** - Media processing (updated via plugin system)
- **Deno** - JavaScript runtime used for YouTube (installed on first launch, updated via plugin system)
- **Electron** - Desktop framework (updated with app releases)

We monitor security advisories for these dependencies and release updates promptly when vulnerabilities are discovered.

### Network Activity

EGM Downloader makes network requests to:

- **Video hosting sites** - To download what you ask for. Cookies go only to the site they belong to, and only if you added them. A YouTube download can also reach other Google hosts, such as googlevideo.com and www.google.com
- **egerena.com** - To check for app updates. **Off by default:** it runs at launch only if you turn on *Check updates on launch*, or when you click *Check for app update* in the Advanced panel. It asks for one fixed file, with the user agent `EGM-Downloader` and nothing else: no version, no ID, no data about you or your downloads. Nothing is downloaded until you click *Update Now*
- **PyPI and GitHub** - Plugin updates, only when you click *Check for Updates* or *Install Updates* in the Plugins panel: the latest versions of yt-dlp, ffmpeg, Deno and the optional libraries, and their downloads (ffmpeg on macOS from ffmpeg.martin-riedl.de). If the YouTube solver that matches your yt-dlp could not be installed, yt-dlp fetches it from GitHub until the next *Install Updates*
- **Runtime downloads on the Windows portable's first run** - nodejs.org (Node.js, checked against a SHA-256 checksum built into the launcher), the npm registry and GitHub (Electron) and GitHub (its private Python, checked against a SHA-256 checksum built into the launcher). pip then installs the app's Python packages from PyPI (pypi.org and files.pythonhosted.org) into that private Python. When a newer portable needs a newer Electron, it is fetched again from the npm registry and GitHub. The Windows installer edition makes none of these downloads: like macOS and Linux it ships Electron, Python and its packages inside the app, checked at build time against the Electron lockfile, a pinned SHA-256 of the Python archive and a hashed lock of the packages
- **First launch downloads on all platforms** - Deno from GitHub on every platform. ffmpeg from GitHub on Windows and Linux, and ffmpeg and ffprobe from ffmpeg.martin-riedl.de on macOS. Each download is checked against the publisher's SHA-256 checksum
- **Video thumbnail CDNs** - The window shows previews straight from the video site, and fetches the picture for your download history the same way. Both send a plain Chrome user agent (no app name, no Electron), no Referer and no cookies. If the window can't fetch a history picture, the app fetches it itself with the user agent yt-dlp used for that download. HTTPS only, and a 500 KB cap on history pictures
- **sponsor.ajay.app** - Only when the optional SponsorBlock feature is turned on (off by default). yt-dlp looks up community submitted segment data using the first 4 characters of a hash (SHA256) of the video ID. The video ID itself is not sent, and the app makes no SponsorBlock requests of its own.

Nothing else reaches out. The window downloads no spellcheck dictionary and makes no early DNS lookups of links on screen, and the app ignores your own yt-dlp configuration and your pip settings, so neither can add a proxy or change what is sent. The app's window follows your system's proxy settings. On Windows, with automatic proxy detection turned on, that includes looking up a computer named "wpad" on your local network.

All network activity is related to core functionality. We do not send telemetry or analytics.

#### Thumbnail Fetching — Design Decision

Thumbnail URLs come from yt-dlp metadata and point to arbitrary content delivery networks (YouTube, Vimeo, SoundCloud, etc.) — no fixed allowlist is feasible because the set of video platforms is open-ended. We deliberately allow these unrestricted hosts, with the following safeguards:

- **HTTPS only**: `http://`, `file://`, `ftp://`, and other schemes are rejected at the fetch boundary
- **No internal addresses**: every address, the first and each redirect's, is checked before it is requested, and private, loopback, link local and other internal ranges are refused
- **Nothing identifying**: the window's fetch sends a plain Chrome user agent, no Referer and no cookies, from a session of its own kept in memory; the app's fallback fetch sends only the user agent yt-dlp used
- **Size cap**: 500 KB hard limit on any thumbnail download (prevents abuse via large files)
- **Storage safety**: filenames are derived from `uuid.uuid4()` with whitelist-selected extensions (`.jpg`/`.png`/`.webp`); no path-traversal is possible at write time
- **Serve-side validation**: the `/api/thumbnail/<filename>` endpoint enforces a strict regex (`[a-f0-9\-]{1,64}\.(jpg|png|webp)`) and serves only files that exist in the thumbnails directory

This is the same threat-model decision other download-manager apps make (e.g., Downie) when handling arbitrary video sources.

### Signed Update Feeds

The app learns about new versions from a release feed on egerena.com. Each feed carries two signatures:
- **Ed25519**, the signature the app has checked until now;
- **ML-DSA-87**, a post quantum signature (NIST FIPS 204), added in v1.5.7.0. Each feed's ML-DSA-87 signature is bound to its own platform, so from v1.5.7.0 a feed for one platform is refused by another.

From v1.5.7.0 the installed app (Windows, macOS, Linux) checks both and refuses the feed if either fails. Versions from v0.99.12 to v1.5.6.x check Ed25519 only, which still passes, so they keep updating normally. The Windows portable does not check a feed: it shows no update notice, and each new version is downloaded from the site.

**Checking them yourself.** The feeds are public: `egm-version.json` (Windows), `egm-portable-version.json`, `egmac-update.json` and `egmlinux-update.json` under https://egerena.com/apps/. Each signature is base64 in its own field. Both cover the feed's JSON as Python writes it with `json.dumps(feed, sort_keys=True, separators=(',', ':'))`, encoded as UTF-8:
- `signature` (Ed25519) covers the feed without the `signature` field. The public key is `_MANIFEST_PUBLIC_KEY_PEM` in `app.py`.
- `signature_mldsa87` (ML-DSA-87) covers the feed without any top level field whose name starts with `signature`, with the feed's label as the context: `egm-feed:windows`, `egm-feed:portable`, `egm-feed:mac` or `egm-feed:linux`. The public key is `keys/egm_manifest_mldsa87_public.pem`.

The app's own checks are `_verify_manifest` and `_verify_manifest_mldsa87` in `app.py`, `mac/app.py` and `linux/app.py`. Python's `cryptography` 48.0.0 or newer can check both.

From v1.5.7.0, on Windows, macOS and Linux, the update link only opens pages on egerena.com; any other link opens the download page instead.

This covers the update check. The downloads themselves keep their platform signatures (Windows code signing, Apple notarization) and their SHA256 in the README. If an update fails to verify, do not work around it: download the app again from https://egerena.com and report it as described above.

### Links from the Browser Extension

The installed app on Windows, macOS and Linux (`.deb` and `.rpm`) opens links that start with `egmdownloader://`. The browser extension *Send to EGM Downloader* makes them. The Windows portable and the AppImage take no links.

Any website can open a link of this type, so the app treats each one as a stranger's until it has checked it:

- **Signed with your pairing code.** The app makes the code, 128 random bits, when you ask for it, and you paste it into the extension once. Each link carries an HMAC-SHA256 signature over the action, the time and the address. The code itself is never in a link
- **Good for five minutes, and taken once** while the app stays open
- **At most 20 a minute** are taken
- **Nothing more than this:** a link puts an address in the links box and, if you chose *Send and Fetch Info*, presses *Fetch Info*. It cannot start a download, change a setting, choose a folder or name a file

A link that fails the check puts nothing in the app. What any website can still cause, once you allow your browser's question, is that the app starts if it was closed (on Windows and Linux it closes again by itself), and that a short notice shows, at most once a minute, if you have made a code. A website may also be able to tell that this link type is registered on your computer.

The app keeps the code in a small file of its own, `browser-link-code`, in its profile folder, readable only by your user on macOS and Linux. It is not in the settings and not in an export. *New code* replaces it, and links signed with the old one stop working at once. The extension keeps the code in its own storage in that browser, and it is not synced. Other programs that run as you can read both, as they can read your other files.

### Cookies

Cookies you add under *Site Cookies* are saved as `cookies.txt` in the app's data folder, in plain text like any cookies.txt:

- **Windows:** the install folder (`%LOCALAPPDATA%\EGM Downloader` by default), or the `data` folder of the portable copy
- **macOS:** `~/Library/Application Support/EGM Downloader`, readable only by your user
- **Linux:** `~/.local/share/egm-downloader`, readable only by your user

yt-dlp sends each cookie only to the site it belongs to, and the app never sends them anywhere else. Use *Unload* when you no longer need them.

### File System Access

The application:

- ✅ Reads/writes to the download directory you specify
- ✅ Reads/writes its own data folder: settings, history, thumbnails, logs and the cookies you add
- ✅ Reads/writes temporary files during processing
- ✅ Reads a file only when you pick it yourself (cookies, an imported history or settings)

It does NOT:

- ❌ Read your other files
- ❌ Modify system files
- ❌ Install drivers or kernel modules
- ❌ Access webcam, microphone, or location

## Vulnerability Disclosure Policy

We follow **coordinated disclosure** (also known as responsible disclosure):

1. Reporter privately notifies us
2. We confirm and develop a fix
3. We release the fix
4. We publicly disclose the vulnerability after users have time to update
5. We credit the reporter (unless they prefer anonymity)

We ask that reporters:

- Give us reasonable time to fix the issue before public disclosure (typically 90 days)
- Do not exploit the vulnerability beyond what's needed to demonstrate it
- Do not access or modify other users' data
- Act in good faith

## Bug Bounty Program

We currently **do not** have a formal bug bounty program. However:

- We deeply appreciate security researchers' efforts
- We credit reporters in release notes and CREDITS.md
- We may offer rewards on a case-by-case basis for critical vulnerabilities

## Security Acknowledgments

We'd like to thank the following individuals for responsibly disclosing security issues:

**[kta1kri](https://github.com/kta1kri)** (November 2026): reported a stored cross site scripting issue in version 1.5.2.1, where the thumbnail of an imported history entry was shown in the page without escaping. Our own independent security review had already found the same issue and the fix was in place, and the report was valid and independently confirmed it. Fixed in version 1.5.2.2: imported history entries are checked when they are imported, and the thumbnail is encoded when it is shown. Thank you!

**[Ibnu76](https://github.com/Ibnu76)** (November 2026): reported the same stored cross site scripting issue in version 1.5.2.1, where the thumbnail of an imported history entry was shown in the page without escaping. Our own independent security review had already found it and the fix was in place, and the report was valid and independently confirmed it. Fixed in version 1.5.2.2: imported history entries are checked when they are imported, and the thumbnail is encoded when it is shown. Thank you!

---

## Platform Security Posture

EGM Downloader runs on Windows, macOS, and Linux. Each platform has slightly different security characteristics worth knowing about.

### Windows + macOS — Full sandbox

The Electron renderer process runs in an OS-level sandbox. If a renderer process is compromised (e.g., via a Chromium vulnerability), the sandbox prevents the compromised process from reading arbitrary files, writing arbitrary files, or making arbitrary network connections.

### Linux AppImage — Limited sandbox

The `.deb` and `.rpm` packages run the app's interface in Chromium's sandbox, as the Windows and macOS builds do. The AppImage keeps it off. AppImage cannot set SUID on the `chrome-sandbox` helper binary, so for the AppImage the OS-level sandbox layer is disabled (`--no-sandbox` flag is set at startup, and only inside a real AppImage). Other security layers remain active:

- Context isolation is on, and the window has no Node integration
- Navigation handlers prevent in-window navigation to external URLs
- Content-Security-Policy enforced via Electron session
- Token authentication on all API calls
- Checksum verification on all downloaded binaries

If the sandbox cannot start on a system, the window of a `.deb` or `.rpm` install does not open. `egm-downloader --no-sandbox` starts it without the sandbox (see `linux/INSTRUCTIONS.txt`). That turns this layer off, as in the AppImage, so a compromised renderer process is no longer held back by the OS. The other layers above stay active.

---

## Legal & Responsible Use

EGM Downloader is a tool designed for lawful purposes. Users are responsible for ensuring their use complies with copyright laws, platform terms of service, and applicable regulations.

**For complete information on legal and responsible use, please see the [Legal & Responsible Use](README.md#%EF%B8%8F-legal--responsible-use) section in the README.**

---

## Contact

For any security concerns or questions about this policy:

**Email:** help@egmdownloader.app  
**GitHub:** [@egmtm](https://github.com/egmtm)

---

**Thank you for helping keep EGM Downloader and its users safe!** 🔒
