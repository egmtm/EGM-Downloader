#!/bin/bash
# EGM Downloader — macOS Build Script
# Run from repo root: bash mac/BUILD.sh
# Or from the mac/ directory: bash BUILD.sh

set -e

# Resolve repo root regardless of where script is called from
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
MAC_DIR="$SCRIPT_DIR"
ELECTRON_DIR="$MAC_DIR/electron"

echo ""
echo "╔════════════════════════════════════╗"
echo "║  EGM Downloader — macOS ARM64 Build║"
echo "╚════════════════════════════════════╝"
echo ""
echo "   Repo root: $REPO_ROOT"
echo ""

# ── The checkout must be committed ───────────────────────────────────────────
# Every build comes from a commit, so a build can be traced to one: a change that is not
# committed (a modified or staged file, or an untracked file that is not ignored) stops it here.
# The Mac build is also run from the source zip, which has no git folder: only a folder that is
# itself the top of a git checkout is checked (a zip unpacked inside some other repository is not
# one, and that repository's commit and changes are not this build's). Without a checkout there
# is no commit to record, and the banner says so. A checkout is told by its .git, not by asking
# git: when git cannot read a checkout (git missing, a damaged .git, the folder's owner), the
# build stops instead of passing for a source zip.
cd "$REPO_ROOT"
if [ -e "$REPO_ROOT/.git" ]; then
    if ! HEAD_LINE=$(git log -1 --format='%H %s') || ! DIRTY=$(git status --porcelain); then
        echo "❌ This folder is a git checkout, but git could not read it. Fix git first: the build must come from a commit."
        exit 1
    fi
    if [ -n "$DIRTY" ]; then
        echo "❌ The checkout has uncommitted changes. Commit (or stash) them first: the build must come from a commit."
        echo "$DIRTY" | sed 's/^/     /'
        exit 1
    fi
else
    HEAD_LINE="not recorded (this folder is not a git checkout, so it is a source zip)"
fi
echo "   Commit: $HEAD_LINE"
echo ""

# ── Prerequisites ─────────────────────────────────────────────────────────────
echo "📋 Checking prerequisites..."
if ! command -v python3 &> /dev/null; then
    echo "❌ Python 3 not found! Install: brew install python3"
    exit 1
fi
if ! command -v node &> /dev/null; then
    echo "❌ Node.js not found! Install: brew install node"
    exit 1
fi
echo "   ✓ Python: $(python3 --version)"
echo "   ✓ Node: $(node --version)"
echo ""

# ── Read version from version.json (single source of truth) ──────────────────
echo "🔢 Reading version from version.json..."
VERSION=$(python3 -c "import json; d=json.load(open('$REPO_ROOT/version.json')); print(d['version'])")
BUILD_NUM=$(python3 -c "import json; d=json.load(open('$REPO_ROOT/version.json')); print(d['build'])")
BUILD_DATE=$(python3 -c "import json; d=json.load(open('$REPO_ROOT/version.json')); print(d['date'] + ' ' + d['time'])")
echo "   ✓ v$VERSION Build $BUILD_NUM — $BUILD_DATE"

# The disk image background: six colours, picked by the build number, so two
# builds of the same release get the same picture. electron-builder takes the
# @2x file next to it for Retina screens.
DMG_BG_INDEX=$((BUILD_NUM % 6))
DMG_BG=""
DMG_BG_COUNT=0
for f in "$MAC_DIR"/dmg-backgrounds/dmg-background-"$DMG_BG_INDEX"-*.png; do
    case "$f" in *@2x.png) continue ;; esac
    [ -f "$f" ] || continue
    DMG_BG="$f"
    DMG_BG_COUNT=$((DMG_BG_COUNT + 1))
done
if [ "$DMG_BG_COUNT" -ne 1 ] || [ ! -f "${DMG_BG%.png}@2x.png" ]; then
    echo "❌ mac/dmg-backgrounds/ needs exactly one dmg-background-$DMG_BG_INDEX-*.png with its @2x file (build $BUILD_NUM mod 6 = $DMG_BG_INDEX)"
    exit 1
fi
DMG_BG_NAME="$(basename "$DMG_BG")"
echo "   ✓ Disk image background: $DMG_BG_NAME (build $BUILD_NUM mod 6 = $DMG_BG_INDEX)"
echo ""

# ── Clean old builds ──────────────────────────────────────────────────────────
echo "🧹 Cleaning old builds..."
rm -rf "$ELECTRON_DIR/dist" "$ELECTRON_DIR/node_modules" "$MAC_DIR/python"
echo "   ✓ Cleaned"
echo ""

# ── Install Node deps ─────────────────────────────────────────────────────────
echo "📦 Installing Node dependencies..."
cd "$ELECTRON_DIR"
npm install --quiet
echo "   ✓ Installed"
echo ""

# ── Download bundled Python ARM64 ─────────────────────────────────────────────
echo "🐍 Downloading Python 3.11 ARM64..."
cd "$MAC_DIR"
PYTHON_DIR="$MAC_DIR/python"
# Pinned: version, release and SHA-256 (from that release's SHA256SUMS). Keep in step with linux/BUILD.sh.
# The Python bundle brings its own pip, so this pin also decides the pip version.
PYTHON_VERSION="3.11.18"
PYTHON_RELEASE="20261026"
PYTHON_SHA256="cba3455e18516fbe8668cff2820c9b6a53447c552d612443c2b2fb60d390a908"

if [ ! -d "$PYTHON_DIR" ]; then
    PYTHON_URL="https://github.com/astral-sh/python-build-standalone/releases/download/${PYTHON_RELEASE}/cpython-${PYTHON_VERSION}+${PYTHON_RELEASE}-aarch64-apple-darwin-install_only.tar.gz"
    echo "   Downloading from GitHub..."
    HTTP=$(curl -fL --progress-bar -w '%{http_code}' "$PYTHON_URL" -o python.tar.gz) \
        || { echo "   ✗ downloading the Python archive failed (HTTP status ${HTTP:-000})"; rm -f python.tar.gz; exit 1; }
    echo "$PYTHON_SHA256  python.tar.gz" | shasum -a 256 -c - || { echo "   ✗ python.tar.gz does not match the pinned SHA-256"; rm -f python.tar.gz; exit 1; }
    echo "   Extracting..."
    mkdir -p "$PYTHON_DIR"
    tar -xzf python.tar.gz -C "$PYTHON_DIR" --strip-components=1
    rm python.tar.gz
    echo "   ✓ Python downloaded"
else
    echo "   ✓ Using existing Python"
fi
echo ""

# ── Install Python deps ───────────────────────────────────────────────────────
echo "📚 Installing Python dependencies..."
# pip is the one inside the pinned Python above (26.2.2); it is not upgraded here
# PYTHONNOUSERSITE=1: pip must only see the bundled Python's own site-packages, as in the Linux build.
# Without it a package in the host's user site counts as "already installed" and is left out of the app.
LOCK="$MAC_DIR/requirements-mac-lock.txt"
# The packages come from the hashed lock for this platform (uv pip compile, the command is on its second
# line): pip installs exactly those versions and stops if a file does not match its hash, so every build
# of a commit bundles the same packages. Regenerate all three locks when requirements.txt changes.
PYTHONNOUSERSITE=1 "$PYTHON_DIR/bin/python3" -m pip install --quiet --require-hashes --no-deps --only-binary :all: -r "$LOCK"
# --no-deps installs only what the lock lists, so pip check makes sure the lock is complete: a
# package another one needs but the lock lacks stops the build here instead of shipping.
PYTHONNOUSERSITE=1 "$PYTHON_DIR/bin/python3" -m pip check
# yt-dlp-ejs: yt-dlp loads its YouTube solver script from this package only at the exact version it
# names (a == requirement in its metadata). The lock is resolved without yt-dlp's extras, so a regenerated
# lock can pin a yt-dlp-ejs that yt-dlp refuses: stop here instead of shipping that pair, as the Windows
# build does. A yt-dlp that names none keeps the GitHub fallback; a failed read stops the build.
EJS_PIN=$(PYTHONNOUSERSITE=1 "$PYTHON_DIR/bin/python3" -c '
import importlib.metadata as m, re
for line in m.requires("yt-dlp") or []:
    hit = re.match(r"\s*yt-dlp-ejs==([0-9][0-9A-Za-z.]*)\s*;\s*extra\s*==\s*[\x27\"]default[\x27\"]\s*$", line)
    if hit:
        print(hit.group(1))
        break
')
EJS_HAVE=$(PYTHONNOUSERSITE=1 "$PYTHON_DIR/bin/python3" -c '
import importlib.metadata as m
try:
    print(m.version("yt-dlp-ejs"))
except m.PackageNotFoundError:
    pass
')
if [ -z "$EJS_PIN" ]; then
    echo "   ⚠ yt-dlp names no yt-dlp-ejs version, so it will download its solver script when needed"
elif [ "$EJS_HAVE" != "$EJS_PIN" ]; then
    echo "   ✗ yt-dlp names yt-dlp-ejs $EJS_PIN, the lock installed ${EJS_HAVE:-none}: regenerate $LOCK"
    exit 1
else
    echo "   ✓ yt-dlp-ejs $EJS_HAVE (the version yt-dlp names)"
fi
echo "   ✓ Dependencies installed"
echo ""

# ── Strip Python bundle bloat ─────────────────────────────────────────────────
echo "🗜  Stripping unused Python packages and bytecache..."
SITE="$PYTHON_DIR/lib/python3.11/site-packages"

# Package managers — kept for runtime yt-dlp updates via Update Plugins
# rm -rf "$SITE/pip" "$SITE/pip-"*.dist-info  # DO NOT STRIP — needed at runtime
rm -rf "$SITE/setuptools" "$SITE/setuptools-"*.dist-info
# distutils-precedence.pth imports _distutils_hack, so it goes with the module (left behind, Python prints an error at every start)
rm -rf "$SITE/pkg_resources" "$SITE/_distutils_hack" "$SITE/distutils-precedence.pth"

# Stdlib modules unused at runtime
# rm -rf "$PYTHON_DIR/lib/python3.11/ensurepip"  # DO NOT STRIP — needed for pip
rm -rf "$PYTHON_DIR/lib/python3.11/idlelib"
rm -rf "$PYTHON_DIR/lib/python3.11/tkinter"
rm -rf "$PYTHON_DIR/lib/python3.11/lib2to3"
rm -rf "$PYTHON_DIR/lib/python3.11/turtledemo"
rm -rf "$PYTHON_DIR/lib/python3.11/turtle.py"

# bin/python3.11 has the interpreter built in; this second 17 MB copy is only for programs that embed Python
rm -f "$PYTHON_DIR/lib/libpython3.11.dylib"

# pip wrote console scripts into bin/ (yt-dlp, flask, the mutagen tools and others), and each one
# starts with this machine's build folder. The app runs "python -m yt_dlp" and Update Plugins runs
# "python -m pip", so they go: only files that start by naming the build folder, never python3.
# pip names it on the first line, or on the second (after #!/bin/sh) when the folder has a space
# in it or is too long for a first line. Matched as written and with any symlink resolved.
PY_REAL="$(cd "$PYTHON_DIR" && pwd -P)"
REMOVED=0
for f in "$PYTHON_DIR"/bin/*; do
    if [ -f "$f" ] && head -n 2 "$f" | grep -qF -e "#!$PYTHON_DIR/" -e "#!$PY_REAL/" -e "'''exec' \"$PYTHON_DIR/" -e "'''exec' \"$PY_REAL/"; then
        rm -f "$f"
        REMOVED=$((REMOVED + 1))
    fi
done
echo "   ✓ $REMOVED console scripts with the build folder in them removed"

# DO NOT bulk-strip .dist-info directories — werkzeug calls
# importlib.metadata.version('werkzeug') at server startup; flask 3.x and many
# other packages do similar metadata lookups. Stripping their .dist-info breaks
# Flask boot silently and the splash screen hangs forever waiting for the port.
# Only pip/setuptools/wheel dist-info is safe to strip (done above by exact name).

# Bytecache (regenerated on demand, wastes space in bundle)
find "$PYTHON_DIR" -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
find "$PYTHON_DIR" -name "*.pyc" -delete 2>/dev/null || true

# Test directories inside packages — only plural 'tests/'.
# Singular 'test/' is sometimes a runtime module name (e.g. unittest.test) —
# don't risk stripping it.
find "$SITE" -type d -name "tests" -exec rm -rf {} + 2>/dev/null || true

echo "   ✓ Python bundle stripped"
echo ""

# ── The bundled Python must check ML-DSA-87 ───────────────────────────────────
# The app requires an ML-DSA-87 signature on its update feed, and a Python whose cryptography cannot
# check one refuses every feed. So the Python just packed loads the key and label written in this
# app's own app.py, and signs and verifies with a key of its own under that label, or the build stops
# here. It reads app.py only, which the source zip carries; CI verifies the real signed feeds.
echo "🔏 Checking ML-DSA-87 in the bundled Python..."
"$PYTHON_DIR/bin/python3" -I -B - "$MAC_DIR/app.py" <<'PYEOF' || { echo "   ✗ the bundled Python cannot check ML-DSA-87: the app would refuse every update feed"; exit 1; }
import ast, sys
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric import mldsa
from cryptography.hazmat.primitives.serialization import load_pem_public_key
names = ("_MANIFEST_MLDSA87_PUBLIC_KEY_PEM", "_MANIFEST_MLDSA87_LABEL")
found = {}
for node in ast.parse(open(sys.argv[1], encoding="utf-8").read()).body:
    if isinstance(node, ast.Assign) and len(node.targets) == 1 and getattr(node.targets[0], "id", None) in names:
        found[node.targets[0].id] = ast.literal_eval(node.value)
if sorted(found) != sorted(names):
    sys.exit("   ✗ app.py does not hold the ML-DSA-87 key and label")
if not isinstance(load_pem_public_key(found[names[0]]), mldsa.MLDSA87PublicKey):
    sys.exit("   ✗ the key in app.py is not an ML-DSA-87 key")
label = found[names[1]]
if label != b"egm-feed:mac":
    sys.exit("   ✗ the label in app.py is not this app's")
own = mldsa.MLDSA87PrivateKey.generate()
signature = own.sign(b"build check", label)
own.public_key().verify(signature, b"build check", label)
try:
    own.public_key().verify(signature, b"another message", label)
except InvalidSignature:
    pass
else:
    sys.exit("   ✗ ML-DSA-87 accepted a signature over another message")
print("   ✓ ML-DSA-87 works in the bundled Python, with the key and label in app.py")
PYEOF
echo ""

# ── Build Electron app ────────────────────────────────────────────────────────
echo "🔨 Building Electron app..."
cd "$ELECTRON_DIR"
npm run build --quiet -- -c.dmg.background="../dmg-backgrounds/$DMG_BG_NAME"
echo "   ✓ App built"
echo ""

# ── Package into zip ─────────────────────────────────────────────────────────
echo "📦 Packaging EGMdM.zip..."
mkdir -p "$REPO_ROOT/dist"
DMG=$(ls "$ELECTRON_DIR/dist/"*.dmg 2>/dev/null | head -1)
if [ -z "$DMG" ]; then
    echo "❌ No .dmg found in electron/dist/"
    exit 1
fi

# ── Code signing verification ─────────────────────────────────────────────────
echo "🔐 Verifying code signature..."
APP_PATH="$ELECTRON_DIR/dist/mac-arm64/EGM Downloader.app"
if codesign --verify --deep --strict "$APP_PATH" 2>/dev/null; then
    SIGNING_ID=$(codesign -dvv "$APP_PATH" 2>&1 | grep "Authority=" | head -1 | sed 's/Authority=//')
    echo "   ✓ App is code-signed: $SIGNING_ID"
else
    echo "   ⚠ App signature not found — skipping notarization"
fi
echo ""

# ── Notarization + Stapling ───────────────────────────────────────────────────
if codesign --verify --deep --strict "$APP_PATH" 2>/dev/null; then
    echo "📤 Submitting DMG for Apple notarization (this takes 2-5 min)..."
    # Use `if <cmd>` so a transient notarization failure does not trip `set -e`
    # and abort the build — a signed-but-not-notarized DMG is still shippable.
    if xcrun notarytool submit "$DMG" \
        --keychain-profile "EGM-Notarize" \
        --wait; then
        echo "   ✓ Notarization accepted"
        echo "📌 Stapling notarization ticket to DMG..."
        xcrun stapler staple "$DMG"
        echo "   ✓ Ticket stapled — app will pass Gatekeeper without warnings"
    else
        echo "   ⚠ Notarization failed — DMG is signed but not notarized"
    fi
    echo ""
fi

# ── Create end-user INSTRUCTIONS.txt ──────────────────────────────────────────
cd "$ELECTRON_DIR/dist"
cat > INSTRUCTIONS.txt << 'EOF'
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  EGM DOWNLOADER FOR MACOS - INSTALLATION INSTRUCTIONS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

VERSION: v1.5.8.3
PLATFORM: macOS (Apple Silicon - M1/M2/M3/M4/M5)
MINIMUM MACOS: 13.0 (Ventura) or later

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  INSTALLATION
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

1. Double-click "EGM Downloader.dmg"

2. Drag "EGM Downloader" to your Applications folder

3. Open Applications folder and launch "EGM Downloader"

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  FIRST RUN
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

On first launch, the app will:
• Download required components (ffmpeg, Deno) in the background
• The time depends on your connection
• If you start a download before ffmpeg is ready, the app asks you to try again in a moment
• After that, the app is ready to use

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  USAGE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

1. Paste a video URL (YouTube, Vimeo, TikTok, 1000+ sites)
2. Choose quality (video) or audio-only (MP3)
3. Click Download
4. Choose a download folder with Browse before your first download

FEATURES:
• 1000+ supported sites via yt-dlp
• Quality selector with real format IDs
• Playlist support (individual or bulk download)
• Filename editing before download
• Cancel downloads anytime
• Update plugins (yt-dlp, ffmpeg) from app

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  SYSTEM REQUIREMENTS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

• macOS 13.0 (Ventura) or later
• Apple Silicon (M1/M2/M3/M4/M5)
• ~200 MB disk space
• Internet connection (for downloads)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  TROUBLESHOOTING
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

If a download is stuck or fails:
• Open "Update Plugins" in the app and update yt-dlp and ffmpeg
• Quit and restart the app
• Open Console.app (Applications > Utilities) and check for errors

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  SUPPORT
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Website: https://egmdownloader.app
Downloads: https://mac.egmdownloader.app
GitHub: https://github.com/egmtm/EGM-Downloader
X: https://x.com/EGMDownloader
Instagram: https://instagram.com/egmdownloader

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  LICENSE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

GNU Affero General Public License v3.0 (AGPL-3.0)
This is copyleft software. Modifications must be released under the
same license. See the LICENSE file in the GitHub repository for the
full terms: https://github.com/egmtm/EGM-Downloader/blob/main/LICENSE

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

© 2003-2027 EGM - www.egerena.com

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
EOF

# ── Create zip with DMG + INSTRUCTIONS ────────────────────────────────────────
cp "$REPO_ROOT/LICENSE" LICENSE
rm -f "$REPO_ROOT/dist/EGMdM.zip"   # zip adds to an existing archive: an older DMG would stay inside
zip -r "$REPO_ROOT/dist/EGMdM.zip" "$(basename "$DMG")" INSTRUCTIONS.txt LICENSE
echo "   ✓ dist/EGMdM.zip created (with INSTRUCTIONS.txt and LICENSE)"
echo ""

# ── Compute SHA256 checksum ───────────────────────────────────────────────────
echo "🔒 Computing SHA256 checksum..."
MAC_CHECKSUM=$(python3 -c "
import hashlib
h = hashlib.sha256()
h.update(open('$REPO_ROOT/dist/EGMdM.zip', 'rb').read())
print(h.hexdigest())
")
echo "   ✓ SHA256: $MAC_CHECKSUM"
MAC_SIZE=$(python3 -c "import os; print(os.path.getsize('$REPO_ROOT/dist/EGMdM.zip'))" 2>/dev/null || echo "")
echo "   ✓ size: ${MAC_SIZE:-?} bytes"
echo "   → Provide this checksum AND size when generating egmac-update.json"
echo ""

echo ""
echo "╔════════════════════════════════════╗"
echo "║        ✅  MAC BUILD DONE!         ║"
echo "╚════════════════════════════════════╝"
echo ""
echo "   Commit: $HEAD_LINE"
echo ""
echo "   Upload to egerena.com/apps/:"
echo "   → dist/EGMdM.zip"
echo ""
