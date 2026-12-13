<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/images/banner-dark.png">
    <source media="(prefers-color-scheme: light)" srcset=".github/images/banner-light.png">
    <img src=".github/images/banner-light.png" alt="EGM Downloader: a downloader with a wardrobe. Free, open source, no account. Windows, macOS and Linux. egmdownloader.app">
  </picture>
  
  <p>
    <img src="https://img.shields.io/badge/dynamic/json?url=https://egerena.com/version.json&query=version&label=version&style=flat-square&color=0078b0" alt="Version"/>
    <img src="https://img.shields.io/badge/Electron-46.0.0--beta.3-47848F?logo=electron&logoColor=white" alt="Electron"/>
    <img src="https://github.com/egmtm/EGM-Downloader/workflows/Validate%20Version%20Sync/badge.svg" alt="Version Sync"/>
    <img src="https://github.com/egmtm/EGM-Downloader/workflows/Lint%20Python/badge.svg" alt="Python Lint"/>
    <img src="https://github.com/egmtm/EGM-Downloader/workflows/Lint%20JavaScript/badge.svg" alt="JavaScript Lint"/>
    <img src="https://github.com/egmtm/EGM-Downloader/workflows/Tests/badge.svg" alt="Tests"/>
  </p>
  <p>
    <img src="https://img.shields.io/badge/Windows-10%2F11-0078D6?logo=windows&logoColor=white" alt="Windows"/>
    <img src="https://img.shields.io/badge/Windows-Code_Signed-0078D6?logo=windows&logoColor=white" alt="Windows Code Signed"/>
    <img src="https://img.shields.io/badge/macOS-Ventura+-000000?logo=apple&logoColor=white" alt="macOS"/>
    <img src="https://img.shields.io/badge/macOS-Notarized-000000?logo=apple&logoColor=white" alt="macOS Notarized"/>
    <img src="https://img.shields.io/badge/Linux-AppImage%2C_.deb%2C_.rpm-FCC624?logo=linux&logoColor=black" alt="Linux"/>
    <a href="https://www.gnu.org/licenses/agpl-3.0"><img src="https://img.shields.io/badge/License-AGPL_3.0-blue.svg" alt="License"/></a>
  </p>
  <p>
    <a href="https://x.com/EGMDownloader"><img src="https://img.shields.io/badge/follow-%40EGMDownloader-000000?logo=x&logoColor=white" alt="Follow on X"/></a>
    <a href="https://www.instagram.com/egmdownloader"><img src="https://img.shields.io/badge/follow-%40EGMDownloader-E4405F?logo=instagram&logoColor=white" alt="Follow on Instagram"/></a>
  </p>

  <p><strong>A powerful, multi-platform video and audio downloader for 1000+ websites.</strong></p>
  
  <p>Download videos or extract audio from YouTube, TikTok, Instagram, Twitter, Facebook, and hundreds of other platforms with a beautiful, easy-to-use interface.</p>
  <p><em>Powered by yt-dlp · runs locally · no cloud · no tracking · no accounts</em></p>
</div>

---

<p align="center">
  <a href="#-download">⬇ Downloads</a> ·
  <a href="#screenshots">📸 Screenshots</a> ·
  <a href="#system-requirements">📋 Requirements</a> ·
  <a href="https://egmdownloader.app">🌐 Website</a> ·
  <a href="https://videos.egmdownloader.app">🎬 Videos</a> ·
  <a href="https://x.com/EGMDownloader">𝕏 @EGMDownloader</a> ·
  <a href="https://www.instagram.com/egmdownloader">📷 @EGMDownloader</a>
</p>

## ✨ Features

- 🌐 **1000+ Supported Sites** - Download from YouTube, TikTok, Instagram, Twitter, Vimeo, and more
- 🔒 **Privacy First** - Runs entirely on your machine. No account required, no cloud processing, no analytics, and no usage tracking. Site cookies are handled locally and never pass through our servers.
- 🖥️ **Cross-Platform** - Native apps for Windows, macOS, and Linux
- 🎬 **Video & Audio Downloads** - MP4, MKV, MP4 H.264 (max compatibility), or MP4 H.265 video up to 8K; MP3 (up to 320 kbps), M4A, OPUS, or FLAC audio
- 🔴 **Live Stream Recording** - Live streams show a LIVE tag with recording time and size. Pause and Resume leave the paused time out and join the pieces into one file. "Stop and save" keeps what was captured, and a recording that fails partway is saved instead of lost. Quitting during a recording asks whether to save it, discard it, or keep the app open. If the stream drops, it reconnects on its own (up to 5 times in a row) and joins the pieces into one file, with a notice when a few seconds may be missing or repeated.
- 📡 **Subscriptions** - Save channels and playlists, auto-fetch new videos, and download with per-channel settings and a live download queue
- 🎨 **500 Themes + Theme Creator** - 470 permanent themes across 32 categories plus 30 seasonal ones that rotate through the year, so you may see fewer than 500 out of season. Build your own with 10 live-preview color pickers, export as `.json`, save to your library, and favorite it alongside the built-in themes.
- 🔄 **Updates** - Built-in update checker that only trusts a release feed signed twice, with Ed25519 and the post quantum ML-DSA-87, and checks both (on Windows the app also downloads the update and checks its SHA256 before installing; on Mac and Linux it opens the download page), plus in app updates for yt-dlp, ffmpeg, and optional libraries without reinstalling

<details>
<summary><b>More features</b> (16, click to open)</summary>

- 🌈 **HDR Downloads** - Videos with HDR10, HDR10+, HLG, or Dolby Vision show as a separate option per resolution; saves as MKV to preserve HDR data untouched
- 📋 **Playlist Support** - Download entire playlists with one click
- ➕ **Add While Downloading** - Paste more links while downloads are running. New videos join the list and the current run, Clear keeps the downloads in progress, and one progress bar with Cancel All covers everything.
- 🚫 **SponsorBlock** - Optionally cut sponsor reads, self promotion, intros and outros out of downloaded YouTube videos, using the community [SponsorBlock](https://sponsor.ajay.app/) database. Off by default; choose categories globally or per subscription.
- 🔤 **Subtitles & Metadata** - Embed subtitles and rich metadata (thumbnail, chapters, title/artist/date) directly into video files
- ⚡ **GPU-Accelerated Conversion** - Video conversion and Upscale use your GPU when available, cutting CPU load and heat; falls back to software encoding automatically
- 📐 **Upscale to Quality** - Opt-in upscaling proportionally scales videos smaller than your chosen quality preset after download; off by default, adds pixels not detail
- 🌍 **10 Languages** - English, Arabic, German, Spanish, French, Italian, Japanese, Dutch, Portuguese, and Russian — auto-detected from your system, changeable anytime from the footer
- ↔️ **Native Right to Left** - Arabic reads right to left with the whole layout mirrored: panels, menus, progress bars, buttons and windows. Web addresses and file paths stay left to right.
- 🖱️ **Drag & Drop + Keyboard Shortcuts** - Drop URLs directly into the app; Ctrl+V / ⌘V fetches, Ctrl+Enter / ⌘Return fetches the links in the box, Esc clears
- 📜 **Download History** - Your last 500 downloads, with search, filter, and re-download capability
- 💼 **Settings Export / Import** - Back up and restore your settings and subscriptions, including each subscription's own folder, format, quality, auto fetch and SponsorBlock settings
- 💼 **Windows Portable** - Run from any folder or USB drive, no installer and no registry. Downloads its own private Python on first run.
- 📋 **Diagnostics** - Live log viewer in the footer and the Subscriptions window, with optional raw yt-dlp output and export to file for troubleshooting. The footer can be hidden with a switch in Advanced.
- 🧹 **Smart Cleanup** - Automatic removal of temporary files and failed downloads
- ⏱️ **Quit When Done** - Close the app automatically once every download has finished, from the main window or the Subscriptions queue. A 30 second countdown appears in the middle of the window and stops with Cancel or Esc. It won't close if a download failed or was cancelled.

</details>

---

<a id="screenshots"></a>

## 🖼️ Screenshots

> 📸 *Screenshots of v1.5.7.0, BACK HOME. The UI is identical across Windows, macOS, and Linux.*

<table>
  <tr>
    <td align="center" width="33%">
      <a href="screenshots/01-splash-screen.png"><img src="screenshots/01-splash-screen.png" width="260" alt="Splash Screen"/></a>
      <br/><sub><b>Splash Screen</b></sub>
    </td>
    <td align="center" width="33%">
      <a href="screenshots/02-main-ui.png"><img src="screenshots/02-main-ui.png" width="260" alt="Main UI, Yellow Family theme"/></a>
      <br/><sub><b>Main UI</b> (Yellow Family theme)</sub>
    </td>
    <td align="center" width="33%">
      <a href="screenshots/03-advanced-panel.png"><img src="screenshots/03-advanced-panel.png" width="260" alt="Advanced Panel, Hurricane theme"/></a>
      <br/><sub><b>Advanced Panel</b> (Hurricane theme)</sub>
    </td>
  </tr>
</table>

<details>
<summary><b>More screenshots</b> (8, click to open)</summary>

<table>
  <tr>
    <td align="center" width="50%">
      <a href="screenshots/08-live-streams.png"><img src="screenshots/08-live-streams.png" width="271" alt="Live streams recording and a download running, Rage theme"/></a>
      <br/><sub><b>Live Streams</b> (Rage theme)</sub>
    </td>
    <td align="center" width="50%">
      <a href="screenshots/09-live-reconnecting.png"><img src="screenshots/09-live-reconnecting.png" width="371" alt="A live stream reconnecting, El Morro theme"/></a>
      <br/><sub><b>Live Stream Reconnecting</b> (El Morro theme)</sub>
    </td>
  </tr>
</table>

<table>
  <tr>
    <td align="center" width="50%">
      <a href="screenshots/10-quit-when-done.png"><img src="screenshots/10-quit-when-done.png" width="308" alt="Quit when done countdown, Peach theme"/></a>
      <br/><sub><b>Quit When Done</b> (Peach theme)</sub>
    </td>
    <td align="center" width="50%">
      <a href="screenshots/06-advanced-plugins.png"><img src="screenshots/06-advanced-plugins.png" width="308" alt="Advanced Panel with the plugins list, Espresso theme"/></a>
      <br/><sub><b>Advanced Panel, Plugins</b> (Espresso theme)</sub>
    </td>
  </tr>
</table>

<table>
  <tr>
    <td align="center" width="50%">
      <a href="screenshots/04-all-themes.png"><img src="screenshots/04-all-themes.png" width="459" alt="All Themes, Jump City theme"/></a>
      <br/><sub><b>All Themes</b> (Jump City theme)</sub>
    </td>
    <td align="center" width="50%">
      <a href="screenshots/11-theme-creator.png"><img src="screenshots/11-theme-creator.png" width="320" alt="Theme Creator with a custom theme, Pine Lilac"/></a>
      <br/><sub><b>Theme Creator</b> (custom Pine Lilac theme)</sub>
    </td>
  </tr>
</table>

<table>
  <tr>
    <td align="center" width="50%">
      <a href="screenshots/05-subscriptions.png"><img src="screenshots/05-subscriptions.png" width="444" alt="Subscriptions, Studio Midnight theme"/></a>
      <br/><sub><b>Subscriptions</b> (Studio Midnight theme)</sub>
    </td>
    <td align="center" width="50%">
      <a href="screenshots/07-download-history.png"><img src="screenshots/07-download-history.png" width="334" alt="Download History, Overcast theme"/></a>
      <br/><sub><b>Download History</b> (Overcast theme)</sub>
    </td>
  </tr>
</table>

</details>

## 📥 Download

| Platform | File | Size | Platform page |
|---|---|---|---|
| Windows | [EGMd.zip](https://egerena.com/apps/EGMd.zip) | 122 MB | [windows.egmdownloader.app](https://windows.egmdownloader.app) |
| Windows Portable | [EGMd-portable.zip](https://egerena.com/apps/EGMd-portable.zip) | 731 KB | [windows.egmdownloader.app](https://windows.egmdownloader.app) |
| macOS | [EGMdM.zip](https://egerena.com/apps/EGMdM.zip) | 145 MB | [mac.egmdownloader.app](https://mac.egmdownloader.app) |
| Linux AppImage | [EGMdL.zip](https://egerena.com/apps/EGMdL.zip) | 172 MB | [linux.egmdownloader.app](https://linux.egmdownloader.app) |
| Linux .deb | [EGMdL.deb](https://egerena.com/apps/EGMdL.deb) | 138 MB | [linux.egmdownloader.app](https://linux.egmdownloader.app) |
| Linux .rpm | [EGMdL.rpm](https://egerena.com/apps/EGMdL.rpm) | 123 MB | [linux.egmdownloader.app](https://linux.egmdownloader.app) |

### Windows
🔗 **Platform page:** [windows.egmdownloader.app](https://windows.egmdownloader.app)  
**Latest:** v1.5.7.0  
**Download:** [EGMd.zip](https://egerena.com/apps/EGMd.zip) (122 MB · ~800 MB after install)  
**SHA256:** `6dcaef44d1e862ce66b9478513413f7beddf7c1deffd29912895c7352a433254`  
**Install:** Extract `EGMd.zip`, run `egm-setup.exe` and follow the installer. Then paste a video URL, fetch the info, and click Download.  
**Requirements:** Windows 10/11 (64-bit), on an Intel or AMD processor. Windows 11 on ARM also works through Windows' own x64 emulation, but it is not officially supported. Nothing else: Electron and Python come with the installer  
**Code Signed:** Installer is signed with an IV code signing certificate. SmartScreen may show a warning on first run until the certificate builds reputation.  
**Auto-Update:** ✅ Built-in update checker with SHA256 verification

### Windows Portable
**Latest:** v1.5.7.0  
**Download:** [EGMd-portable.zip](https://egerena.com/apps/EGMd-portable.zip) (731 KB · ~1 GB after first run)  
**SHA256:** `ac535d7c5ff02008bdcb0ae9d035f85a4909c76c4ac1476e742a634eef9a6d50`  
**Install:** Extract `EGMd-portable.zip` and run `EGM Downloader.exe`. Settings and data stay in the same folder, so you can take it anywhere.  
**Requirements:** Windows 10/11 (64-bit) · **Python 3.10+** — install from [python.org](https://www.python.org/downloads/) and tick “Add Python to PATH”  
**No installer, no registry** — runs from any folder or USB drive (system Python 3.10+ is used only to bootstrap; the app then downloads a private Python and runs on that. Node, Electron, ffmpeg & Deno are fetched on first run, and a newer Electron after an app update that needs one)  
**Code Signed:** Portable is signed with an IV code signing certificate. SmartScreen may show a warning on first run until the certificate builds reputation.  
**Auto-Update:** ❌ Manual — check the [releases page](https://github.com/egmtm/EGM-Downloader/releases)

### macOS
🔗 **Platform page:** [mac.egmdownloader.app](https://mac.egmdownloader.app)  
**Latest:** v1.5.7.0  
**Download:** [EGMdM.zip](https://egerena.com/apps/EGMdM.zip) (145 MB · ~300 MB after install)  
**SHA256:** `5a5ef8c8b46dca4c24f590a5fed21ee0ee8b96942c9dd17b5b97cc4caea6da57`  
**Install:** Extract `EGMdM.zip`, open the `.dmg`, drag "EGM Downloader" to Applications, and launch it.  
**Requirements:** macOS 13.0 (Ventura) or later · Apple Silicon (M1–M5) only  
**Signed & Notarized:** This build is Apple notarized — runs without Gatekeeper warnings  
**Auto-Update:** Built-in update checker (signed release feed); it opens the download page and you install the new version yourself

### Linux
🔗 **Platform page:** [linux.egmdownloader.app](https://linux.egmdownloader.app)  
**Latest:** v1.5.7.0  
**Download:** [EGMdL.zip](https://egerena.com/apps/EGMdL.zip) (172 MB · ~300 MB after install)  
**SHA256:** `359606c4fb28872504ddc0089678cd22bbba031515640fb3fea7a556efbcc129`  
**Install:** Extract `EGMdL.zip`, make it executable with `chmod +x "EGM Downloader.AppImage"`, then double-click to launch (or run it from a terminal).  
**Download (.deb):** [EGMdL.deb](https://egerena.com/apps/EGMdL.deb) (138 MB)  
**SHA256 (.deb):** `6dd4722ed43e401ab35aacc289b803c85b54574210b39cc90a912058d53bb21e`  
**Install (.deb):** `sudo apt install ./EGMdL.deb`, then open "EGM Downloader" from the applications menu.  
**Download (.rpm):** [EGMdL.rpm](https://egerena.com/apps/EGMdL.rpm) (123 MB)  
**SHA256 (.rpm):** `c14a422b3a87ae4a4a5d48246d691dde50276bededb162b399118c2008249fd3`  
**Install (.rpm):** `sudo dnf install ./EGMdL.rpm` on Fedora or `sudo zypper install --allow-unsigned-rpm ./EGMdL.rpm` on openSUSE, then open "EGM Downloader" from the applications menu.  
**Format:** AppImage (Universal), .deb (Debian, Ubuntu and distributions built on them) and .rpm (tested on Fedora 45, openSUSE Tumbleweed and openSUSE Leap 16.1)  
**Not signed:** The .deb and .rpm are not signed, so your system may warn that the package comes from a third party. Check the file against its SHA256 before installing.  
**Supported Distros:** Ubuntu 20.04+, Mint 20+, Pop!_OS, Fedora 39+, Arch, and more  
**Auto-Update:** Built-in update checker (signed release feed); it opens the download page, and you replace the AppImage or install the new package yourself, or check the [releases page](https://github.com/egmtm/EGM-Downloader/releases)

**First launch:** The Windows installer, macOS and Linux bundle Electron and Python inside the package, which is why their file sizes are larger, and download ffmpeg in the background on first launch. The Windows portable downloads its runtime components (Node.js, Electron, a private Python, ffmpeg) into its own folder on first launch. Electron alone is about 250 MB, so its first launch download is several hundred MB. When a newer portable needs a newer Electron, the new one is downloaded next to the current one and only switched in once it works. If the download fails or you are offline, a point update keeps the current Electron and tries again at the next launch. On all platforms the app also downloads Deno (a JavaScript runtime that improves YouTube quality) in the background.

### What's inside each download

<details>
<summary><b>Files in each download</b> (6, click to open)</summary>

| Download | Contents | Start with |
|---|---|---|
| `EGMd.zip` (Windows installer) | `egm-setup.exe`, `instructions.txt`, `LICENSE` | `egm-setup.exe` |
| `EGMd-portable.zip` (Windows portable) | `EGM Downloader.exe`, `instructions.txt`, `LICENSE`, `patchnotes.txt`, the `languages` folder, and the app's own files (`app.py`, `launch.py`, `.portable`, and the `electron`, `static` and `templates` folders), which are hidden after the first run to keep the folder tidy | `EGM Downloader.exe` |
| `EGMdM.zip` (macOS) | `EGM Downloader.dmg`, `INSTRUCTIONS.txt`, `LICENSE` | `EGM Downloader.dmg` |
| `EGMdL.zip` (Linux) | `EGM Downloader.AppImage`, `INSTRUCTIONS.txt`, `LICENSE` | `EGM Downloader.AppImage` |
| `EGMdL.deb` (Linux, Debian and Ubuntu) | the package itself, not zipped | `sudo apt install ./EGMdL.deb` |
| `EGMdL.rpm` (Linux, Fedora and openSUSE) | the package itself, not zipped | `sudo dnf install ./EGMdL.rpm` |

</details>

Every download comes from egerena.com. The GitHub release pages carry the notes and link there. Check your download against the SHA256 listed above.

**Signed updates:** The release feeds the app reads carry two signatures, Ed25519 and ML-DSA-87 (post quantum, NIST FIPS 204). From v1.5.7.0 the app checks both and refuses an update if either fails; versions from v0.99.12 to v1.5.6.x check Ed25519 only and keep updating as usual. The Windows portable does not check for updates: download each new version from the platform page. If an update ever fails to verify, download the app again from egerena.com and check it against the SHA256 above. The ML-DSA-87 public key is `keys/egm_manifest_mldsa87_public.pem` in this repository, SHA256 `b8403d0de30e6be5b267a0331b8e0b85a125b4cd747b7ccf6b75641186af6a8f`.

---

<a id="system-requirements"></a>

### ⚙️ System Requirements

**Windows:** Windows 10/11 (64-bit), on an Intel or AMD processor (Windows 11 on ARM also works through Windows' own x64 emulation, but it is not officially supported) · ~1 GB disk space · Internet on first launch

**macOS:** macOS 13.0+ (Ventura) · Apple Silicon (M1–M5) · ~300 MB disk space · Internet on first launch (ffmpeg and Deno download)

**Linux:** 64-bit distribution · ~300 MB disk space · FUSE support (AppImage only) · Internet on first launch (ffmpeg and Deno download)
Supported: Ubuntu 20.04/22.04/24.04/26.04, Mint 20/21/22, Pop!_OS 22.04, Zorin 16/17, elementary 7, Debian 11/12, KDE Neon, Fedora 39/40/41, openSUSE Leap 15.5/Tumbleweed, Rocky/AlmaLinux 9, Arch, Manjaro, EndeavourOS
> The AppImage on Ubuntu 22.04+ may require `libfuse2`: `sudo apt install libfuse2`. The .deb and .rpm need no FUSE.

---

## 💡 Usage

1. **Paste URL** - Copy any video URL and paste it into the app, then click "Fetch". You can also use "Paste & Fetch" to paste and fetch in one step.
2. **Select Format** - Choose video (MP4, MP4 H.264, MP4 H.265, or MKV) or audio (MP3, M4A, OPUS, or FLAC). MP4 H.264 is the default — maximum compatibility everywhere.
3. **Select Quality** - Choose resolution (up to 8K) or audio bitrate
4. **Edit Filename** (Optional) - Click the filename to customize it
5. **Download** - Click the download button and wait for completion
6. **Open Folder** - Click "Open Folder" to view your downloaded files

### Advanced Features

- **Playlists:** Paste a playlist URL, choose "Download All" (or pick specific videos), then a resolution. "Download All Audio" does the same with your preferred bitrate. Items are processed in sequence.
- **Batch downloads:** Queue multiple URLs, set format and quality for each, start them together, and cancel any individual download anytime.
- **Plugin updates:** "Update Plugins" in the Advanced panel updates yt-dlp and ffmpeg.
- **Cookies / login-required content:** For premium or age-restricted content, import cookies from Chrome, Edge, Brave, or Firefox in the app. They stay on your machine and are never transmitted.
- **Subscriptions:** Follow YouTube channels and playlists and fetch new videos automatically, with one download queue across all channels.
- **Theme Creator:** Press Ctrl+K anywhere in the app.

---

## 🗺️ Roadmap

### Next: v1.6 · [redacted]

- 🔒 [redacted]
- 🎨 100 new themes
- ⚡ Electron 46
- More to be announced

*Plans can change. This list is updated as things are locked in.*

---

## 📖 The Origin Story

EGM Downloader started with [ReClip](https://github.com/averygan/reclip) by [@averygan](https://github.com/averygan), which showed what's possible with yt-dlp and a clean web interface. ReClip is a web app you host yourself, which suits developers, but I wanted something friends and family could use without a terminal. Setting up Python, yt-dlp, ffmpeg and Flask isn't everyone's cup of tea.

So I asked: what if you could just download an app and go? No terminal, no command line setup. That's EGM Downloader: native desktop apps for Windows, macOS, and Linux that need zero technical knowledge.

**What changed since ReClip**

ReClip is the starting point, and it is intentionally small. Here is what this project added on top, using details you can check in both repos. Last checked December 12, 2026.

<details>
<summary><b>Side by side: ReClip and EGM Downloader</b> (click to open)</summary>

| | [ReClip](https://github.com/averygan/reclip), where it started | EGM Downloader today |
|---|---|---|
| **Setup** | Install yt-dlp and ffmpeg, clone the repo and run `./reclip.sh`, or build the Docker image ([Quick Start](https://github.com/averygan/reclip#quick-start)) | Download the installer, portable zip, DMG, AppImage, .deb or .rpm and open or install it. The Windows installer, macOS and Linux bundle Electron and Python and fetch ffmpeg and Deno on first launch; the Windows portable zip needs Python 3.10+ for its first launch |
| **How you use it** | A local web server you start yourself, then open `localhost:8899` in a browser ([Quick Start](https://github.com/averygan/reclip#quick-start)) | A native desktop app window, nothing to start |
| **Platforms** | Install commands for Homebrew or apt, or a Docker image ([Quick Start](https://github.com/averygan/reclip#quick-start)) | Windows 10/11, macOS 13+ (Apple Silicon), Linux AppImage, .deb and .rpm |
| **Formats and quality** | MP4 video or MP3 audio, resolution picker ([Features](https://github.com/averygan/reclip#features)) | MP4, MKV, H.264 MP4 or H.265 MP4 video; MP3, M4A, OPUS or FLAC audio; up to 8K, HDR kept as MKV |
| **Login required content** | Not built in ([source](https://github.com/averygan/reclip/blob/main/app.py)) | Import cookies from Chrome, Edge, Brave or Firefox, kept on your machine |
| **Subtitles and metadata** | Not built in ([source](https://github.com/averygan/reclip/blob/main/app.py)) | Embed subtitles, thumbnail, chapters and metadata |
| **Beyond single downloads** | Bulk paste of URLs, files saved to a downloads folder ([Features](https://github.com/averygan/reclip#features)) | Subscriptions with a live download queue, searchable history, GPU conversion, 10 languages, 500 themes (30 seasonal) |
| **Staying current** | `reclip.sh` updates yt-dlp on every start ([script](https://github.com/averygan/reclip/blob/main/reclip.sh)) | In app updates for yt-dlp and ffmpeg, plus an app update checker |

</details>

ReClip stays deliberately small: a [single Python file backend](https://github.com/averygan/reclip#features), [two dependencies](https://github.com/averygan/reclip#stack) and an [MIT license](https://github.com/averygan/reclip/blob/main/LICENSE). EGM Downloader trades that simplicity for more features and a bigger download (145 MB on macOS, 172 MB on Linux).

Big thanks to [@averygan](https://github.com/averygan) for ReClip, you sparked the idea that became this project. 🙏 This is my first major project, and I'm excited to keep learning and building tools that make technology accessible to everyone. 🚀

---

## 🤖 AI Disclosure

EGM Downloader is AI assisted, but it's organized and directed by me: I plan it, decide what goes in and approve every release. The full source is open for anyone to inspect.

---

## ⚖️ Legal & Responsible Use

EGM Downloader is a tool for downloading video content from the internet. While the software itself is legal, **you are responsible for how you use it.**

### Legitimate Uses

This tool is designed for lawful purposes, including:
- Downloading your own content
- Downloading Creative Commons or public domain content
- Fair use purposes (education, research, criticism, commentary)
- Archiving content you have permission to download
- Backing up content you own or have rights to
- Offline viewing in jurisdictions where personal downloading is legal

### Your Responsibilities

When using this tool, you must:
- **Respect copyright laws** - Only download content you have the right to download
- **Follow Terms of Service** - Many platforms prohibit downloading; check their policies
- **Obtain permission** - When required by law or platform rules
- **Use responsibly** - Do not redistribute, sell, or commercially exploit downloaded content without proper rights

### Disclaimer

**This tool is provided "as-is" for personal, lawful use only.**

The developers:
- Do not encourage or condone copyright infringement
- Are not responsible for how users choose to use this software
- Do not provide legal advice regarding what you can or cannot download
- Assume no liability for user actions or violations of third-party terms

**You are solely responsible for ensuring your use complies with applicable laws, regulations, and terms of service.**

If you're unsure whether your use case is legal, consult a legal professional in your jurisdiction.

---

## 🛠️ For Developers

See [CONTRIBUTING.md](CONTRIBUTING.md) for the project structure, complete build guide, version management workflow, and CI details.

---

## 🏗️ Built With

EGM Downloader is powered by incredible open source projects:

- **[yt-dlp](https://github.com/yt-dlp/yt-dlp)** - Download engine (1000+ sites)
- **[bgutil-ytdlp-pot-provider](https://github.com/Brainicism/bgutil-ytdlp-pot-provider)** - YouTube PO Token generation (proof-of-origin)
- **[yt-dlp/ejs](https://github.com/yt-dlp/ejs)** - EJS remote components for YouTube signature solving
- **[curl_cffi](https://github.com/lexiforest/curl_cffi)** - Browser TLS impersonation for yt-dlp — enables downloads from sites that fingerprint HTTP clients
- **[Flask](https://flask.palletsprojects.com/)** - Web framework
- **[Electron](https://www.electronjs.org/)** - Cross-platform desktop wrapper
- **[FFmpeg](https://ffmpeg.org/)** - Video/audio processing
- **[Deno](https://deno.com/)** - JavaScript runtime for YouTube tokens
- **[mutagen](https://mutagen.readthedocs.io/)** - Audio metadata tagging (thumbnail, chapters, title/artist/date)

See [CREDITS.md](CREDITS.md) for complete acknowledgments and licenses.

---

## 📜 License

This project is licensed under the **GNU Affero General Public License v3.0 (AGPL-3.0)** — see the [LICENSE](LICENSE) file for details.

Copyright (c) 2024-2026 EGM

This program is free software: you can redistribute it and/or modify it under the terms of the GNU Affero General Public License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version.

This program is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU Affero General Public License for more details.

You should have received a copy of the GNU Affero General Public License along with this program. If not, see <https://www.gnu.org/licenses/>.

- ✅ Free to use, modify, and distribute under AGPL-3.0 terms
- ✅ Modification and distribution allowed (must share modifications + source)
- ⚠️ Network use triggers copyleft

---

## 📞 Support & Security

- 🐛 **Bug Reports / Feature Requests:** [Open an Issue](https://github.com/egmtm/EGM-Downloader/issues)
- 🛠️ **Troubleshooting:** The instructions file included with each download covers the common fixes. Still stuck? Open an issue.
- 🐦 **Updates & Announcements:** [@EGMDownloader](https://x.com/EGMDownloader) on X and [@EGMDownloader](https://www.instagram.com/egmdownloader) on Instagram
- 📖 **Contributing:** [Read CONTRIBUTING.md](CONTRIBUTING.md)
- 🔒 **Security Vulnerabilities:** Do not open a public issue — email help@egmdownloader.app or use [GitHub's private vulnerability reporting](https://github.com/egmtm/EGM-Downloader/security/advisories/new). We aim to respond within 48 hours.
