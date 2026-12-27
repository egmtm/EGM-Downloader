import concurrent.futures
import copy
import glob
import hashlib
import hmac
import importlib.metadata
import json
import os
import re as _re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from collections import deque
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024  # 2 MB global request body limit

# Tools the backend starts must not look for their own updates on their own: Deno (yt-dlp runs it for
# the YouTube solver) asks dl.deno.land at most once a day, and pip asks pypi.org for a newer pip after
# every install. Both inherit this environment. A value the user already set is kept.
os.environ.setdefault("DENO_NO_UPDATE_CHECK", "1")
os.environ.setdefault("PIP_DISABLE_PIP_VERSION_CHECK", "1")

# ── Defensive Host header check (DNS rebinding / CSRF protection) ─────────────
# We bind only to 127.0.0.1, but a malicious page could still target this port
# via a DNS-rebinding attack. Reject any request whose Host header isn't a
# loopback address. Cheap belt-and-suspenders.
_ALLOWED_HOSTS = {"127.0.0.1", "localhost", "[::1]"}

# Outbound HTTP whitelist for *app maintenance/update* traffic only.
#
# Scope — what this whitelist DOES and DOES NOT cover (keep this accurate):
#   • COVERED: every request made through _safe_urlopen() — update feed, GitHub
#     release metadata/binaries (ffmpeg, Deno), PyPI version checks, app installer.
#     Enforced both before urlopen() AND after redirect resolution.
#   • NOT COVERED by host allowlist, by design:
#       - yt-dlp subprocesses: contact arbitrary user-supplied sites/CDNs — that is
#         the app's core function, so they cannot be host-restricted.
#       - pip installs (yt-dlp/ffmpeg-deps/mutagen updates): pip talks to PyPI/CDNs
#         on its own; not routed through _safe_urlopen.
#       - history pictures: in the desktop app the shell normally fetches them (Chromium, the
#         window's own user agent, no cookies, no Referer, every redirect hop checked) and hands
#         the bytes to the backend, which checks them again; the backend's own fetch
#         (_fetch_thumbnail, yt-dlp's user agent) is the fallback (web mode, the shell cannot, or
#         30 seconds pass). Both take HTTPS only, refuse internal addresses and cap a picture at
#         500 KB instead of using this allowlist, because thumbnail hosts are open ended.
# When adding a new maintenance host, document why it's needed alongside the entry.
_ALLOWED_DOWNLOAD_HOSTS = {
    "api.github.com",                        # GitHub API — release metadata (BtbN ffmpeg, Deno)
    "github.com",                            # GitHub release download URLs (pre-redirect)
    "objects.githubusercontent.com",         # GitHub release CDN (typical redirect target)
    "release-assets.githubusercontent.com",  # Newer GitHub release CDN
    "pypi.org",                              # mutagen version check (JSON API)
    "ffmpeg.martin-riedl.de",                # Mac ffmpeg downloads + checksum
    "egerena.com",                           # App update feed + binary downloads
}

# Outbound HTTP timeouts — applied via _safe_urlopen
HTTP_TIMEOUT_SHORT = 15   # metadata, API calls, checksums, redirect resolution
HTTP_TIMEOUT_LONG  = 120  # binary downloads (ffmpeg, deno, app installer)

# Bound jobs dict growth to keep memory predictable over long sessions
MAX_JOBS = 1000

# ── Structured security event logging ────────────────────────────────────────
def _sec_event(event: str) -> None:
    """Emit a structured security log entry to stdout and a rotating file.
    Never raises — logging must never crash the app."""
    import time as _time
    ts   = _time.strftime('%Y-%m-%dT%H:%M:%S')
    line = f"[{ts}] [SECURITY] {event}"
    print(line, flush=True)
    try:
        log_dir  = get_data_dir() / 'logs'
        log_dir.mkdir(exist_ok=True)
        log_path = log_dir / 'security.log'
        if log_path.exists() and log_path.stat().st_size > 5 * 1024 * 1024:
            for i in range(2, 0, -1):
                src = log_dir / f'security.log.{i}'
                if src.exists(): os.replace(src, log_dir / f'security.log.{i + 1}')   # not rename: Windows refuses one onto a file that exists
            os.replace(log_path, log_dir / 'security.log.1')
        with log_path.open('a', encoding='utf-8') as _f:
            _f.write(line + '\n')
    except Exception:
        pass

# ── Signed manifest public key + verification ─────────────────────────────────
_MANIFEST_PUBLIC_KEY_PEM = (
    b"-----BEGIN PUBLIC KEY-----\n"
    b"MCowBQYDK2VwAyEAFiI0KygA+dzE3dAFiL2jYFg5XDtkLHpY5WAX0GgC+xM=\n"
    b"-----END PUBLIC KEY-----\n"
)

def _verify_manifest(data: dict) -> bool:
    """Verify the ed25519 signature on an update manifest.
    Returns True if signature is present and valid, False otherwise."""
    try:
        import base64
        import json as _json

        from cryptography.hazmat.primitives.serialization import load_pem_public_key
        sig_b64 = data.get('signature', '')
        if not sig_b64:
            return False
        payload_dict = {k: v for k, v in data.items() if k != 'signature'}
        payload  = _json.dumps(payload_dict, sort_keys=True, separators=(',', ':')).encode('utf-8')
        pub_key  = load_pem_public_key(_MANIFEST_PUBLIC_KEY_PEM)
        pub_key.verify(base64.b64decode(sig_b64), payload)
        return True
    except Exception:
        return False

# The ML-DSA-87 key (keys/egm_manifest_mldsa87_public.pem), and the label this app's feed is signed
# under. Both signatures are required; the list is fixed here, never read from the feed.
_MANIFEST_MLDSA87_PUBLIC_KEY_PEM = (
    b"-----BEGIN PUBLIC KEY-----\n"
    b"MIIKMjALBglghkgBZQMEAxMDggohANmtbIpYriCSRGRCdCb3ZrezqKvFcuC8yO67\n"
    b"EgfERqdReVaRTtuoSUkMMN/0SW+mlVakrCYuu0clX+ebN16h/JFg8T0SOLWH8JfQ\n"
    b"3SfxoNYknEKnm7RFXTR9FyUu7mPFGbzR/oCooo5jEHhV5pW2jeKfHiO0rLGJ7GG1\n"
    b"rWRoHoj0b/xjUp15tB5++Us+GrI4QFXeMpfjmxuR/5PKnKZz9DgS0pRzLgF4Sp4b\n"
    b"Okj7ghhXaN8qaPUtaF/MuSYWQZrRNa41JzyHZ+0OpFdyB4uW8Mp8DDz2wsuqCpnu\n"
    b"xiJmZ4oQFXRjAc0200zA2khBhaVQtJ7IMXxjnS4rw4RMDnsIzfUPMSlctVbX7F0S\n"
    b"snBFXzQO2ZBlzMIVPmMVe7JIRYn5ECJosBVGFLtNA65wfCugAHr8QH3gazqr9TRU\n"
    b"K6ppXB8+dxadunUHuyQ0l9hYyLk5cue1QMTHT7i7aZZ+MuBqV1LssV4IB1qYriWS\n"
    b"5/nSHZg2aFmDRJEHkePmJrZp6zltOM2DoGIvLQIS1RtYbBAj5AXjtAEyc8daJgmM\n"
    b"9sSxk4G12+akx/vh/CEfRVu3xgAOS9OTFh/hnYIpusM6rKND/f0uMdzG14JDsRgx\n"
    b"NqoNMzBhgFIEPjDmKJxeNnLkqcIetdn8bJW3Sug2oefSJxNzIGCjW0iDls2Mjz8k\n"
    b"iOH3J/oxdwH+PLp5z8FI7QijIwouCtwZmm/q52FJaoSNnL/olj0pOyr+CITnyveH\n"
    b"hcc+U8Wg6XgEOfP2QyT0YMe9LBQYv5aexEzDUroM7mgaEldQBnJdn8PTZo0JoD4/\n"
    b"2Jy7HLcbI6p4VEcCC8fQj/lx4rWivJopUv+doVcxyKrI25w3Hkb0ZhwgcVeZBVWl\n"
    b"iOOgm+eBej26cX4r9XhDs4sl1yvtlcWSr8MfopiK7iX3DhTWNBIdasO/ewck0bI4\n"
    b"q3ZjhNPQ4QVJC5FCMbI9NsZj33Lm1AyoipE07GBDDgwUEgN+UdDn50D/cRqE103H\n"
    b"87cTJ1nNmMUMsryOdx+Hasyhji3rARUGxHIsCgMLpg63IUmNKPXWAbJRMBpmQPWi\n"
    b"3X3jCS11NsciVOhlKrQiMYzmXqI+uTr1nMOD7kI02CNjpuXCRkIgl4WQHb0iDn6a\n"
    b"glxYk0d5zlCEMRp82/5xSxa7SJ/m9tJ3lBQZ81tOAePnCMIVGAJNlUMxDIp06+Cw\n"
    b"sapRO7MncYb3qi5WSmloXP9H5yQO58Dc9AJR/TmxaVnOJOj+a25+YmFohmgUyz5k\n"
    b"o9S6G+CuGAC8i17LmkTG61Wb9TzfUgnN0NPZOcmzpNligc/2wwP5SDpihuI0L6bd\n"
    b"mZedK6lttMpdPztBbxN/HcBzAMBLCAikdsyLZ+l3KV20KECDIiQJD9wIe4k7OT4E\n"
    b"ys7mcZrTcEc6ULvuX/NvoUYDrPvwJQHCcQ7irEwpHa2pnuPVPz6jiLsZngfuclR0\n"
    b"5eZ0gAos37RPBCpEH0tmAtTygf567EP7fZaN2QvOP6IuVKPtH77qmXxHNVfCWocH\n"
    b"qrEZpzhKjGjSRwmFj9o4pboXJmQBhy0ZJUg2/VIIKqBrGvjA0MR93FOCqKUCg4nS\n"
    b"IlvplP32AJOpG0tqFGBsqS1EBX1IAbv3lWWEI7EKaztV7QY8uRpRL5sGcYLUHWtU\n"
    b"pbhFB+NeHRirhKYNmJsikxv7YdQo57WLWi57EU8xr0yJLtVtZtTY0Nv4KenMyMr+\n"
    b"b+SKsXzA3jn3xCDksEGKL9iBbvK+4R3gRN8/e/vBNmdU6uw6Nxl9zNs8mF7NHjVX\n"
    b"b+W5OlgDjH1gsEmZwXiJcCTpLn1/9TTyh8PW0BgjExbvH9NIG/iptA3fqH38Hd+8\n"
    b"1pPL9iCX4lIcA1DnepfNf2UJ3GH/NADb5FAbKwPrbIcJSlSJwNcyxJBT5HPIDEBp\n"
    b"bLaUPuQp+gTAOzGNEVy456cTTwZV3YIPfRn3wocykuuYX6uDEv7PTfZfPEbPPT7J\n"
    b"p6BCwIMVvLBd4tks7LcehJmub/VDmIx3XSLvOL/K+W7p6xXq+nKd7U+Hj6Ul9IAi\n"
    b"CmGc9Tmfy4T4m9tAY1o1ZD/LoW47HDEkFOeX9AdAyJQYtFF+W6yircKn5QxNznTN\n"
    b"HZRRjn9djZdaGjKGFmpV1uGxJ9vtsXS8YWR1NWA6Smr8WmQw44h1+PqixZn5KfKf\n"
    b"xeW4lEA8MPQMemYne8iRbowh3ElsmSZFEzK3Hnb3jwu74/LHN05IqrzTrTOrybwx\n"
    b"VLoeHWtcf9faNJuR/j/LyZdpFsVkHvyMAYQWvRAA99E1+/Ze7axV5ZipbtCbjf0H\n"
    b"1LxslJCTvN4vxTeG6zn4bA0TjVwte5j5WHCKoW0/ZU//O6yCZ5+R+9RaOwHJSj2t\n"
    b"AQbb7/tYzrYp6El4EyufK0Ml7nJQppb1eepiRc76pOlG9E1yHtxhkfqDWTxrtgmL\n"
    b"F8UQcAhlBo2Wl4y4+Op0O9AoJuYKbsd0L81ns4zOeR0/raLG2rb4ZGAcRJQFOTGt\n"
    b"injClj3f5qekblIqA5wUdGgwwuzzcgrf74+kGDxPaRcrKlimZxAJAz1+JlCS8MPj\n"
    b"Hx+tAHARYzPCzxQbBcYfFEjNBJdl7PzF19k83aTEetepwWOe2HXmDc7AOZBgK0+y\n"
    b"GDLKlQqTPeEpzFIdeoOuJIntuE/N65X/TYB4CJ+VsjXdglOYrfcV02SEUhmG3rEz\n"
    b"BSj20pS/JtcOU11m9fA7e/LY1TFNFh6eu0YcZlyII9W8h9M8J+eb4k6kHi5qczfO\n"
    b"gFeLEvnjHE1nz1+blUcBKTt++pci/8K61r1RZeUC7WBcqBL5IcTQB0sapbFbCb04\n"
    b"5oY5+khPp9hB5QApQ+aASIDFWy4iNnAqkbXx5A+8IGEOrnldVcNeswfl6RSAjLeI\n"
    b"fboaw5ypa71O5asEJPb97OWq3YoDbz06McioGvyApFpfbGK7ZpJfXCxjAHeK+3qd\n"
    b"3MD6V/O5B8H856/EIyG15zxyWbHCVeDvcdjmZTvvPzGvF6TcDMjAcscHt2sc0mgn\n"
    b"h+UVecmIkX5qOjnVABIfQckKwww0WvoYX1ZNuVV5pKx/EBRNgfA0Z0SAcGm8ztGO\n"
    b"uP2AuvNom8z2V9zBHrGgGq5nqG/6SRHCygWAHrxws4GTen9as6ltMBPu9sxdxjRc\n"
    b"mLUVUjQMXjd9ul2uUWs3HCAztvLnHStEyT5Renn0/U3WeCeXorQf3foNsld4117V\n"
    b"HxBCHpEWYQf0mpRsO9hXojM23iOt4m742P1lOlKDTFQp6jsH9VfyOxJ/27S/XFMF\n"
    b"gk0UsEwJMNqF1/NJBd+KHqWQy2sEOmPdlYZq+v5CjKwXyBgzV4fQbZR5rTegC4if\n"
    b"+1qdvkdJVvAiul5rV07BVTXS7LTBfvyBpWZ35CyD0kg8ICunO54mOhTnRODUj8mE\n"
    b"SEwR2IRFOH6b4rwJRRc/N35At681AaEgoNtBDoeCKwVusRraDcUusI+PppSFSbgP\n"
    b"gSoGxxR2r6QPEwZz2qKAqCtuVIGyhA==\n"
    b"-----END PUBLIC KEY-----\n"
)
_MANIFEST_MLDSA87_LABEL = b"egm-feed:windows"
_MLDSA87_SIGNATURE_BYTES = 4627

def _verify_manifest_mldsa87(data: dict) -> bool:
    """Verify the ML-DSA-87 signature on an update manifest, required beside the ed25519 one.
    It covers the manifest without every field whose name starts with "signature", under this
    app's own label. Returns True only if it is present and valid. A build whose cryptography
    cannot check ML-DSA-87 refuses every manifest and logs why."""
    try:
        from cryptography.hazmat.primitives.asymmetric import mldsa
        from cryptography.hazmat.primitives.serialization import load_pem_public_key
        pub_key = load_pem_public_key(_MANIFEST_MLDSA87_PUBLIC_KEY_PEM)
        if not isinstance(pub_key, mldsa.MLDSA87PublicKey):
            raise TypeError("the embedded key is not an ML-DSA-87 key")
    except Exception as e:
        _sec_event(f"ML-DSA-87 cannot be checked in this build ({type(e).__name__}) — update check aborted")
        return False
    try:
        import base64
        import json as _json
        sig_b64 = data.get("signature_mldsa87")
        if not isinstance(sig_b64, str):
            return False
        sig = base64.b64decode(sig_b64, validate=True)
        if len(sig) != _MLDSA87_SIGNATURE_BYTES:
            return False
        payload_dict = {k: v for k, v in data.items() if not k.startswith("signature")}
        payload = _json.dumps(payload_dict, sort_keys=True, separators=(',', ':')).encode('utf-8')
        pub_key.verify(sig, payload, _MANIFEST_MLDSA87_LABEL)
        return True
    except Exception:
        return False

def _is_allowed_host(url):
    """Return True if the URL's hostname is in the outbound whitelist."""
    try:
        return (urllib.parse.urlparse(url).hostname or "") in _ALLOWED_DOWNLOAD_HOSTS
    except Exception:
        return False

def _safe_urlopen(req_or_url, timeout):
    """urlopen with host whitelist enforcement (pre-request and post-redirect).
    Raises RuntimeError if the URL or its redirect target isn't whitelisted."""
    url = req_or_url if isinstance(req_or_url, str) else req_or_url.full_url
    if not _is_allowed_host(url):
        host = urllib.parse.urlparse(url).hostname or "?"
        raise RuntimeError(f"Outbound request blocked — non-whitelisted host: {host}")
    resp = urllib.request.urlopen(req_or_url, timeout=timeout)
    if not _is_allowed_host(resp.url):
        host = urllib.parse.urlparse(resp.url).hostname or "?"
        resp.close()
        raise RuntimeError(f"Redirect blocked — non-whitelisted target host: {host}")
    return resp

def _safe_extract(z, member, target_dir):
    """Extract a named zip member, asserting it has no path traversal.
    Python's zipfile already sanitizes by default; this makes the assumption explicit
    and guards against accidental future use of extractall() or raw namelist iteration."""
    if member not in z.namelist():
        raise RuntimeError(f"{member!r} not found in archive")
    name = z.getinfo(member).filename
    if ".." in name or name.startswith(("/", "\\")):
        raise RuntimeError(f"Suspicious archive member path: {name!r}")
    z.extract(member, target_dir)
def _chmod_owner_only(path):
    """Set sensitive file to owner read/write only (POSIX). No-op on Windows."""
    if sys.platform != "win32":
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass

def _atomic_write_text(path: Path, content: str, *, owner_only: bool = False) -> None:
    """Write text atomically via tmp + fsync + os.replace — prevents truncated files
    on crash or kill -9. fsync forces the tmp file's bytes to disk before the rename,
    so a power loss can't leave a renamed-but-empty file (matters on Linux/macOS).
    Sets permissions on tmp before rename so the final file has correct perms from the
    moment it exists (no race window). Cleans up the tmp file on failure and re-raises."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        if owner_only:
            _chmod_owner_only(tmp)
        tmp.replace(path)
    except Exception:
        try: tmp.unlink(missing_ok=True)
        except Exception: pass
        raise

def _verify_upstream_checksum(local_path, checksum_url, filename):
    """Fetch upstream checksum file, parse for filename, verify local download.
    Returns (ok: bool, message: str).
    Fail-closed: any fetch failure, parse error, missing entry, or mismatch returns False.

    Handles two checksum file formats:
      1. Standard:    <hash>  <filename>           (BtbN, martin-riedl.de, sha256sum tool)
      2. PowerShell:  Algorithm : SHA256           (Deno's Windows builds)
                      Hash      : <hash>
                      Path      : ...\\<filename>
    """
    try:
        req = urllib.request.Request(checksum_url, headers={"User-Agent": "EGM-Downloader"})
        with _safe_urlopen(req, HTTP_TIMEOUT_SHORT) as r:
            text = r.read().decode()
        expected = None

        # Try PowerShell Get-FileHash format first (Algorithm/Hash/Path block)
        if "Hash" in text and "Path" in text:
            hash_val = None
            path_val = None
            for line in text.splitlines():
                if ":" in line:
                    key, _, val = line.partition(":")
                    key = key.strip()
                    val = val.strip()
                    if key == "Hash":   hash_val = val.lower()
                    elif key == "Path": path_val = val
            if hash_val and path_val:
                # Match by trailing filename
                if path_val.replace("\\", "/").split("/")[-1] == filename:
                    expected = hash_val

        # Fall back to standard format
        if not expected:
            for line in text.splitlines():
                parts = line.split()
                if len(parts) >= 2 and parts[-1].lstrip("*") == filename:
                    expected = parts[0].lower()
                    break

        if not expected:
            _sec_event(f"Checksum: no entry found for {filename!r} in {checksum_url}")
            return False, f"No checksum entry found for {filename} — install aborted (try again later)"
        with open(local_path, "rb") as f:   # read in blocks: the ffmpeg archive is well over 100 MB
            actual = hashlib.file_digest(f, "sha256").hexdigest()
        if actual != expected:
            _sec_event(f"Checksum mismatch for {filename!r}: expected {expected}, got {actual}")
            return False, (f"Checksum mismatch for {filename}. "
                           "The download may be corrupted or tampered — install aborted.")
        return True, f"OK Checksum verified ({filename})"
    except Exception as e:
        _sec_event(f"Checksum verification error for {filename!r}: {e}")
        return False, f"Could not verify checksum ({e}) — install aborted (check network and retry)"
_API_TOKEN       = os.environ.get("EGM_API_TOKEN", "")
# /api/show-window is exempt because launch.py (second-instance signaler) has no token access
_TOKEN_EXEMPT        = {"/api/show-window"}
_TOKEN_EXEMPT_PREFIX = ("/api/thumbnail/",)
_IS_DEV          = os.environ.get("EGM_DEV_MODE") == "1"
if not _API_TOKEN and not _IS_DEV:
    raise RuntimeError("EGM_API_TOKEN is required — set EGM_DEV_MODE=1 for local development")

def _extract_host(host):
    """IPv6-aware host extraction: [::1]:8899 → [::1], 127.0.0.1:8899 → 127.0.0.1"""
    host = (host or "").strip().lower()
    if host.startswith("["):
        end = host.find("]")
        return host[:end + 1] if end != -1 else host
    return host.split(":", 1)[0]

@app.before_request
def _verify_host_header():
    host_only = _extract_host(request.host)
    if host_only and host_only not in _ALLOWED_HOSTS:
        _sec_event(f"Host header rejected: {request.host!r} on {request.path}")
        abort(403)
    # 2. API token check (per-session Electron token)
    if _API_TOKEN and request.path.startswith("/api/") and request.path not in _TOKEN_EXEMPT and not request.path.startswith(_TOKEN_EXEMPT_PREFIX):
        if not hmac.compare_digest(
            request.headers.get("X-EGM-Token", ""), _API_TOKEN
        ):
            _sec_event(f"Token mismatch on {request.path}")
            abort(403)

@app.before_request
def _reject_non_object_json():
    """Every route reads its JSON body as an object (data.get). A list, a number or a string
    used to raise inside the route and answer 500; it is a bad request."""
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.is_json:
        body = request.get_json(silent=True)
        if body is not None and not isinstance(body, dict):
            return jsonify({"error": "The request body must be a JSON object"}), 400

@app.after_request
def _no_cache_html(response):
    """Prevent Electron's Chromium from serving stale templates after app updates.
    HTML routes only — API JSON responses can cache normally."""
    if response.mimetype == "text/html":
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response

@app.after_request
def _no_referrer(response):
    """The windows load thumbnails straight from the site being downloaded. Say no referrer on every
    response so those requests (<img> and CSS background images alike) never tell the image server
    which page, or which local address, they came from."""
    response.headers["Referrer-Policy"] = "no-referrer"
    return response

@app.after_request
def _no_dns_prefetch(response):
    """Chromium looks up the host of a link before it is clicked, when the pointer reaches it or when a
    link is added to the page. The windows show links to X, the cookies extension pages and the like, so
    left alone they would tell the DNS server about sites the person never asked for. Off on every response."""
    response.headers["X-DNS-Prefetch-Control"] = "off"
    return response

@app.after_request
def _no_framing(response):
    """No other page, on the web or on this computer, can show the app inside a frame of its own. The
    app's windows open each page on its own, never in a frame. Said on every response."""
    response.headers["X-Frame-Options"] = "DENY"
    return response

# ── Paths ──────────────────────────────────────────────────────────────────────
# The packaged build keeps this file in resources\app and its shell passes the install folder (the
# folder of the exe) in EGM_INSTALL_DIR: everything kept beside the app (settings, history, data,
# ffmpeg_bin, runtime, the .portable marker, first-run-language.txt) goes there. Unset: beside app.py.
_INSTALL_DIR_ENV = os.environ.get("EGM_INSTALL_DIR")
INSTALL_DIR = Path(_INSTALL_DIR_ENV) if _INSTALL_DIR_ENV else Path(__file__).parent
BASE_DIR   = INSTALL_DIR if _INSTALL_DIR_ENV else Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent
FFMPEG_DIR = BASE_DIR / "ffmpeg_bin"

# ── Portable mode detection ────────────────────────────────────────────────────
def is_portable():
    """Return True if running as a portable installation.

    Detection logic (Windows):
      1. If a .portable marker file exists next to app.py → portable.
      2. If running from %LOCALAPPDATA%\\EGM Downloader → installed (not portable).
      3. Otherwise → installed (defensive default).
    """
    app_dir = INSTALL_DIR.resolve()
    if (app_dir / ".portable").exists():
        return True
    if sys.platform == "win32":
        local_appdata = os.environ.get("LOCALAPPDATA", "")
        if local_appdata:
            installed_path = Path(local_appdata) / "EGM Downloader"
            try:
                if app_dir.resolve() == installed_path.resolve():
                    return False
            except (OSError, ValueError):
                pass
    return False

PORTABLE_MODE = is_portable()

def get_data_dir() -> Path:
    """Return the directory used for settings, history, cookies, and downloads list.

    Portable installs keep data inside the portable folder (./data/) so the
    entire app can be moved or run from USB without leaving traces elsewhere.
    Installed builds use the standard BASE_DIR (beside app.py inside $INSTDIR).
    """
    if PORTABLE_MODE:
        d = INSTALL_DIR.resolve() / "data"
        d.mkdir(exist_ok=True)
        return d
    return BASE_DIR

# ── App version — keep in sync with index.html build stamp ───────────────────
APP_VERSION           = "1.5.8.2"
APP_BUILD             = 183
APP_UPDATE_URL        = "https://egerena.com/apps/egm-version.json"
APP_UPDATE_ZIP_URL    = "https://egerena.com/apps/EGMd.zip"

# ── Update temp dir — cleaned up on startup if present ───────────────────────
UPDATE_TMP_DIR = Path(os.environ.get("TEMP", os.environ.get("TMP", "/tmp"))) / "egm-update"

# Settings / history / cookies — routed through get_data_dir() for portable support
SETTINGS_FILE = get_data_dir() / "egm_settings.json"


# ── Rotating debug log ───────────────────────────────────────────────────────
# Captures the [EGM] diagnostic lines (hardware-encoder detection, plugin
# update results, retries) to a small on-disk log so field issues can be
# diagnosed from a file instead of an invisible console. Single rotation
# generation, few-hundred-KB cap — negligible disk cost.
_LOG_RING: list = []
_LOG_RING_LOCK = threading.Lock()
_LOG_RING_MAX = 1000
_LOG_SEQ = 0

_DEBUG_LOG_MAX = 300 * 1024

_YT_RING: list = []
_YT_SEQ = 0

def _yt_log(line):
    """Raw yt-dlp output ring (separate from diagnostics so a long download's
    firehose can't evict the diagnostic history). Displayed only when the
    console's yt-dlp toggle is on."""
    global _YT_SEQ
    with _LOG_RING_LOCK:
        _YT_SEQ += 1
        _YT_RING.append({"n": _YT_SEQ, "t": time.strftime("%H:%M:%S"), "m": line})
        if len(_YT_RING) > _LOG_RING_MAX:
            del _YT_RING[: len(_YT_RING) - _LOG_RING_MAX]

_FLASK_RING: list = []
_FLASK_SEQ = 0

def _flask_raw_log(line):
    """Raw stdout/stderr ring -- everything a terminal-launched run would
    show (Werkzeug's own request logging, print()s, uncaught tracebacks),
    unfiltered. Memory-only like _YT_RING, same reasoning: this can contain
    full local paths (a traceback) or other detail that doesn't belong in
    egm_debug.log, the file the support field protocol asks users to email
    in. Displayed only when the console's Flask-output toggle is on."""
    global _FLASK_SEQ
    with _LOG_RING_LOCK:
        _FLASK_SEQ += 1
        _FLASK_RING.append({"n": _FLASK_SEQ, "t": time.strftime("%H:%M:%S"), "m": line})
        if len(_FLASK_RING) > _LOG_RING_MAX:
            del _FLASK_RING[: len(_FLASK_RING) - _LOG_RING_MAX]

class _StdTee:
    """Tees sys.stdout/sys.stderr writes to the real stream (so a terminal-
    launched run behaves exactly as before) and _flask_raw_log, line-
    buffered so a write() spanning a partial line doesn't ring-append a
    fragment. Hardened on three fronts: the real stream may be None (a
    console-less Windows launch -- plain print() special-cases a None
    sys.stdout, but wrapping it in a Tee would have un-done that safety) or
    broken (EPIPE on a dead consumer) -- neither may ever break the caller;
    the line buffer is lock-guarded because Flask runs threaded=True and
    concurrent request handlers' writes would otherwise race the
    read-modify-write on _buf and lose lines; and unknown attribute reads
    (.encoding/.buffer/.fileno from libraries probing sys.stdout) delegate
    to the real stream instead of raising on the wrapper."""
    def __init__(self, real):
        self._real = real
        self._buf = ""
        self._lock = threading.Lock()

    def write(self, s):
        try:
            if self._real is not None:
                self._real.write(s)
        except Exception:
            pass   # a broken/absent real stream must never break the app
        with self._lock:
            self._buf += s
            while "\n" in self._buf:
                line, self._buf = self._buf.split("\n", 1)
                _flask_raw_log(line)
        return len(s)

    def flush(self):
        try:
            if self._real is not None:
                self._real.flush()
        except Exception:
            pass

    def isatty(self):
        return False

    def __getattr__(self, name):
        # .encoding/.buffer/.fileno/... -- delegate to the real stream so
        # libraries probing sys.stdout see the original's attributes.
        return getattr(self._real, name)

_FFMPEG_RING: list = []
_FFMPEG_SEQ = 0

def _ffmpeg_log(line):
    """Raw ffmpeg stderr ring, mirroring _YT_RING/_FLASK_RING's shape and
    locking exactly. Memory-only -- ffmpeg stderr can echo local file
    paths. Scoped to _run_video_encode's directly-spawned ffmpeg process
    only (not yt-dlp's internal postprocessing ffmpeg, and not the short
    synchronous probe calls). Displayed only when the console's ffmpeg
    toggle is on."""
    global _FFMPEG_SEQ
    with _LOG_RING_LOCK:
        _FFMPEG_SEQ += 1
        _FFMPEG_RING.append({"n": _FFMPEG_SEQ, "t": time.strftime("%H:%M:%S"), "m": line})
        if len(_FFMPEG_RING) > _LOG_RING_MAX:
            del _FFMPEG_RING[: len(_FFMPEG_RING) - _LOG_RING_MAX]

def _drain_ffmpeg_stderr(p):
    """Background thread: drains a spawned ffmpeg process's stderr into
    _ffmpeg_log line-by-line. stderr is binary (matching stdout, which
    _pump_encode_progress requires to stay binary) so lines are decoded
    manually here, same pattern as _pump_encode_progress's own manual
    decode. Must never raise -- mirrors _pump_encode_progress's
    established 'never raises' contract, since this runs as a daemon
    thread against a live subprocess (and, in tests, sometimes a bare
    mock object with no .stderr)."""
    try:
        if p.stderr is None:
            return
        for raw in iter(p.stderr.readline, b""):
            line = raw.decode("utf-8", "replace").rstrip()
            if not line:
                continue
            _ffmpeg_log(line)
    except Exception:
        pass

sys.stdout = _StdTee(sys.stdout)
sys.stderr = _StdTee(sys.stderr)

def _egm_log(msg):
    global _LOG_SEQ
    line = f"[EGM] {msg}"
    print(line)
    with _LOG_RING_LOCK:
        _LOG_SEQ += 1
        _LOG_RING.append({"n": _LOG_SEQ, "t": time.strftime("%H:%M:%S"), "m": str(msg)})
        if len(_LOG_RING) > _LOG_RING_MAX:
            del _LOG_RING[: len(_LOG_RING) - _LOG_RING_MAX]
    try:
        logp = get_data_dir() / "egm_debug.log"
        try:
            if logp.exists() and logp.stat().st_size > _DEBUG_LOG_MAX:
                logp.replace(logp.with_suffix(".log.old"))
        except OSError:
            pass
        with open(logp, "a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {line}\n")
    except Exception:
        pass   # logging must never break the app

HISTORY_FILE  = get_data_dir() / "egm_history.json"
SUBS_FILE     = get_data_dir() / "egm_subscriptions.json"

# ── Cookies: path to cookies.txt — managed via Settings UI ───────────────────
COOKIES_FILE = get_data_dir() / "cookies.txt"

_settings_cache: dict = {}
_settings_lock  = threading.Lock()

# ── i18n: supported locales ───────────────────────────────────────────────────────────────
# Single allowlist for every path a locale code can enter: OS auto-detect,
# /api/language/<code> file lookup, and /api/settings/save persistence.
# A code is validated against this tuple BEFORE it ever builds a file path.
SUPPORTED_LANGUAGES = ("en", "ar", "de", "es", "fr", "it", "ja", "nl", "pt", "ru")
LANGUAGES_DIR = Path(__file__).parent / "languages"

# ── SponsorBlock: category allowlist ──────────────────────────────────────────────────────
# Single allowlist for every path a category can enter: /api/settings/save (the global
# default), /api/subscriptions/update (per-channel override), and /api/download itself
# (whatever a request actually asks for gets validated against this before it's ever
# joined into a yt-dlp --sponsorblock-remove argument). Deliberately narrower than every
# category SponsorBlock/yt-dlp support -- poi_highlight and chapter are mark-only, not
# removable, so they're not offered at all; filler/interaction/music_offtopic/hook exist
# upstream but aren't exposed in this app's first pass.
SPONSORBLOCK_CATEGORIES = ("sponsor", "intro", "outro", "selfpromo")

def _clean_sponsorblock_categories(value) -> list:
    """Filter to only the allowed category strings, preserving order, deduping.
    Never trust client input directly into a subprocess argument list."""
    if not isinstance(value, list):
        return []
    seen = set()
    out = []
    for c in value:
        if isinstance(c, str) and c in SPONSORBLOCK_CATEGORIES and c not in seen:
            seen.add(c)
            out.append(c)
    return out

def _detect_os_language() -> str:
    """Map the OS locale to a supported language code; default to English."""
    code = ""
    try:
        if sys.platform == "win32":
            import ctypes
            import locale as _locale
            lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            code = _locale.windows_locale.get(lcid, "")
        else:
            import locale as _locale
            code = _locale.getlocale()[0] or ""
            # "C"/"POSIX" means no locale configured — fall back to the env vars.
            if code.lower() in ("", "c", "posix"):
                code = os.environ.get("LC_ALL") or os.environ.get("LANG") or ""
    except Exception:
        code = ""
    code = code.replace("-", "_").split("_")[0].lower()
    return code if code in SUPPORTED_LANGUAGES else "en"

def _get_language_setting(s: dict) -> str:
    """Return the persisted language. Resolution order: persisted setting >
    installer hand-off file (one-time, Windows NSIS writes it) > OS detect.
    The winning value is persisted; after that the saved setting always wins."""
    lang = s.get("language")
    if lang in SUPPORTED_LANGUAGES:
        return lang
    lang = _read_installer_language() or _detect_os_language()
    _save_settings({"language": lang})
    return lang

def _read_installer_language():
    """One-time hand-off from the installer: first-run-language.txt beside
    app.py. Contents are validated against SUPPORTED_LANGUAGES before being
    trusted; the file is deleted after any read attempt (valid or not)."""
    try:
        p = INSTALL_DIR / "first-run-language.txt"
        if not p.is_file():
            return None
        code = p.read_text(encoding="utf-8").strip().lower()
    except Exception:
        return None
    try:
        p.unlink()
    except Exception:
        pass
    return code if code in SUPPORTED_LANGUAGES else None

# ── History ────────────────────────────────────────────────────────────────────
_history_lock = threading.Lock()
_HISTORY_MAX  = 500  # soft cap on stored entries
THUMBNAILS_DIR = get_data_dir() / "thumbnails"
THUMBNAILS_DIR.mkdir(exist_ok=True)

def _keep_unreadable_copy(path):
    """A data file that cannot be read as expected is treated as empty and replaced at the next
    save. Keep a copy first (once) so a hand edit or a damaged file can still be recovered."""
    try:
        backup = path.with_name(path.name + ".unreadable")
        if path.exists() and not backup.exists():
            shutil.copy2(path, backup)
            _egm_log(f"{path.name} could not be read; a copy was kept as {backup.name}")
    except Exception:
        pass

def _load_history() -> list:
    try:
        if HISTORY_FILE.exists():
            data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
            if isinstance(data, list):
                items = [i for i in data if isinstance(i, dict)]
                if len(items) != len(data):
                    _keep_unreadable_copy(HISTORY_FILE)
                return items
            _keep_unreadable_copy(HISTORY_FILE)
    except Exception:
        _keep_unreadable_copy(HISTORY_FILE)
    return []

def _save_history(items: list):
    try:
        _atomic_write_text(HISTORY_FILE, json.dumps(items, indent=2), owner_only=True)
    except Exception as e:
        _egm_log(f"history save failed: {e}")

def _is_internal_host(host: str) -> bool:
    """Return True if host resolves to a loopback/private/link-local/reserved
    address. Thumbnail URLs come from extractor metadata (and are accepted from
    the /api/download caller), so a hostile value could otherwise make the
    backend fetch internal services (SSRF). Fail-closed: resolution failure → internal."""
    import ipaddress
    import socket
    if not host:
        return True
    try:
        infos = socket.getaddrinfo(host, None)
    except Exception:
        return True
    for info in infos:
        addr = info[4][0].split("%")[0]  # strip IPv6 zone id
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            return True
        if (ip.is_private or ip.is_loopback or ip.is_link_local
                or ip.is_reserved or ip.is_multicast or ip.is_unspecified
                or getattr(ip, "is_site_local", False)   # fec0::/10, the old private IPv6 range: is_private leaves it out
                or (getattr(ip, "ipv4_mapped", None) or ip) in ipaddress.ip_network("100.64.0.0/10")):   # shared range some VPNs use: neither private nor global to Python
            return True
    return False

def _text(value, default=""):
    """A request field that must be text. Anything else (a number, a list, null) reads as the
    default, so a wrong type gets the route's normal 400 instead of a 500."""
    return value if isinstance(value, str) else default

def _clamp_int(value, default, lo, hi):
    """Parse value to int and clamp to [lo, hi]; return default on bad/empty input.
    Prevents a malformed request field from raising and 500-ing the route."""
    try:
        return max(lo, min(int(value), hi))
    except (TypeError, ValueError):
        return default

_THUMB_CAP = 512_000  # 500 KB hard cap on thumbnail size

def _thumb_image_ext(data) -> str:
    """The file extension of a thumbnail picture, from its first bytes (strict magic bytes at exact
    offsets), or "" when the bytes are not a JPEG, PNG or WebP picture."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"RIFF") and len(data) >= 12 and data[8:12] == b"WEBP":
        return ".webp"
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    return ""

class _ThumbRedirects(urllib.request.HTTPRedirectHandler):
    """Each redirect of a thumbnail request is checked before it is followed: HTTPS only, and never
    to an internal address (an allowed host could 302 to one)."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        host = urllib.parse.urlparse(newurl).hostname or ""
        if not newurl.startswith("https://") or _is_internal_host(host):
            _sec_event(f"Thumbnail redirect rejected (not HTTPS or internal host): {host!r}")
            raise urllib.error.HTTPError(newurl, code, "redirect refused", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def _ytdlp_user_agent(headers_file) -> str:
    """The User-Agent yt-dlp sent for a download, from the http_headers it wrote with --print-to-file
    (the last line: a live recording that reconnects runs yt-dlp again). "" when it is not there."""
    try:
        lines = Path(headers_file).read_text(encoding="utf-8").splitlines()
        ua = json.loads(lines[-1]).get("User-Agent")
    except Exception:
        return ""
    return ua if isinstance(ua, str) and 0 < len(ua) <= 512 and ua.isprintable() else ""

def _fetch_thumbnail(url: str, user_agent: str) -> bytes:
    """Download a thumbnail picture, as yt-dlp did the download: with its user agent (never Python's
    own, so nothing is fetched without one). Returns its bytes, or b"" when it is refused or fails.
    Network only: the caller stores it with _attach_thumbnail, never while holding _history_lock."""
    if not url or not url.startswith("https://"):
        if url:
            _sec_event(f"Thumbnail URL rejected (non-HTTPS): scheme={url.split(':')[0]!r}")
        return b""
    if not user_agent:
        return b""
    # SSRF guard: never let a thumbnail URL point the backend at an internal host.
    _thumb_host = urllib.parse.urlparse(url).hostname or ""
    if _is_internal_host(_thumb_host):
        _sec_event(f"Thumbnail URL rejected (internal/unresolvable host): {_thumb_host!r}")
        return b""
    CAP = _THUMB_CAP
    try:
        req = urllib.request.build_opener(_ThumbRedirects).open(
            urllib.request.Request(url, headers={"User-Agent": user_agent}), timeout=HTTP_TIMEOUT_SHORT)
        # Re-check the FINAL host after any redirects — a whitelisted host could
        # 302 to an internal address (mirrors _safe_urlopen's redirect guard).
        final_host = urllib.parse.urlparse(req.url).hostname or ""
        if _is_internal_host(final_host):
            _sec_event(f"Thumbnail redirect rejected (internal host): {final_host!r}")
            req.close()
            return b""
        # Reject non-image responses before reading the body
        ctype = req.headers.get("Content-Type", "").split(";")[0].strip().lower()
        if ctype not in ("image/jpeg", "image/png", "image/webp"):
            req.close()
            return b""
        # Reject early if the server advertises a size over the cap.
        try:
            clen = int(req.headers.get("Content-Length", "0"))
        except (TypeError, ValueError):
            clen = 0
        if clen > CAP:
            req.close()
            return b""
        # Read one byte past the cap: if we get more than CAP the source lied about
        # (or omitted) its length, so reject rather than save a truncated image.
        data = req.read(CAP + 1)
        req.close()
        if len(data) > CAP or not _thumb_image_ext(data):
            return b""  # too big, or an unknown format: reject rather than mis-tag
        return data
    except Exception:
        return b""

def _attach_thumbnail(entry_id: str, data: bytes) -> bool:
    """Store a fetched picture as the thumbnail of history entry entry_id and name it in the entry.
    The picture is checked again here: a JPEG, PNG or WebP within the size cap, stored under the one
    name rule (entry id plus extension). The check of the entry and the write happen under
    _history_lock, so whatever order a finishing download and Clear History (or a delete, the 500
    entry cap, an import) run in, no entry names a picture that is gone and no picture is left
    without its entry: an entry that is gone by now gets no file."""
    ext = _thumb_image_ext(data) if isinstance(data, bytes) and len(data) <= _THUMB_CAP else ""
    name = f"{entry_id}{ext}"
    if not ext or not _re.fullmatch(r'[a-f0-9\-]{1,64}\.(jpg|png|webp)', name):
        return False
    with _history_lock:
        items = _load_history()
        entry = next((e for e in items if e.get("id") == entry_id), None)
        if entry is None or entry.get("thumbnail"):
            return False
        try:
            (THUMBNAILS_DIR / name).write_bytes(data)
        except Exception:
            return False
        entry["thumbnail"] = name
        _save_history(items)
    return True

# In the shell (EGM_ELECTRON) the picture of a finished download is fetched by Chromium in the shell's
# main process: the backend lists the entry here, names it in an X-EGM-Thumbnail header on the page's
# /api/status answer, gives the shell the URL and takes the bytes back (/api/history/<id>/thumbnail).
# When the shell cannot fetch it, or has not delivered it after _THUMB_WAIT seconds, or there is no
# shell, the backend fetches it itself (_fetch_thumbnail). entry id -> (url, yt-dlp's user agent),
# under _history_lock; whoever takes an entry out of it fetches or stores that picture.
_SHELL_FETCHES_THUMBNAILS = os.environ.get("EGM_ELECTRON") == "1"
_THUMB_WAIT = 30
_thumb_pending = {}

def _thumbnail_by_backend(entry_id):
    """The backend fetches the picture of entry_id itself, if it is still waited for."""
    with _history_lock:
        pending = _thumb_pending.pop(entry_id, None)
    if pending:
        data = _fetch_thumbnail(*pending)
        if data:
            _attach_thumbnail(entry_id, data)

def _remove_thumbnails_of(entries, keep=()):
    """Unlink the cached thumbnail of each history entry that is no longer kept, unless an entry in
    `keep` still names it (an imported list can name one picture twice). Only a name of the shape this
    app writes is touched (the rule the serve and delete routes use): an imported history file can set
    `thumbnail` to a path, or to something that is not text at all."""
    kept = {e.get("thumbnail") for e in keep if isinstance(e, dict) and isinstance(e.get("thumbnail"), str)}
    for e in entries:
        name = e.get("thumbnail") if isinstance(e, dict) else None
        if isinstance(name, str) and name not in kept and _re.fullmatch(r'[a-f0-9\-]{1,64}\.(jpg|png|webp)', name):
            try: (THUMBNAILS_DIR / name).unlink(missing_ok=True)
            except Exception: pass

def _append_history(job: dict, final_path):
    """Append a completed download to history JSON. Newest-first, capped at _HISTORY_MAX."""
    try:
        size_bytes = 0
        try: size_bytes = final_path.stat().st_size
        except Exception: pass
        entry_id = str(uuid.uuid4())
        # HTTPS only, and the characters _safe_thumb_url allows, whoever fetches it.
        raw = job.get("thumbnail", "")
        url = _safe_thumb_url(raw)
        if raw and not url.startswith("https://"):
            _sec_event(f"Thumbnail URL rejected (non-HTTPS or unsafe characters): scheme={str(raw).split(':')[0][:16]!r}")
        entry = {
            "id":           entry_id,
            "url":          job.get("url", ""),
            "title":        job.get("title", ""),
            "filename":     final_path.name,
            "format":       final_path.suffix.lstrip(".").lower(),
            "download_dir": str(final_path.parent),
            "file_path":    str(final_path),
            "size_bytes":   size_bytes,
            "completed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "thumbnail":    "",
        }
        with _history_lock:
            items = _load_history()
            items.insert(0, entry)
            dropped = items[_HISTORY_MAX:]
            items = items[:_HISTORY_MAX]
            _save_history(items)
            _remove_thumbnails_of(dropped, keep=items)
            if url.startswith("https://"):
                _thumb_pending[entry_id] = (url, job.get("user_agent", ""))
        # The picture is fetched after the entry is written and outside the lock; it is stored (and
        # named in the entry) only if the entry is still there by then.
        if url.startswith("https://"):
            if _SHELL_FETCHES_THUMBNAILS:
                job["thumb_pending"] = entry_id
                t = threading.Timer(_THUMB_WAIT, _thumbnail_by_backend, args=(entry_id,))
                t.daemon = True
                t.start()
            else:
                _thumbnail_by_backend(entry_id)
    except Exception:
        pass

def _load_settings() -> dict:
    global _settings_cache
    with _settings_lock:
        if not _settings_cache:
            _settings_cache = _read_settings_file()
        return dict(_settings_cache)

def _read_settings_file() -> dict:
    try:
        if not SETTINGS_FILE.exists():
            return {}
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    _keep_unreadable_copy(SETTINGS_FILE)
    return {}

def _save_settings(data: dict):
    global _settings_cache
    with _settings_lock:
        try:
            if not _settings_cache:
                # Not read yet (or empty): read it now, or this save would write only the new
                # keys and drop every other setting in the file.
                _settings_cache = _read_settings_file()
            _settings_cache.update(data)
            _atomic_write_text(SETTINGS_FILE, json.dumps(_settings_cache, indent=2), owner_only=True)
        except Exception as e:
            # Don't crash the request, but make a failed persist diagnosable —
            # previously swallowed silently, so a lost-settings report had no trail.
            _egm_log(f"settings save failed: {e}")

def _get_last_folder() -> str:
    return _load_settings().get("last_folder", "")

# ── Subscriptions data ────────────────────────────────────────────────────────
_subs_cache = None
_subs_lock  = threading.Lock()

def _load_subscriptions_unlocked() -> list:
    global _subs_cache
    if _subs_cache is None:
        try:
            data = json.loads(SUBS_FILE.read_text(encoding="utf-8")) if SUBS_FILE.exists() else {}
            subs = data.get("subscriptions", []) if isinstance(data, dict) else None
            if not isinstance(subs, list):
                _keep_unreadable_copy(SUBS_FILE)
                subs = []
            _subs_cache = [s for s in subs if isinstance(s, dict)]
            if len(_subs_cache) != len(subs):
                _keep_unreadable_copy(SUBS_FILE)
        except Exception:
            _keep_unreadable_copy(SUBS_FILE)
            _subs_cache = []
        # Backfill defaults for records written before a field existed -- .get(key,
        # default) at read time, same spirit as _load_settings()'s per-key defaults,
        # just applied per-record since subscriptions are a list of independent objects.
        # Non-destructive: the file on disk is untouched until something else saves it.
        for _s in _subs_cache:
            _s.setdefault("sponsorblock_enabled", False)
            _s.setdefault("sponsorblock_categories", [])
    return list(_subs_cache)

def _save_subscriptions_unlocked(subs: list):
    global _subs_cache
    _subs_cache = subs
    _atomic_write_text(SUBS_FILE, json.dumps({"subscriptions": subs}, indent=2), owner_only=True)

def _load_subscriptions() -> list:
    with _subs_lock:
        return _load_subscriptions_unlocked()

def _save_subscriptions(subs: list):
    with _subs_lock:
        _save_subscriptions_unlocked(subs)

class _AbortMutation(Exception):
    """Raised inside a _mutate_subscriptions callback to abort WITHOUT saving
    (e.g. a validation failure). Its .result is returned to the caller."""
    def __init__(self, result):
        self.result = result

def _mutate_subscriptions(fn):
    """Atomic read-modify-write of the subscriptions list under a single lock
    hold. The server is multi-threaded, so concurrent writers would otherwise
    clobber each other (each previously did load -> modify -> save with the lock
    released in between, losing updates). fn(subs) mutates a private deep copy in
    place; the change is committed (cache + file) only if fn returns normally.
    Raise _AbortMutation(result) to abort without saving. NEVER run slow work
    (yt-dlp) inside fn — do that first, then merge the result here."""
    with _subs_lock:
        subs = copy.deepcopy(_load_subscriptions_unlocked())
        try:
            result = fn(subs)
        except _AbortMutation as a:
            return a.result
        _save_subscriptions_unlocked(subs)
        return result

jobs: dict = {}
_jobs_lock = threading.Lock()

# ── Active process registry — used to kill yt-dlp+ffmpeg trees on cancel/quit ─
# Maps job_id → proc. Maintained by run_download; cleared when proc exits.
_active_procs: dict = {}
_active_procs_lock  = threading.Lock()

# ── Concurrency backstop — server-side download limit ──────────────────────────
# The client paces downloads, but the server must self-protect: a misbehaving
# or future bulk-fetch — can spawn unbounded yt-dlp/ffmpeg process trees and
# exhaust the machine. Set above the UI max so it never affects normal use.
_MAX_CONCURRENT_DOWNLOADS = 24
_download_sem = threading.BoundedSemaphore(_MAX_CONCURRENT_DOWNLOADS)

# Guard the check-and-start of the singleton update / deno-install workers so two
# near-simultaneous requests can't both spawn a worker (TOCTOU on "running").
_update_lock       = threading.Lock()
_deno_install_lock = threading.Lock()

# ── Jobs cleanup — remove stale completed entries after ~10 minutes ───────────
def _jobs_cleanup_worker():
    """Background thread: sweep jobs dict every 60s and evict entries that
    have been in a terminal state for over 10 minutes. Prevents unbounded
    growth during long playlist sessions."""
    TERMINAL = {"done", "error", "cancelled"}
    MAX_AGE  = 600  # seconds
    while True:
        time.sleep(60)
        now = time.time()
        with _jobs_lock:
            stale = [jid for jid, j in list(jobs.items())
                     if j.get("status") in TERMINAL
                     and now - j.get("_finished_at", now) > MAX_AGE]
            for jid in stale:
                jobs.pop(jid, None)

threading.Thread(target=_jobs_cleanup_worker, daemon=True, name="jobs-cleanup").start()

# ── Friendly error messages ───────────────────────────────────────────────────
_ERROR_MAP = [
    # (pattern, code) — codes resolve to download.error.{code} locale keys in
    # the UI, with the raw text as fallback for anything unclassified. The
    # long-form guidance that used to live here as hardcoded English now lives
    # in the locale files (download.error.no_formats etc.), where the translator
    # translates it.
    (_re.compile(r"Sign in to confirm|\bbot\b|login required",            _re.I), "login"),
    (_re.compile(r"Private video",                                     _re.I), "private"),
    (_re.compile(r"Video unavailable|has been removed|no longer",     _re.I), "unavailable"),
    (_re.compile(r"Requested format is not available|format.*not.*available", _re.I), "format"),
    (_re.compile(r"Unable to extract|Could not extract",              _re.I), "extract"),
    (_re.compile(r"HTTP Error 403",                                    _re.I), "403"),
    (_re.compile(r"HTTP Error 404",                                    _re.I), "404"),
    (_re.compile(r"HTTP Error 429|Too many requests",                 _re.I), "429"),
    (_re.compile(r"This live event will begin|premiere",              _re.I), "premiere"),
    (_re.compile(r"members.only|membership required",                 _re.I), "members"),
    (_re.compile(r"No video formats found|No formats found",          _re.I), "no_formats"),
    (_re.compile(r"available in your country|not available in your region|geo.restricted|geo.blocked", _re.I), "region"),
    (_re.compile(r"getaddrinfo|Errno 1[01]\b|Network is unreachable|Connection (refused|reset|timed out)|Temporary failure in name resolution", _re.I), "network"),
]

def _classify_error(raw: str):
    """Stable error code for a raw yt-dlp/exception string, or None if the
    error doesn't match any known class (UI then shows the raw text)."""
    for pattern, code in _ERROR_MAP:
        if pattern.search(raw or ""):
            return code
    return None

def _kill_proc(proc: subprocess.Popen) -> None:
    """Kill a yt-dlp process and its entire child tree (including ffmpeg).
    On Windows uses taskkill /F /T which traverses the process tree.
    On other platforms falls back to proc.kill() (Unix signals propagate via
    process groups when yt-dlp is not detached, which is our case)."""
    if proc is None:
        return
    try:
        if sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True, creationflags=_NO_WINDOW
            )
        else:
            proc.kill()
    except Exception:
        pass

# ── The Pythons this backend starts (yt-dlp, pip, the small -c checks) ─────────
# Started the way the backend itself was. Packaged, the shell starts it with python -E -s: no PYTHON
# variable, no user site folder and, on Windows, none of the PythonPath registry entries of an installed
# Python 3.11. -E is not inherited, and -E alone would open the user site folder again (it ignores
# PYTHONNOUSERSITE), so a backend started with -E gives its own Pythons -E -s too. From source and in the
# tests the backend runs without -E and the command lines stay as they were. Every command starts here.
_PY_CMD = [sys.executable, "-E", "-s"] if sys.flags.ignore_environment else [sys.executable]

# ── No console window on Windows ──────────────────────────────────────────────
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

def _run(*cmd, timeout=None, **kw):
    return subprocess.run(list(cmd), capture_output=True, text=True,
                          encoding="utf-8", errors="replace",
                          timeout=timeout, creationflags=_NO_WINDOW, **kw)

def _popen(*cmd, **kw):
    return subprocess.Popen(list(cmd), creationflags=_NO_WINDOW, **kw)

def _pip_env() -> dict:
    """Environment for every pip run: none of the person's PIP_ variables, no pip config file and
    no pip cache. --isolated and --no-cache-dir cover the pip we start, but a source build (the
    yt-dlp nightly) starts a second pip for its build requirements without either flag. That pip
    inherits this environment, so it reads none of them either."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PIP_")}
    env["PIP_CONFIG_FILE"] = os.devnull
    env["PIP_NO_CACHE_DIR"] = "1"
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    return env

def _yt_env() -> dict:
    """Environment for yt-dlp subprocesses.
    Injects the bundled deno.exe path so bgutil-ytdlp-pot-provider can find it.
    Only set when deno is actually installed — avoids bgutil attempting token
    generation and failing when deno is absent."""
    env = os.environ.copy()
    if DENO_EXE.exists():
        env["DENO"] = str(DENO_EXE)
    return env

def _run_yt(*cmd, timeout=None, **kw):
    """subprocess.run with yt-dlp environment (DENO injected if available)."""
    return subprocess.run(list(cmd), capture_output=True, text=True,
                          encoding="utf-8", errors="replace",
                          env=_yt_env(), timeout=timeout,
                          creationflags=_NO_WINDOW, **kw)

def _popen_yt(*cmd, **kw):
    """subprocess.Popen with yt-dlp environment (DENO injected if available)."""
    return subprocess.Popen(list(cmd), env=_yt_env(),
                            creationflags=_NO_WINDOW, **kw)

# ── ffmpeg: auto-download on first run ────────────────────────────────────────
FFMPEG_URL_NIGHTLY = ("https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/"
                     "ffmpeg-master-latest-win64-gpl.zip")
FFMPEG_URL_STABLE  = ("https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/"
                      "ffmpeg-n8.1-latest-win64-gpl-8.1.zip")

def _get_ffmpeg_url():
    ch = _load_settings().get("ffmpeg_channel", "stable")
    return FFMPEG_URL_NIGHTLY if ch == "nightly" else FFMPEG_URL_STABLE

# Keep FFMPEG_URL as the default for ensure_ffmpeg (first-run uses stable)
FFMPEG_URL = FFMPEG_URL_STABLE
FFMPEG_TAG_FILE = FFMPEG_DIR / "build_tag.txt"

# ── Deno: bundled JS runtime required for YouTube (no admin, no PATH needed) ──
DENO_DIR     = BASE_DIR / "runtime"
DENO_EXE     = DENO_DIR / "deno.exe"
# Direct zip URL — single deno.exe, no installer, no UAC required
DENO_ZIP_URL = ("https://github.com/denoland/deno/releases/latest/download/"
                "deno-x86_64-pc-windows-msvc.zip")

def ensure_ffmpeg():
    shutil.rmtree(FFMPEG_DIR / "_staging", ignore_errors=True)   # left by a run that was killed
    if (FFMPEG_DIR / "ffmpeg.exe").exists() and (FFMPEG_DIR / "ffprobe.exe").exists():
        _egm_log("ffmpeg ready.")
        return True
    _egm_log("Downloading ffmpeg (first run only)...")
    FFMPEG_DIR.mkdir(exist_ok=True)
    tmp = FFMPEG_DIR / "ffmpeg_tmp.zip"
    try:
        ffmpeg_url = _get_ffmpeg_url()
        req = urllib.request.Request(ffmpeg_url, headers={"User-Agent": "EGM-Downloader"})
        with _safe_urlopen(req, HTTP_TIMEOUT_LONG) as r, open(tmp, "wb") as f:
            shutil.copyfileobj(r, f)
        ok, msg = _verify_upstream_checksum(tmp, "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/checksums.sha256", os.path.basename(ffmpeg_url))
        _egm_log(f"{msg}")
        if not ok:
            tmp.unlink(missing_ok=True)
            return
        stage = _ffmpeg_stage()
        with zipfile.ZipFile(tmp, "r") as z:
            for m in z.namelist():
                # Zip slip guard: skip any entry with path traversal or absolute path
                if ".." in m.replace("\\", "/").split("/") or m.startswith(("/", "\\")):
                    continue
                fn = Path(m).name
                if fn in ("ffmpeg.exe", "ffprobe.exe"):
                    with z.open(m) as src, open(stage / fn, "wb") as dst:
                        shutil.copyfileobj(src, dst)
        _place_ffmpeg(stage)
        tmp.unlink(missing_ok=True)
        try: FFMPEG_TAG_FILE.write_text(_get_latest_ffmpeg_tag() + " · " + _load_settings().get("ffmpeg_channel", "stable"))
        except Exception: pass
        _egm_log("ffmpeg ready.")
        return True
    except Exception as e:
        _egm_log(f"ffmpeg download failed: {e}")
        try: tmp.unlink(missing_ok=True)
        except Exception: pass
        shutil.rmtree(FFMPEG_DIR / "_staging", ignore_errors=True)
        return False

def _ffmpeg_stage():
    """An empty folder inside ffmpeg_bin to unpack into. ffmpeg and ffprobe move to their final
    names only once both are complete (_place_ffmpeg), so a failure part way (a full disk, a
    kill) never leaves a half written binary that the next start takes as installed."""
    stage = FFMPEG_DIR / "_staging"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True, exist_ok=True)
    return stage

def _place_ffmpeg(stage):
    for f in sorted(stage.iterdir()):
        os.replace(f, FFMPEG_DIR / f.name)
    shutil.rmtree(stage, ignore_errors=True)

def _ffmpeg_args():
    return ["--ffmpeg-location", str(FFMPEG_DIR)]


def _deno_args():
    """Return --js-runtimes flag pointing at bundled deno.exe, or [] if not installed."""
    if DENO_EXE.exists():
        return ["--js-runtimes", f"deno:{DENO_EXE}"]
    return []

def _get_deno_version() -> str:
    """Read version from deno.exe directly — no PATH dependency."""
    if not DENO_EXE.exists():
        return "not installed"
    try:
        r = _run(str(DENO_EXE), "--version", timeout=10)
        # Output: "deno 2.x.x ..."
        line = r.stdout.splitlines()[0] if r.stdout else ""
        parts = line.split()
        return parts[1] if len(parts) >= 2 else "unknown"
    except Exception:
        return "unknown"

def _cookies_args() -> list:
    """Return --cookies flag if cookies.txt exists and is non-empty, else []."""
    if COOKIES_FILE.exists() and COOKIES_FILE.stat().st_size > 0:
        return ["--cookies", str(COOKIES_FILE)]
    return []

def _bgutil_args() -> list:
    """When deno is absent, tell yt-dlp never to fetch PO Tokens — prevents
    bgutil from attempting token generation and failing silently, which can
    corrupt the format list and cause 'Requested format is not available'.
    When deno IS present, bgutil generates tokens automatically; no extra args needed."""
    if not DENO_EXE.exists():
        return ["--extractor-args", "youtube:fetch_pot=never"]
    return []

def _ytdlp(*extra, timeout=None):
    return _run_yt(*_PY_CMD, "-m", "yt_dlp", "--ignore-config",
                   "--remote-components", "ejs:github",
                   *_ffmpeg_args(), *_deno_args(), *_cookies_args(),
                   *_bgutil_args(), *extra, timeout=timeout)

# ── Helpers ────────────────────────────────────────────────────────────────────
def _safe_thumb_url(url) -> str:
    """Validate thumbnail URL — reject chars that could break out of a CSS url()
    or style attribute context. Rejecting ')' is context-independent: safe
    regardless of whether the interpolation is quoted or unquoted.
    Note: only validates scheme + chars; internal-host SSRF guard is applied
    at download time via _fetch_thumbnail (Phase 3)."""
    if not url or not isinstance(url, str):
        return ""
    url = url.strip()
    # Must be http(s), no breakout chars (quotes, parens, spaces, angle brackets)
    if not url.startswith(("https://", "http://")) or any(c in url for c in ('"', "'", ' ', '<', '>', '(', ')')):
        return ""
    return url

def _thumb_candidates(info, limit=8):
    """Thumbnail URLs for the page to try in order: the one yt-dlp chose first,
    then its other entries, best first. Some live streams point at an image
    that does not exist yet, so the page needs a next one to try. https only
    (the page's CSP allows https images only) and the same breakout character
    checks as _safe_thumb_url."""
    urls = []
    for cand in [info.get("thumbnail")] + [t.get("url") for t in reversed(info.get("thumbnails") or []) if isinstance(t, dict)]:
        u = _safe_thumb_url(cand)
        if u.startswith("https://") and u not in urls:
            urls.append(u)
            if len(urls) >= limit:
                break
    return urls

_VIDEO_ID_RE = _re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")

def _safe_video_id(vid) -> str:
    """Validate a video id from yt-dlp metadata before storing it. Allowlist
    covers YouTube ids ([A-Za-z0-9_-]) plus '.' and ':' used by some other
    extractors; rejects quotes/spaces/HTML chars that could break out of an
    attribute context when the id is interpolated in subscriptions.html."""
    if not vid or not isinstance(vid, str):
        return ""
    return vid if _VIDEO_ID_RE.fullmatch(vid) else ""

_SYSTEM_ROOTS = ("/etc", "/bin", "/sbin", "/usr/bin", "/usr/sbin", "/boot",
                 "/sys", "/proc",
                 "C:\\Windows", "C:\\Program Files", "C:\\Program Files (x86)",
                 "C:\\System32")

def _validate_download_dir(dl_dir):
    """Validate a download directory. Returns (ok, resolved_path_str, error).

    1. RESOLVE first (collapses '..', follows symlinks) so the system-root check
       can't be bypassed via 'C:\\Users\\..\\Windows' or a symlinked folder.
    2. Boundary-aware system-root check on the RESOLVED path — '/etc/x' is
       rejected but '/etcetera' is fine (the old prefix match got this wrong,
       which is also why 'Program Files (x86)' is now listed explicitly).
    3. Reachability + writability probe on the deepest EXISTING ancestor (the
       directory itself may not exist yet — run_download creates it). Catches
       unplugged drives, read-only mounts and permission errors up front with a
       clear message instead of a mid-download worker failure. os.access is a
       best-effort probe (Windows ACLs may not be fully reflected); the worker's
       mkdir remains the final arbiter.

    Also used by subscriptions per-channel download folders (Phase 3).
    """
    if not dl_dir or not isinstance(dl_dir, str) or not dl_dir.strip():
        return False, "", "No download directory provided."
    if not Path(os.path.expanduser(dl_dir)).is_absolute():
        # A relative path (or a Windows path read on mac or linux) would resolve under the
        # app's own working directory and be accepted.
        return False, "", "Download directory must be a full path."
    try:
        p = Path(dl_dir).expanduser().resolve()
    except (OSError, RuntimeError, ValueError):
        return False, "", "Invalid download directory path."
    rs = str(p).replace("\\", "/").rstrip("/").lower()
    for root in _SYSTEM_ROOTS:
        rn = root.replace("\\", "/").rstrip("/").lower()
        if rs == rn or rs.startswith(rn + "/"):
            return False, "", (f"Download directory '{dl_dir}' resolves to a system "
                               "path. Please choose a different folder.")
    probe = p
    while not probe.exists():
        if probe.parent == probe:
            break
        probe = probe.parent
    if not probe.exists():
        return False, "", (f"Download directory '{dl_dir}' is not reachable "
                           "(drive disconnected?). Please choose a different folder.")
    if not probe.is_dir():
        return False, "", f"'{dl_dir}' is not a valid folder location."
    if not os.access(str(probe), os.W_OK):
        return False, "", (f"Download directory '{dl_dir}' is not writable. "
                           "Please choose a different folder.")
    return True, str(p), ""

def _safe_filename(title: str, ext: str) -> str:
    safe = "".join(c for c in title if c not in r'\/:\*?"<>|').strip()[:120].strip()
    # 120 characters can be far more than the 255 bytes a Linux or Mac file name may hold (three
    # bytes a character in Japanese or Chinese, four for an emoji): cut by bytes too, on a
    # character boundary, leaving room for " (n)" and the extension.
    safe = safe.encode("utf-8")[:200].decode("utf-8", "ignore").strip()
    return f"{safe}{ext}" if safe else f"download{ext}"

def _build_formats(info):
    best, best_hdr = {}, {}
    for f in info.get("formats", []):
        h = f.get("height")
        if not h or (f.get("vcodec", "none") or "none") == "none": continue
        tbr = f.get("tbr") or 0
        dr = str(f.get("dynamic_range") or "").upper()
        if dr and dr != "SDR":
            # Any non-SDR range (HDR10/HDR10+/HLG/DV) gets the HDR-row treatment:
            # MKV container, no H.264/upscale re-encode. Bucketing DV/HLG as SDR
            # would let a higher-bitrate DV/HLG stream DISPLACE the real SDR entry
            # at its height — the compat pass would then transcode it to SDR H.264
            # with no tone-mapping: the classic washed/green output.
            if h not in best_hdr or tbr > (best_hdr[h].get("tbr") or 0): best_hdr[h] = f
        elif h not in best or tbr > (best[h].get("tbr") or 0):
            best[h] = f
    entries = [{"id": f["format_id"], "label": f"{h}p", "height": h,
                "has_audio": (f.get("acodec","none") or "none") != "none",
                "acodec": f.get("acodec") or ""}
               for h, f in best.items()]
    entries += [{"id": f["format_id"], "label": f"{h}p", "height": h, "hdr": True,
                 "has_audio": (f.get("acodec","none") or "none") != "none",
                 "acodec": f.get("acodec") or ""}
                for h, f in best_hdr.items()]
    # SDR first at each height, HDR beneath it
    return sorted(entries, key=lambda x: (-x["height"], x.get("hdr", False)))

def _build_audio_formats(info):
    seen, audio = set(), []
    for f in info.get("formats", []):
        if (f.get("vcodec","none") or "none") != "none": continue
        if (f.get("acodec","none") or "none") == "none": continue
        abr = f.get("abr") or f.get("tbr") or 0
        key = round(abr / 10) * 10
        if key in seen: continue
        seen.add(key)
        audio.append({"id": f["format_id"], "label": f"{int(abr)}kbps" if abr else "unknown", "abr": abr})
    return sorted(audio, key=lambda x: x["abr"], reverse=True)

# ── First-run ffmpeg setup: remember how it ended ─────────────────────────────
# A download that starts before ffmpeg is in place waits for it. When the setup thread has ended
# and ffmpeg is still not there (offline, a failed checksum), waiting cannot help: it only runs at
# start. The waiting downloads then end at once, with a message that says what to do.
_ffmpeg_first_run = {"finished": False}

def _setup_ffmpeg_at_start():
    try:
        ensure_ffmpeg()
    finally:
        _ffmpeg_first_run["finished"] = True

# ── Download worker ────────────────────────────────────────────────────────────
def _run_download_slot(job_id, *rest):
    """Hold a concurrency slot for the whole download and wait out first-run ffmpeg.
    The backstop bounds concurrent process trees regardless of client pacing; the
    ffmpeg wait means a download started before first-run setup finishes just stays
    'queued' until ffmpeg is ready, instead of the endpoint rejecting it."""
    _download_sem.acquire()
    try:
        job = jobs.get(job_id)
        if not job:
            return
        if job.get("cancelled"):
            job["status"] = "cancelled"; job["_finished_at"] = time.time()
            return
        ff = FFMPEG_DIR / "ffmpeg.exe"
        if not ff.exists():
            waited = 0
            while not ff.exists() and waited < 180:
                if job.get("cancelled"):
                    job["status"] = "cancelled"; job["_finished_at"] = time.time()
                    return
                if _ffmpeg_first_run["finished"] and not ff.exists():
                    job["status"] = "error"
                    job["error"]  = "ffmpeg could not be downloaded. Check your internet connection and restart the app, or open Advanced → Plugins, click Check for Updates, and then Install Updates."
                    job["error_code"] = "ffmpeg_failed"
                    job["_finished_at"] = time.time()
                    return
                time.sleep(1); waited += 1
            if not ff.exists():
                job["status"] = "error"
                job["error"]  = "ffmpeg is still being set up. Please try again in a moment."
                job["error_code"] = "ffmpeg_installing"
                job["_finished_at"] = time.time()
                return
        try:
            run_download(job_id, *rest)
        except Exception as e:
            # Anything raised before run_download's own error handling used to end this thread
            # with the job still "queued": Cancel could not end it and it never left the list.
            _egm_log(f"download worker failed: {type(e).__name__}: {e}")
            if job.get("proc"):
                _kill_proc(job["proc"])
            if job.get("status") not in ("done", "error", "cancelled"):
                job["status"] = "cancelled" if job.get("cancelled") else "error"
                job.setdefault("error", f"The download could not start ({type(e).__name__}). Please try again.")
                job["_finished_at"] = time.time()
    finally:
        _download_sem.release()


# ── Hardware-accelerated H.264 / H.265 encode (auto-detect, safe fallback) ───
# One entry per codec ("h264", "hevc"): a GPU can encode H.264 and not HEVC
# (older NVENC generations), so an HEVC probe or encode that fails must not
# take the H.264 encoder down with it.
_HW_ENCODER_CACHE = {}

def _log_hw_probe_failure(name, text):
    """Routes a failed hardware-encoder probe's output into the ffmpeg ring
    (visible under the Diagnostics ffmpeg toggle) instead of discarding it.
    Previously the probe's stderr went nowhere -- when hardware encoding
    silently fails and the app falls back to libx264 or libx265, this was the single
    most useful diagnostic for a hardware-encoding support case, and it was
    unavailable. Prefixed per-candidate so multiple probe failures in one
    session stay distinguishable."""
    if not text:
        return
    for line in str(text).splitlines():
        line = line.strip()
        if line:
            _ffmpeg_log(f"[hw-probe:{name}] {line}")

def _detect_hw_encoder(codec="h264"):
    """Probe the hardware encoders for `codec` ("h264" or "hevc") with a tiny test
    encode and cache the winner. Presence in `ffmpeg -encoders` is NOT enough — the
    probe proves the GPU and driver actually work. Anything failing the probe falls
    back to the software encoder (libx264 / libx265)."""
    cached = _HW_ENCODER_CACHE.get(codec)
    if cached is not None:
        return cached
    ffmpeg = FFMPEG_DIR / "ffmpeg.exe"
    candidates = {
        "h264": [
            ("h264_nvenc", ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "23", "-b:v", "0"]),
            ("h264_qsv",   ["-c:v", "h264_qsv", "-preset", "veryfast", "-global_quality", "23"]),
            ("h264_amf",   ["-c:v", "h264_amf", "-quality", "balanced", "-rc", "cqp", "-qp_i", "22", "-qp_p", "24"]),
        ],
        # Same settings as H.264, on each encoder's HEVC version.
        "hevc": [
            ("hevc_nvenc", ["-c:v", "hevc_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "23", "-b:v", "0"]),
            ("hevc_qsv",   ["-c:v", "hevc_qsv", "-preset", "veryfast", "-global_quality", "23"]),
            ("hevc_amf",   ["-c:v", "hevc_amf", "-quality", "balanced", "-rc", "cqp", "-qp_i", "22", "-qp_p", "24"]),
        ],
    }[codec]
    for name, args in candidates:
        try:
            r = _run(str(ffmpeg), "-v", "error",
                     "-f", "lavfi", "-i", "color=black:size=256x256:duration=0.2:rate=10",
                     *args, "-frames:v", "3", "-f", "null", "-", timeout=20)
            if r.returncode == 0:
                _egm_log(f"hardware encoder available: {name}")
                _HW_ENCODER_CACHE[codec] = (name, list(args))
                return _HW_ENCODER_CACHE[codec]
            _log_hw_probe_failure(name, r.stderr)
        except Exception as e:
            _log_hw_probe_failure(name, str(e))
    _HW_ENCODER_CACHE[codec] = (None, None)
    return _HW_ENCODER_CACHE[codec]


# Cap concurrent hardware encodes. Consumer NVENC drivers hard-limit concurrent
# encode sessions (3-8 depending on driver generation); QSV/AMF/VideoToolbox
# also degrade under heavy parallelism. With up to 24 concurrent jobs, sessions
# beyond the cap would fail at init and demote the cache -- turning one busy
# burst into CPU-only encodes until restart. "Busy" is not "broken": jobs that
# can't get a slot use the software encoder for that one encode and leave the
# cache alone. One cap for both codecs: H.264 and HEVC sessions share the GPU.
_HW_ENCODE_SLOTS = threading.BoundedSemaphore(2)



def _media_duration_s(ffprobe, path):
    """Duration in seconds via ffprobe, or None. Used to turn ffmpeg -progress
    time positions into a percentage for the converting card."""
    try:
        r = _run(str(ffprobe), "-v", "error", "-show_entries", "format=duration",
                 "-of", "csv=p=0", str(path), timeout=30)
        d = float((r.stdout or "").strip())
        return d if d > 0 else None
    except Exception:
        return None


def _pump_encode_progress(proc, job, duration_s):
    """Reader for ffmpeg -progress pipe:1 (key=value lines on stdout).
    Updates job["progress"] 0-100 while the encode runs. Daemon-threaded by the
    caller; exits when the pipe closes. Never raises."""
    announced = False
    try:
        for raw in iter(proc.stdout.readline, b""):
            line = raw.decode("utf-8", "replace").strip()
            us = None
            if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
                try:
                    us = int(line.split("=", 1)[1])
                except ValueError:
                    us = None   # ffmpeg emits "N/A" before the first frame
            elif line.startswith("out_time="):
                # fallback for builds emitting only HH:MM:SS.micro
                try:
                    hh, mm, ss = line.split("=", 1)[1].split(":")
                    us = int((int(hh) * 3600 + int(mm) * 60 + float(ss)) * 1_000_000)
                except (ValueError, IndexError):
                    us = None
            elif line.startswith("progress=end"):
                job["progress"] = 100
                continue
            if us is not None and duration_s:
                if not announced:
                    _egm_log("encode progress reporting active")
                    announced = True
                pct = max(0.0, min(99.0, us / 1_000_000 / duration_s * 100))
                job["progress"] = round(pct, 1)
    except Exception:
        pass


def _run_video_encode(job_id, job, ffmpeg, in_path, tmp, level=None, vf=None, ffprobe=None, codec="h264"):
    """Shared encode step for the H.264/H.265/upscale passes: hardware encoder when one
    probes healthy for `codec`, automatic software retry (libx264 / libx265) and cache
    demotion if it fails. H.265 output is tagged hvc1, which Apple players need."""
    if codec == "hevc":
        sw_name = "libx265"
        sw = ["-c:v", "libx265", "-preset", "veryfast", "-crf", "28"]
        tag = ["-tag:v", "hvc1"]
    else:
        sw_name = "libx264"
        sw = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
              "-profile:v", "high", "-level", level]
        tag = []
    hw_name, hw_args = _detect_hw_encoder(codec)
    # Non-blocking: over-cap jobs take the software path this once,
    # without demoting the cache -- the GPU is busy, not broken.
    hw_slot = bool(hw_name) and _HW_ENCODE_SLOTS.acquire(blocking=False)
    duration_s = _media_duration_s(ffprobe, in_path) if ffprobe else None
    try:
        for attempt, codec_args in ([(hw_name, hw_args)] if (hw_name and hw_slot) else []) + [(sw_name, sw)]:
            if job.get("cancelled"):      # pressed while ffprobe or the previous attempt ran
                return False
            job["encoder"] = attempt   # surfaced in the converting badge
            cmd = [str(ffmpeg), "-y", "-i", in_path, "-map", "0:v:0", "-map", "0:a:0?"]
            if vf:
                cmd += ["-vf", vf]
            cmd += codec_args + tag + ["-pix_fmt", "yuv420p",
                                       "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                                       "-progress", "pipe:1", "-nostats", tmp]
            # NOTE: stdout must stay binary -- _pump_encode_progress does its
            # own manual bytes.decode() on -progress pipe:1 lines. text=True
            # on Popen would apply to stdout too, breaking that. So stderr
            # is also left binary and decoded manually in
            # _drain_ffmpeg_stderr instead.
            proc = _popen(*cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            job["proc"] = proc
            with _active_procs_lock:
                _active_procs[job_id] = proc
            threading.Thread(target=_pump_encode_progress,
                             args=(proc, job, duration_s), daemon=True).start()
            threading.Thread(target=_drain_ffmpeg_stderr,
                             args=(proc,), daemon=True).start()
            proc.wait()
            job["proc"] = None
            with _active_procs_lock:
                _active_procs.pop(job_id, None)
            if job.get("cancelled"):
                for _ in range(6):   # killed ffmpeg may hold the handle briefly
                    try:
                        os.remove(tmp); break
                    except FileNotFoundError:
                        break
                    except OSError:
                        time.sleep(0.5)
                return False
            if proc.returncode == 0 and os.path.exists(tmp) and os.path.getsize(tmp) > 0:
                return True
            try: os.remove(tmp)
            except Exception: pass
            if attempt != sw_name:
                _egm_log(f"{attempt} encode failed — retrying with {sw_name}")
                _HW_ENCODER_CACHE[codec] = (None, None)   # stop offering a broken encoder
            else:
                return False
        return False

    finally:
        if hw_slot:
            _HW_ENCODE_SLOTS.release()

def _tag_hvc1(ffmpeg, path):
    """Sets an H.265 MP4's video tag to hvc1 with a stream copy (no reencode): Apple
    players do not open HEVC tagged hev1. Keeps every track and leaves data streams
    out, like the live recording cut. On any failure the file stays as it was."""
    tmp = f"{path}.hvc1.mp4"
    why = ""
    try:
        res = _run(str(ffmpeg), "-v", "error", "-y", "-i", path, "-map", "0", "-dn",
                   "-c", "copy", "-tag:v:0", "hvc1", "-movflags", "+faststart", tmp,
                   timeout=600 + os.path.getsize(path) // (2 * 1024 * 1024))
        if res.returncode == 0 and os.path.exists(tmp) and os.path.getsize(tmp) > 0:
            os.replace(tmp, path)
            return True
        why = f"ffmpeg exit {res.returncode}" if res.returncode else "empty output"
    except Exception as e:
        why = type(e).__name__
    try: os.remove(tmp)
    except OSError: pass
    _egm_log(f"hvc1 tag copy failed ({why}), the file keeps its tag")
    return False

def _ensure_codec(job_id, path, job, codec="h264"):
    """Universal MP4: "MP4 · H.264" (Max compatibility, codec "h264") and "MP4 · H.265"
    (codec "hevc"). If the downloaded video is not already in that codec, transcode it
    (yuv420p) + AAC with +faststart; H.264 is High@4.0 so it plays on any device. Files
    already in the codec are not reencoded (no quality loss); an H.265 file tagged hev1
    only gets its tag set to hvc1 by a stream copy. Defensive — on any failure it
    returns the original file, so a download is never lost."""
    path = str(path)
    hevc = (codec == "hevc")
    try:
        ffprobe = FFMPEG_DIR / "ffprobe.exe"
        ffmpeg  = FFMPEG_DIR / "ffmpeg.exe"
        if not ffprobe.exists() or not ffmpeg.exists():
            return path
        r = _run(str(ffprobe), "-v", "error", "-select_streams", "v:0",
                 "-show_entries", "stream=codec_name,codec_tag_string", "-of",
                 "csv=p=0", path, timeout=30)
        vcodec, _, vtag = (r.stdout or "").strip().lower().partition(",")
        # The tag is the second field alone: ffprobe ends the line with one more comma when the
        # stream carries side data (a rotation), and "hvc1," must still read as hvc1.
        vtag = vtag.partition(",")[0]
        if not vcodec:
            return path
        if hevc and vcodec == "hevc":
            # dvh1 and dvhe are Dolby Vision's tags: retagging them hvc1 would hide that signal.
            if vtag != "hvc1" and not vtag.startswith("dv"):
                _tag_hvc1(ffmpeg, path)
            return path                                       # already H.265 — skip
        if not hevc and vcodec in ("h264", "avc1", "avc"):
            return path                                       # already H.264 — skip
        job["status"] = "converting"; job["speed"] = ""; job.pop("progress", None)
        tmp = f"{path}.h265.mp4" if hevc else f"{path}.h264.mp4"
        if _run_video_encode(job_id, job, ffmpeg, path, tmp, None if hevc else "4.0",
                             ffprobe=ffprobe, codec=codec):
            try:
                # One step: the original stays until the converted copy takes its place, so a
                # failure here (a scanner holding the new file) keeps the download.
                os.replace(tmp, path)
            except OSError:
                try: os.remove(tmp)
                except OSError: pass
            return path
        try: os.remove(tmp)
        except OSError: pass
        if job.get("cancelled"):
            return path
        if hevc:
            job["warning"] = "The H.265 conversion failed, so the video was saved in its original codec."
            job["warning_key"] = "download.warning.source_codec_h265"
        else:
            job["warning"] = "The H.264 conversion failed, so the video was saved in its original codec."
            job["warning_key"] = "download.warning.source_codec"
        return path
    except Exception:
        return path


def _upscale_to_preset(job_id, path, job, target, codec="h264"):
    """Opt-in "Upscale to selected quality": if the finished video's SHORT side is
    below the selected preset, scale it up proportionally (short side == preset)
    and encode H.264 High (H.265 when the output is MP4 · H.265) + AAC, +faststart.
    At/above target -> untouched.
    Defensive like _ensure_codec — any failure returns the original file."""
    path = str(path)
    try:
        ffprobe = FFMPEG_DIR / "ffprobe.exe"
        ffmpeg  = FFMPEG_DIR / "ffmpeg.exe"
        if not ffprobe.exists() or not ffmpeg.exists():
            return path
        r = _run(str(ffprobe), "-v", "error", "-select_streams", "v:0",
                 "-show_entries", "stream=width,height", "-of", "csv=p=0", path, timeout=30)
        # Width and height are the first two fields alone: ffprobe ends the line with one more comma
        # when the stream carries side data (a rotation), and that video must still be upscaled.
        parts = (r.stdout or "").strip().split(",")[:2]
        if len(parts) != 2:
            return path
        w, h = int(parts[0]), int(parts[1])
        if min(w, h) >= int(target):
            return path                                       # already at/above preset
        job["status"] = "converting"; job["speed"] = ""; job.pop("progress", None)
        n = int(target)
        # short side -> N, long side proportional (even): portrait vs landscape aware
        vf = "scale='if(gt(iw,ih),-2,%d)':'if(gt(iw,ih),%d,-2)'" % (n, n)
        tmp = path + ".up.mp4"
        if _run_video_encode(job_id, job, ffmpeg, path, tmp, None if codec == "hevc" else "4.2",
                             vf=vf, ffprobe=ffprobe, codec=codec):
            os.replace(tmp, path)
        return path
    except Exception:
        return path


def run_download(job_id, url, format_choice, format_id, download_dir, audio_codec="", concurrent_fragments=1, audio_quality="320", video_height=None, subtitles=False, embed_metadata=True, output_format="mp4_h264", hdr=False, sponsorblock_categories=None):
    job     = jobs.get(job_id)
    if not job:
        return  # Job was removed before worker started
    out_dir = Path(download_dir)
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        # An unwritable or removed download dir (e.g. an unplugged USB drive or a
        # deleted saved folder) must fail the job, not leave it stuck "queued".
        # Logged via _classify_error, not the raw exception text: yt-dlp/OS
        # exceptions here can embed the download URL (sometimes with a signed
        # token in the query string) or a filesystem path, and this line writes
        # to egm_debug.log -- the file the support field protocol asks users to
        # email in. Same "raw detail to a memory ring, classified summary to
        # disk" boundary _flask_raw_log/_ffmpeg_log establish elsewhere; job["error"]
        # still keeps the full raw text in memory for the UI, unaffected.
        _err_code = _classify_error(str(e))
        # 'unclassified' alone was near-useless here: _ERROR_MAP's patterns are
        # yt-dlp-shaped, and this site's real causes (unwritable/removed folder,
        # unplugged drive, disk full) are OSErrors that match none of them -- so
        # the one line meant to diagnose them said nothing. type(e).__name__ and
        # .strerror give the actual cause and are both path-free; the offending
        # path lives in .filename/str(e), which deliberately stay out of the log.
        _detail = _err_code or f"{type(e).__name__}: {getattr(e, 'strerror', None) or 'unknown'}"
        _egm_log(f"download error: {_detail}")
        job["status"] = "error"; job["error"] = str(e); job["error_code"] = _err_code; job["_finished_at"] = time.time()
        return
    out_tmpl = str(out_dir / f"{job_id}.%(ext)s")

    args = ["--no-playlist", "--no-check-formats", "--ignore-no-formats-error",
            "--retries", "5", "--fragment-retries", "5",
            "-o", out_tmpl]

    # Parallel fragment downloads — speeds up individual video downloads on fast connections
    if concurrent_fragments > 1:
        args += ["--concurrent-fragments", str(concurrent_fragments)]

    # Defense in depth — endpoint validates format_id at /api/download.
    # This guards future callers that might construct run_download invocations
    # without going through that endpoint.
    if format_id and not _re.fullmatch(r'[A-Za-z0-9_+\-]+', format_id):
        raise ValueError(f"invalid format_id reached run_download: {format_id!r}")

    if format_choice == "audio":
        # audio_quality: "128"/"192"/"320" (MP3 kbps), "flac", "m4a_256" (M4A), "opus_128" (OPUS)
        if audio_quality == "flac":
            args += ["-x", "--audio-format", "flac"]
        elif audio_quality.startswith("m4a_"):
            bitrate = audio_quality.split("_", 1)[1]
            if not (bitrate.isdigit() and 32 <= int(bitrate) <= 320):
                raise ValueError(f"invalid bitrate reached run_download: {audio_quality!r}")
            # Pass the target bitrate AS --audio-quality (a plain number > 10, no "k").
            # yt-dlp's FFmpegExtractAudio then emits `-b:a {bitrate}k` and NO `-q:a`,
            # yielding true CBR at the selected bitrate. (Passing `--audio-quality 0`
            # instead emits `-q:a 0`, which keeps libmp3lame/aac in VBR mode and makes
            # the encoder IGNORE -b:a — the selected bitrate was silently not honored
            # and every choice collapsed to ~VBR q0. Verified with real ffmpeg. Issue #11.)
            # NB: must be the bare number ("192"), not "192k" — yt-dlp's float_or_none("192k")
            # is None, which would emit no bitrate at all. FLAC is lossless (handled above).
            args += ["-x", "--audio-format", "m4a", "--audio-quality", bitrate]
        elif audio_quality.startswith("opus_"):
            bitrate = audio_quality.split("_", 1)[1]
            if not (bitrate.isdigit() and 32 <= int(bitrate) <= 320):
                raise ValueError(f"invalid bitrate reached run_download: {audio_quality!r}")
            args += ["-x", "--audio-format", "opus", "--audio-quality", bitrate]
        else:
            q = audio_quality if audio_quality in ("128", "192", "320") else "320"
            args += ["-x", "--audio-format", "mp3", "--audio-quality", q]
        if format_id: args += ["-f", format_id]
        # Audio thumbnail embedding via mutagen (handles MP3/M4A/OPUS)
        if embed_metadata:
            args += ["--embed-thumbnail", "--embed-metadata"]
    else:
        # 4d: Container — default mp4. --remux-video ensures final container even
        # when format selection picks a progressive stream that doesn't trigger merge.
        if hdr:
            # HDR streams are VP9.2/AV1 10-bit: MKV is the honest container, and
            # routing through mkv keeps the H.264 compat pass and the upscale pass
            # out of the way via their existing gates (both would strip HDR).
            output_format = "mkv"
        container = output_format if output_format in ("mp4", "mkv") else "mp4"
        args += ["--merge-output-format", container, "--remux-video", container]
        # If the selected format's paired audio is already AAC, remux with -c copy.
        # Otherwise (opus, vorbis, unknown) re-encode audio to AAC for mp4 compatibility.
        # Video is always stream-copied (-c:v copy) — never re-encoded.
        audio_is_aac = audio_codec and ("mp4a" in audio_codec or audio_codec == "aac")
        if audio_is_aac or hdr:
            args += ["--postprocessor-args", "ffmpeg:-c copy"]
        else:
            args += ["--postprocessor-args", "ffmpeg:-c:v copy -c:a aac -b:a 192k"]
        # Retry hardening for long/throttled video downloads — YouTube CDN throttles
        # high-bitrate streams (4K HDR, 8K, 240fps) which causes default 5-retry
        # tolerance to be exhausted on transient hiccups. 25 retries with linear
        # backoff (1s, 2s, 3s, 4s, 5s) survives ~90s throttle windows gracefully.
        args += ["--retries", "25", "--fragment-retries", "25",
                 "--socket-timeout", "30", "--retry-sleep", "linear=1::5"]
        # Universal MP4 (MP4 · H.264 and MP4 · H.265): prefer a video stream already in
        # the codec (avc1, or HEVC) + AAC (m4a) audio so the common case needs no
        # re-encode at all. Falls back to the best available; the post-download
        # _ensure_codec step transcodes only if the result still is not in the codec
        # (e.g. an AV1-only source).
        compat = output_format in ("mp4_h264", "mp4_h265")
        # HEVC is named hvc1 or hev1 in manifests; a few extractors set hevc or h265.
        want = "vcodec~='^(hvc1|hev1|hevc|h265)'" if output_format == "mp4_h265" else "vcodec^=avc1"
        if format_id:
            args += ["-f", f"{format_id}+bestaudio/{format_id}/bestvideo+bestaudio/best"]
        elif compat:
            # Resolution cap via format sorting (-S res:N = min(width,height) <= N),
            # not [height<=N] filters: height is the LONG side on portrait video,
            # so a height filter excludes e.g. 720x1280 from a 1080p preset and
            # silently downloads a smaller stream (issue #17).
            if video_height and video_height != 0:
                args += ["-S", f"res:{video_height}"]
            args += ["-f",
                     f"bestvideo[{want}]+bestaudio[acodec^=mp4a]/"
                     f"bestvideo[{want}]+bestaudio/"
                     f"best[{want}]/"
                     "bestvideo+bestaudio/best"]
        elif video_height and video_height != 0:
            args += ["-S", f"res:{video_height}", "-f", "bestvideo+bestaudio/best"]
        else:
            args += ["-f", "bestvideo+bestaudio/best"]
        # 4a: Metadata embedding — chapters + metadata into video
        # Note: --embed-thumbnail removed; bundled ffmpeg lacks MP4 cover art muxer
        if embed_metadata:
            args += ["--embed-metadata", "--embed-chapters"]
        # Subtitles — embed English subs into the video (only meaningful for video downloads)
        if subtitles:
            # Subtitle language follows the app language, English as fallback.
            # yt-dlp downloads every matching track: non-English users get their
            # language (any regional variant) plus English when both exist, and
            # English alone when theirs is missing.
            _lang = _load_settings().get("language", "en")
            _sub_langs = "en" if _lang not in SUPPORTED_LANGUAGES or _lang == "en" else f"{_lang}.*,en"
            args += ["--write-subs", "--write-auto-subs", "--sub-langs", _sub_langs, "--embed-subs"]
    # SponsorBlock — re-sanitize defensively even though every caller (the main
    # /api/download route and each subscription's stored setting) already validates
    # against SPONSORBLOCK_CATEGORIES before this function is ever called. This is a
    # subprocess argument list; never trust that an earlier layer's validation was
    # actually exercised on every path that can reach here.
    _sb_categories = _clean_sponsorblock_categories(sponsorblock_categories) if sponsorblock_categories else []
    if _sb_categories:
        args += ["--sponsorblock-remove", ",".join(_sb_categories)]
    # The headers yt-dlp sends for the download (its user agent is the one the thumbnail fetch uses
    # if the shell cannot fetch the picture). Read after the run, removed when the job ends.
    headers_file = get_data_dir() / f"{job_id}.headers.json"
    args += ["--print-to-file", "before_dl:%(http_headers)j", str(headers_file).replace("%", "%%")]
    args.append(url)

    _live_sync = _live_sync_args(url) if job.get("live") else []
    job["_live_sync"] = bool(_live_sync)
    cmd = [*_PY_CMD, "-m", "yt_dlp", "--ignore-config", "--remote-components", "ejs:github"] + _ffmpeg_args() + _deno_args() + _cookies_args() + _bgutil_args() + _live_sync + args
    try:
        # Host only, not the full URL -- a private/signed URL can carry an
        # access token in its query string, and this line lands in
        # egm_debug.log, the file the support field protocol asks users to
        # email in. The full URL still reaches _yt_log()/_YT_RING via yt-dlp's
        # own stdout below, which is memory-only and console-only.
        _log_host = urllib.parse.urlparse(url).hostname or "unknown-host"
        _egm_log(f"download started ({format_choice}): {_log_host}")
        if _live_sync:
            _egm_log("live recording keeps the source timestamps (audio and video start times)")
        proc = _popen_yt(*cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, encoding="utf-8", errors="replace")
        job["proc"]    = proc
        job["status"]  = "downloading"
        job["speed"]   = ""

        # Register in active proc registry so cancel and shutdown can kill the tree
        with _active_procs_lock:
            _active_procs[job_id] = proc

        # Drain stderr in a background thread to prevent pipe buffer deadlock.
        # ffmpeg writes extensively to stderr during audio conversion — if nobody
        # reads it the OS pipe buffer fills (~64KB), ffmpeg blocks, yt-dlp blocks,
        # and our stdout loop waits forever (process never exits).
        # Cap at 200 lines — only the last line matters for error reporting.
        stderr_lines = deque(maxlen=200)
        _clock = _live_clock(0)
        def _drain_stderr():
            recent = deque(maxlen=8)
            for l in proc.stderr:
                stderr_lines.append(l)
                if not job.get("live"):
                    continue
                # Live only: ffmpeg reports recording time and size here (no percent
                # exists), and its warnings explain why a recording ended.
                m = _LIVE_STATS_RE.search(l)
                if m:
                    job["live_size"] = "" if m.group(1) == "N/A" else m.group(1)
                    job["live_time"] = _live_s_to_hms(_clock(m.group(2)))
                else:
                    note = _live_note(l)
                    if note and note not in recent:
                        recent.append(note)
                        _yt_log(note)
        stderr_thread = threading.Thread(target=_drain_stderr, daemon=True)
        stderr_thread.start()

        # Patterns for yt-dlp stdout
        # [download]  47.3% of 1.23GiB at 2.34MiB/s ETA 00:30
        pct_re   = _re.compile(r"\[download\]\s+([\d.]+)%")
        speed_re = _re.compile(r"at\s+([\d.]+\s*[KMG]iB/s)")
        eta_re   = _re.compile(r"ETA\s+(\d+(?::\d+){1,2})")   # MM:SS or H:MM:SS — one group misread 1:23:45 as "1:23"
        size_re  = _re.compile(r"of\s+([\d.]+\s*[KMGiB]+)")
        for line in proc.stdout:
            _yt_log(line.rstrip())
            line = line.rstrip()
            # Detect merge/convert phase — no percentage available from yt-dlp
            if "[Merger]" in line or "[VideoRemuxer]" in line or "[ExtractAudio]" in line:
                job["status"] = "converting"
                job["speed"]  = ""
                job["eta"]    = ""   # subs queue rows render eta regardless of status — don't leave the last download-phase value on screen through a long conversion
                job.pop("progress", None)  # else the download's ~100% lingers on the converting badge through the merge; the encode pump repopulates real percentages
                continue
            m = pct_re.search(line)
            if m:
                job["progress"] = float(m.group(1))
                sm = speed_re.search(line)
                job["speed"] = sm.group(1).strip() if sm else ""
                em = eta_re.search(line)
                job["eta"] = em.group(1) if em else ""
                szm = size_re.search(line)
                if szm: job["filesize"] = szm.group(1).strip()

        proc.wait()
        stderr_thread.join()
        stderr_data = "".join(stderr_lines)
        job["proc"] = None
        job["user_agent"] = _ytdlp_user_agent(headers_file)

        # Deregister — proc has exited, no longer needs to be tracked
        with _active_procs_lock:
            _active_procs.pop(job_id, None)

        if job.get("cancelled"):
            # proc is dead — now safe to clean up partial files
            _cleanup(job_id, out_dir)
            _egm_log("download cancelled")
            job["status"] = "cancelled"
            job["_finished_at"] = time.time()
            return

        # Live recordings: keep what was captured when the user pressed Stop and
        # save, or when the stream or connection failed partway. A normal end
        # (exit 0) already left a finished file.
        rc = proc.returncode
        if job.get("live"):
            _live = _live_finish(job, job_id, out_dir, cmd, out_tmpl, url, FFMPEG_DIR / "ffmpeg.exe",
                                 ".mkv" if output_format == "mkv" else ".mp4",
                                 format_choice == "audio", rc)
            if _live == "cancelled":
                _cleanup(job_id, out_dir)
                _egm_log("download cancelled")
                job["status"] = "cancelled"
                job["_finished_at"] = time.time()
                return
            if _live == "saved":
                rc = 0
            elif job.get("stop_keep"):
                _cleanup(job_id, out_dir)   # nothing recorded yet: same as Cancel
                _egm_log("live recording stopped, nothing to keep")
                job["status"] = "cancelled"
                job["_finished_at"] = time.time()
                return

        if rc != 0:
            # Determine the expected extension before cleanup
            if format_choice == "audio":
                if audio_quality == "flac":              _want = ".flac"
                elif audio_quality.startswith("m4a_"):   _want = ".m4a"
                elif audio_quality.startswith("opus_"):  _want = ".opus"
                else:                                    _want = ".mp3"
            else:
                _want = ".mkv" if output_format == "mkv" else ".mp4"

            # Clean temp/intermediate files; look for a usable main file
            _all = glob.glob(os.path.join(glob.escape(str(out_dir)), f"{job_id}.*"))
            _temp_exts = {".vtt", ".webp", ".json", ".ytdl", ".part"}
            _main_file = None
            for _f in _all:
                _p = Path(_f)
                if _p.suffix in _temp_exts or ".temp." in _p.name:
                    try: os.remove(_f)
                    except Exception: pass
                # Only the finished file is named {id}.{ext}; a per format file ({id}.f137.mp4, {id}.fhls-1080p.mp4) is one
                # stream of a download that never merged
                elif _p.suffix == _want and not _main_file and _p.stem == job_id:
                    _main_file = _f

            if _main_file and os.path.getsize(_main_file) > 0:
                # Download succeeded — only postprocessing (thumbnail/metadata) failed
                # Rename and deliver the file instead of a hard error
                _ext   = os.path.splitext(_main_file)[1]
                _title = job.get("title", "").strip()
                _fname = _safe_filename(_title, _ext) if _title else os.path.basename(_main_file)
                _fpath = out_dir / _fname
                _stem, _n = Path(_fname).stem, 1
                try:
                    while _fpath.exists() and str(_fpath) != _main_file:
                        _fpath = out_dir / f"{_stem} ({_n}){_ext}"; _n += 1
                    os.rename(_main_file, _fpath)
                except OSError: _fpath = Path(_main_file)
                job["file"]        = str(_fpath)
                job["filename"]    = _fpath.name
                job["_finished_at"] = time.time()
                _append_history(job, _fpath)
                job["status"]      = "done"
                return

            # No usable file found — clean up and report error
            _cleanup(job_id, out_dir)
            err = [l for l in stderr_data.strip().splitlines()
                   if l.strip() and not l.strip().startswith("WARNING")]
            raw_err = err[-1] if err else stderr_data.strip()
            job["status"] = "error"
            job["error"]  = raw_err
            job["error_code"] = _classify_error(raw_err)
            job["_finished_at"] = time.time()
            return

        files = glob.glob(os.path.join(glob.escape(str(out_dir)), f"{job_id}.*"))
        if not files:
            job["status"] = "error"; job["error"] = "No output file found."; job["_finished_at"] = time.time(); return

        if format_choice == "audio":
            if audio_quality == "flac":        want = ".flac"
            elif audio_quality.startswith("m4a_"):  want = ".m4a"
            elif audio_quality.startswith("opus_"): want = ".opus"
            else:                              want = ".mp3"
        else:
            want = ".mkv" if output_format == "mkv" else ".mp4"
        preferred = [f for f in files if f.endswith(want)]
        # A saved live recording is delivered as _live_finish left it. Without this,
        # a live AUDIO job that was stopped or interrupted had no file matching
        # `want` (the salvage is .m4a), so files[0] -- directory order -- could be
        # the thumbnail or the leftover .part, and the loop below deleted every
        # other file, the recording included. Outside that case, still prefer a
        # media file over thumbnails and partials when the extension finds nothing.
        live_file = job.get("_live_file")
        media     = [f for f in files if Path(f).suffix.lower() in _LIVE_MEDIA_EXTS]
        if live_file in files:
            chosen = live_file
        else:
            chosen = preferred[0] if preferred else (media[0] if media else files[0])
        for f in files:
            if f != chosen:
                try: os.remove(f)
                except Exception: pass

        # Universal MP4: ensure the final video stream is H.264 or H.265 (transcode only if
        # it is not — a file already in the codec is not reencoded). Defensive: never loses the file.
        target_codec = "hevc" if output_format == "mp4_h265" else "h264"
        if format_choice != "audio" and output_format in ("mp4_h264", "mp4_h265") and str(chosen).lower().endswith(".mp4"):
            chosen = _ensure_codec(job_id, chosen, job, target_codec)

        # Opt-in upscale to the selected preset (fixed presets only — "Best
        # available" has no target). Runs after the H.264 or H.265 pass; adds at most one
        # extra encode, and only when the user opted in and the source is small.
        if (format_choice != "audio" and video_height and int(video_height or 0) != 0
                and not job.get("cancelled")
                and _load_settings().get("upscale_to_quality", False)
                and str(chosen).lower().endswith(".mp4")):
            chosen = _upscale_to_preset(job_id, chosen, job, video_height, target_codec)

        if job.get("cancelled"):
            # Cancelled during a conversion pass — remove the job's files
            # (still job_id-prefixed; the title rename hasn't happened yet).
            _cleanup(job_id, out_dir)
            job["status"] = "cancelled"
            job["_finished_at"] = time.time()
            return

        ext        = os.path.splitext(chosen)[1]
        title      = job.get("title", "").strip()
        final_name = _safe_filename(title, ext) if title else os.path.basename(chosen)
        final_path = out_dir / final_name
        stem, n    = Path(final_name).stem, 1
        try:
            while final_path.exists() and str(final_path) != chosen:
                final_path = out_dir / f"{stem} ({n}){ext}"; n += 1
            os.rename(chosen, final_path)
        except OSError: final_path = Path(chosen)

        # Safety net — clean up any leftover subtitle temp files yt-dlp didn't remove after --embed-subs
        for ext in (".vtt", ".srt"):
            for sub in out_dir.glob(f"{job_id}*{ext}"):
                try: sub.unlink()
                except OSError: pass
        job["file"]     = str(final_path)
        job["filename"] = final_path.name
        job["_finished_at"] = time.time()
        _append_history(job, final_path)
        # Extension only, not the filename -- yt-dlp names files from the
        # video title by default, and this line lands in egm_debug.log, the
        # file the support field protocol asks users to email in.
        _egm_log(f"download complete: {final_path.suffix or 'no-ext'}")
        job["status"]   = "done"

    except Exception as e:
        with _active_procs_lock:
            _active_procs.pop(job_id, None)
        job["status"] = "error"
        job["error"]  = str(e)
        job["error_code"] = _classify_error(str(e))
        job["_finished_at"] = time.time()
    finally:
        try: headers_file.unlink(missing_ok=True)
        except Exception: pass

def _salvage_live_part(job_id, out_dir, ffmpeg, want_ext, audio_only=False):
    """Live recordings only. yt-dlp writes a live stream to a single MPEG-TS
    {job_id}.<ext>.part file, which stays playable even when the process is killed
    mid write. Turn it into a normal file with a stream copy so a stopped or
    failed recording is kept instead of deleted. Returns the new path, or None
    when there is nothing usable (no single .part, ffmpeg missing, ffmpeg fails).
    More than one .part means yt-dlp downloaded the formats separately, which a
    stream copy cannot rejoin, so that case is left alone."""
    dst = None
    try:
        parts = [p for p in glob.glob(os.path.join(glob.escape(str(out_dir)), f"{job_id}.*.part")) if os.path.getsize(p) > 0]
        if len(parts) != 1 or not Path(ffmpeg).exists():
            return None
        dst = str(Path(out_dir) / (f"{job_id}.m4a" if audio_only else f"{job_id}{want_ext}"))
        cmd = [str(ffmpeg), "-v", "error", "-y", "-i", parts[0]]
        cmd += ["-vn", "-c:a", "copy"] if audio_only else ["-c", "copy"]
        if dst.endswith((".mp4", ".m4a")):
            cmd += ["-movflags", "+faststart"]
        # A fixed 10 minutes is not enough for a long recording on a slow drive
        # (a stream copy reads and writes every byte, +faststart writes it again),
        # and a timed-out salvage made Stop and save delete the whole recording.
        # Allow one second per 2 MiB on top.
        r = _run(*cmd, dst, timeout=600 + os.path.getsize(parts[0]) // (2 * 1024 * 1024))
        if r.returncode == 0 and os.path.exists(dst) and os.path.getsize(dst) > 0:
            return dst
    except Exception:
        pass
    if dst:
        try: os.remove(dst)
        except OSError: pass
    return None

# ── Live recordings: carry on after the stream drops ───────────────────────────
# When the stream's server errors for even a few seconds, ffmpeg's HLS reader
# gives up and exits as if the stream had ended (usually with exit code 0), and
# no ffmpeg option prevents that. So after every live run we ask yt-dlp whether
# the stream is still live and, if it is, record again (up to _LIVE_MAX_RETRIES
# times in a row) and join the pieces. A new run starts a few segments behind the
# live edge, so a short cut tends to repeat a few seconds rather than lose them.
_LIVE_MAX_RETRIES = 5
_LIVE_RECOVERED_S = 60   # a reconnected run that records this long has recovered: the next drop counts from 1 again
_LIVE_UNKNOWN_WAITS = (2, 4, 8)   # seconds before asking again when the stream state is unclear
_LIVE_STATS_RE = _re.compile(r"size=\s*(\S+)\s+time=(\d+:\d\d:\d\d)")
# Also each input's start time (the "Input #n" line and the "Duration: ..., start: ..." line under it): with a separate
# video and audio input their difference is the audio/video offset a recording can come out with.
_LIVE_NOTE_RE  = _re.compile(r"error|fail|timed out|reconnect|reload|\b40[34]\b|discontinuity|^Input #\d|Duration: .*\bstart:", _re.I)
_LIVE_URL_RE   = _re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s\"<>]+", _re.I)   # rtmp:// keys, tcp:// hosts too; a quote inside a link is swallowed
# Sites whose live streams come as a separate video and a separate audio playlist that start at different times. By
# default ffmpeg moves each input to its own zero, which turns that gap into a constant audio/video offset (measured
# on one such site: the audio started 3.3 s later and the recording played it 3.3 s early). These flags keep the
# source timestamps, so the gap stays where it belongs. Only the sites listed here get them; add one when its Console
# log shows a gap between the "Input #0" and "Input #1" start values (see _LIVE_NOTE_RE). The list holds the SHA-256 of
# each site's domain (lowercase; it covers the subdomains too), so the source does not spell the sites out.
_LIVE_SYNC_HOSTS = ("574cbb327570be709950a11ca67d412785ffa64724397f1d3d2ecca24ebf2685",)
_LIVE_SYNC_ARGS  = ["--downloader-args", "ffmpeg:-copyts -avoid_negative_ts make_zero"]

def _live_sync_args(url):
    """The yt-dlp arguments that keep a listed site's audio and video in sync, or [] for any other link.
    The reconnect runs copy the first run's command, so they get the same arguments."""
    try:
        host = (urllib.parse.urlparse(url).hostname or "").lower().rstrip(".")   # "site.example." is the same host
    except ValueError:
        return []
    labels = host.split(".")
    for i in range(len(labels) - 1):   # the host itself, then each parent domain with at least two labels
        if hashlib.sha256(".".join(labels[i:]).encode("utf-8")).hexdigest() in _LIVE_SYNC_HOSTS:
            return list(_LIVE_SYNC_ARGS)
    return []

# With the source timestamps kept, a recording can open with video and no sound: the audio playlist began a few seconds
# after the video one, and the file says so (its audio track starts later). The silent opening is cut off at the next
# video keyframe with a stream copy (nothing is re-encoded), so the file opens with sound. That costs the video up to
# that keyframe, a couple of seconds more than the gap. Any failure leaves the file as it was.
_LIVE_TRIM_MIN_S  = 1.0   # a shorter gap is left alone: the cut would cost more than the silence
_LIVE_TRIM_LOOK_S = 30    # how far past the audio start to look for a video keyframe

def _live_trim_silent_start(job, ffmpeg, path):
    """True when the file was cut and replaced."""
    # Named like yt-dlp's own leftovers ({job_id}.*.part), so a crash or shutdown in the middle of the cut is swept at the next start.
    tmp = Path(path).with_name(Path(path).stem + ".trim.part")
    muxer = {".mp4": "mp4", ".mkv": "matroska"}.get(Path(path).suffix.lower())   # the .part name says nothing, so ffmpeg is told
    try:
        probe = Path(ffmpeg).with_name(Path(ffmpeg).name.replace("ffmpeg", "ffprobe"))
        if not muxer or not Path(ffmpeg).exists() or not probe.exists():
            return False
        r = _run(str(probe), "-v", "error", "-show_entries", "stream=index,codec_type,start_time",
                 "-of", "compact=p=0", str(path), timeout=30)
        video = audio = None   # (stream index, start time)
        for row in (r.stdout or "").splitlines():
            f = dict(kv.split("=", 1) for kv in row.strip().split("|") if "=" in kv)
            kind = f.get("codec_type")
            if kind == "video" and video is None:
                video = (f["index"], float(f["start_time"]))
            elif kind == "audio" and audio is None:
                audio = (f["index"], float(f["start_time"]))
        if not video or not audio or audio[1] - video[1] < _LIVE_TRIM_MIN_S:
            return False
        r = _run(str(probe), "-v", "error", "-select_streams", video[0], "-show_entries", "packet=pts_time,flags",
                 "-of", "csv=p=0", "-read_intervals", f"{audio[1]}%+{_LIVE_TRIM_LOOK_S}", str(path), timeout=60)
        cuts = []
        for row in (r.stdout or "").splitlines():
            pts, _, flags = row.strip().partition(",")
            if "K" in flags and float(pts) >= audio[1] - 0.001:
                cuts.append(float(pts))
        if not cuts:
            return False
        cut = min(cuts)
        old = _media_duration_s(probe, path)
        job["status"] = "converting"; job["speed"] = ""; job["eta"] = ""
        job.pop("progress", None)
        # -map 0 keeps every track (a second audio track would be lost for good: the cut replaces the original); data streams stay out
        cmd = [str(ffmpeg), "-v", "error", "-y", "-ss", f"{cut:.6f}", "-i", str(path), "-map", "0", "-dn", "-c", "copy"]
        if muxer == "mp4":
            cmd += ["-movflags", "+faststart"]
        res = _run(*cmd, "-f", muxer, str(tmp), timeout=600 + os.path.getsize(path) // (2 * 1024 * 1024))
        new = _media_duration_s(probe, tmp) if tmp.exists() else None
        if res.returncode == 0 and old and new and new >= old - cut - 1.0:
            os.replace(tmp, path)
            _egm_log(f"live recording: cut the first {cut:.1f}s (video without sound) off the start")
            return True
    except Exception:
        pass
    try: os.remove(tmp)
    except OSError: pass
    return False

_LIVE_OVER_RE  = _re.compile(r"not currently live|is offline|\boffline\b|has ended|stream ended|no longer live|not live", _re.I)
_LIVE_PERMANENT = {"private", "unavailable", "members", "region", "premiere"}
_LIVE_MEDIA_EXTS = {".mp4", ".mkv", ".m4a", ".mp3", ".flac", ".opus", ".wav", ".aac", ".ogg", ".webm"}

def _live_hms_to_s(text):
    h, m, s = (int(x) for x in text.split(":"))
    return h * 3600 + m * 60 + s

def _live_s_to_hms(n):
    return f"{n // 3600:02d}:{n % 3600 // 60:02d}:{n % 60:02d}"

_LIVE_TIME_JUMP_S = 60   # more than this between two stats lines is a jump in the source timestamps, not recorded time

def _live_clock(base_s):
    """Turns the time= values of one run into the recording's time, from base_s on. With -copyts
    (_live_sync_args) ffmpeg's time= follows the source: it jumps when the source restarts its
    timestamps and falls back to 0 when they wrap (every 26.5 h), so only the steps between two
    lines that look like recorded time are added up."""
    st = {"prev": None, "acc": 0}
    def feed(text):
        t = _live_hms_to_s(text)
        if st["prev"] is None:
            st["acc"] = t
        elif 0 <= t - st["prev"] <= _LIVE_TIME_JUMP_S:
            st["acc"] += t - st["prev"]
        st["prev"] = t
        return base_s + st["acc"]
    return feed

def _live_size_kib(text):
    """ffmpeg's size= value ('364544KiB', '512kB', 'N/A') as whole KiB, or None."""
    m = _re.fullmatch(r"([\d.]+)\s*([kKmMgG])i?B", (text or "").strip())
    if not m:
        return None
    return int(float(m.group(1)) * {"k": 1, "m": 1024, "g": 1024 * 1024}[m.group(2).lower()])

def _live_note(line):
    """A log worthy ffmpeg line for the Console with any stream link removed, or ''.
    ("Opening <segment url>" lines are noise and carry tokens.)"""
    note = line.strip()
    if not note or "for reading" in note or not _LIVE_NOTE_RE.search(note):
        return ""
    return _LIVE_URL_RE.sub("<url>", note)

def _live_wait(job, seconds):
    """Sleep in short steps. False as soon as the user cancelled or pressed Stop and save."""
    end = time.time() + seconds
    while time.time() < end:
        if job.get("cancelled") or job.get("stop_keep"):
            return False
        time.sleep(0.25)
    return not (job.get("cancelled") or job.get("stop_keep"))

def _live_is_still_live(job, url):
    """Ask yt-dlp whether the stream is still live. True: yes. False: it is over or
    cannot be recorded (private, members only, region...). None: could not tell
    (site or network trouble). The check runs as the job's process, so Cancel and
    Stop and save end it at once."""
    proc = _popen_yt(*_PY_CMD, "-m", "yt_dlp", "--ignore-config", "--remote-components", "ejs:github",
                     *_ffmpeg_args(), *_deno_args(), *_cookies_args(), *_bgutil_args(),
                     "--no-playlist", "-j", url,
                     stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                     text=True, encoding="utf-8", errors="replace",
                     start_new_session=True)   # own group: Cancel's killpg must not reach the app
    job["proc"] = proc
    deadline = time.time() + 45
    out = err = None
    try:
        while out is None:
            try:
                out, err = proc.communicate(timeout=0.5)
            except subprocess.TimeoutExpired:
                if job.get("cancelled") or job.get("stop_keep") or time.time() > deadline:
                    _kill_proc(proc)
                    proc.communicate()
                    return None
    finally:
        job["proc"] = None
    if proc.returncode:
        raw = err or ""
        return False if (_LIVE_OVER_RE.search(raw) or _classify_error(raw) in _LIVE_PERMANENT) else None
    line = next((l for l in (out or "").splitlines() if l.strip().startswith("{")), None)
    try:
        return bool(json.loads(line).get("is_live")) if line else None
    except ValueError:
        return None

def _run_live_attempt(job, job_id, cmd, base_s, base_kib):
    """One more yt-dlp run of a live recording, with the same pipes, process registry
    and live progress as the first run. Time and size carry on from where the earlier
    runs stopped. Returns the exit code."""
    proc = _popen_yt(*cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                     text=True, encoding="utf-8", errors="replace",
                     start_new_session=True)   # own group: Cancel's killpg must not reach the app
    job["proc"] = proc
    with _active_procs_lock:
        _active_procs[job_id] = proc
    if job.get("cancelled") or job.get("stop_keep") or job.get("pause_req"):
        _kill_proc(proc)   # pressed in the instant before the process existed

    clock = _live_clock(base_s)
    def _drain():
        recent = deque(maxlen=8)
        for l in proc.stderr:
            m = _LIVE_STATS_RE.search(l)
            if m:
                job.pop("live_reconnecting", None)
                kib = _live_size_kib(m.group(1))
                job["live_size"] = "" if kib is None else f"{base_kib + kib}KiB"
                job["live_time"] = _live_s_to_hms(clock(m.group(2)))
            else:
                note = _live_note(l)
                if note and note not in recent:
                    recent.append(note)
                    _yt_log(note)
    t = threading.Thread(target=_drain, daemon=True)
    t.start()
    for line in proc.stdout:
        _yt_log(line.rstrip())
    proc.wait()
    t.join()
    job["proc"] = None
    with _active_procs_lock:
        _active_procs.pop(job_id, None)
    return proc.returncode

def _live_collect(sid, out_dir, ffmpeg, want_ext, audio_only):
    """The recording of one yt-dlp run: the finished file when yt-dlp got to make one,
    otherwise the leftover .part turned into a normal file. None when the run captured
    nothing usable."""
    done = [p for p in glob.glob(os.path.join(glob.escape(str(out_dir)), f"{sid}.*"))
            if Path(p).suffix.lower() in _LIVE_MEDIA_EXTS and ".temp." not in Path(p).name
            and not _re.search(r"\.f[\w-]+\.\w+$", Path(p).name) and os.path.getsize(p) > 0]
    if done:
        return max(done, key=os.path.getsize)
    return _salvage_live_part(sid, out_dir, ffmpeg, want_ext, audio_only)

def _live_signature(ffmpeg, path):
    """What must match between the pieces of a recording for a stream copy join: codec
    and size of the video, codec, sample rate and channels of the audio (cover art is
    ignored). None when ffprobe cannot read the file."""
    try:
        probe = Path(ffmpeg).with_name(Path(ffmpeg).name.replace("ffmpeg", "ffprobe"))
        r = _run(str(probe), "-v", "error", "-show_entries",
                 "stream=codec_type,codec_name,width,height,sample_rate,channels",
                 "-of", "compact=p=0", str(path), timeout=30)
        sig = []
        for row in (r.stdout or "").splitlines():
            f = dict(kv.split("=", 1) for kv in row.strip().split("|") if "=" in kv)
            if f.get("codec_type") == "video" and f.get("codec_name") not in ("mjpeg", "png", "bmp"):
                sig.append(("v", f.get("codec_name"), f.get("width"), f.get("height")))
            elif f.get("codec_type") == "audio":
                sig.append(("a", f.get("codec_name"), f.get("sample_rate"), f.get("channels")))
        return sorted(sig) or None
    except Exception:
        return None

def _live_join(job_id, out_dir, segs, ffmpeg):
    """Join the pieces of an interrupted recording into the first piece's file with a
    stream copy (no re-encode). True when done; on any failure the first piece is left
    as it was."""
    first = Path(segs[0])
    ext = first.suffix
    if not Path(ffmpeg).exists() or any(Path(s).suffix.lower() != ext.lower() for s in segs):
        return False
    sigs = [_live_signature(ffmpeg, s) for s in segs]
    if None in sigs or any(g != sigs[0] for g in sigs[1:]):
        return False   # a copy join writes one header, so pieces that differ cannot share a file
    lst = Path(out_dir) / f"{job_id}_join.txt"
    tmp = Path(out_dir) / f"{job_id}_join{ext}"
    ok = False
    try:
        lst.write_text("".join(f"file '{Path(s).name}'\n" for s in segs), encoding="utf-8")
        cmd = [str(ffmpeg), "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy"]
        if ext.lower() in (".mp4", ".m4a"):
            cmd += ["-movflags", "+faststart"]
        r = _run(*cmd, str(tmp), timeout=3600)
        # The concat reader exits 0 even when it skips an unreadable piece, so check the length too.
        probe = Path(ffmpeg).with_name(Path(ffmpeg).name.replace("ffmpeg", "ffprobe"))
        want = [_media_duration_s(probe, s) for s in segs]
        got = _media_duration_s(probe, tmp) if tmp.exists() else None
        if r.returncode == 0 and got and None not in want and got >= sum(want) - 1.0:
            os.replace(tmp, first)
            ok = True
    except Exception:
        pass
    for p in (lst, tmp):
        try: os.remove(p)
        except OSError: pass
    return ok

def _live_av_note(ffmpeg, label, path):
    """One debug log line with where each stream of a live recording starts and how long it is,
    for chasing audio and video sync reports. Never raises."""
    try:
        probe = Path(ffmpeg).with_name(Path(ffmpeg).name.replace("ffmpeg", "ffprobe"))
        r = _run(str(probe), "-v", "error", "-show_entries", "stream=codec_type,start_time,duration",
                 "-of", "compact=nk=1:p=0", str(path), timeout=30)
        rows = [l.strip() for l in (r.stdout or "").splitlines() if l.strip()]
        if rows:
            _egm_log(f"live recording A/V ({label}, type|start|duration): " + "; ".join(rows))
    except Exception:
        pass

def _live_keep_parts(job, job_id, out_dir, segs):
    """The pieces could not be joined: keep every later piece as its own file next to the
    first one ("<title> (part 2).mp4") instead of deleting recorded video."""
    title = (job.get("title") or "").strip() or job_id
    stem = _safe_filename(title, "")   # cut the title first: " (part n)" must not be cut off with its end
    for n, p in enumerate(segs[1:], 2):
        ext = Path(p).suffix
        dst, k = Path(out_dir) / f"{stem} (part {n}){ext}", 1
        try:
            while dst.exists():
                dst = Path(out_dir) / f"{stem} (part {n}) ({k}){ext}"; k += 1
            os.replace(p, dst)
            job.setdefault("_live_parts", []).append(str(dst))   # Cancel during the finish step removes them too
        except OSError: pass

def _live_run_ended(job):
    """A yt-dlp run of a live job has ended. The card reads Converting from here until another run
    really starts (not Recording for the two second wait and the still-live check, then saved).
    Progress is dropped too: a run that ended cleanly printed 100 %, a cut one stopped at some figure,
    and neither belongs on the card.
    _live_check lets Stop and save through while the card is in this state (stop_and_keep)."""
    job["status"] = "converting"; job["speed"] = ""; job["eta"] = ""
    job.pop("progress", None)
    job["_live_check"] = True

def _live_pause(job):
    """Paused by the user (/api/pause): the run has ended and its piece is kept. No process runs; the
    card reads Paused with the time and size so far. Waits for Resume, Stop and save or Cancel. True
    for Resume (the card reads Converting again while the stream is checked), False otherwise."""
    job["status"] = "paused"; job["speed"] = ""; job["eta"] = ""
    job.pop("progress", None); job.pop("_live_check", None); job.pop("live_reconnecting", None)
    _egm_log("live recording paused")
    while not (job.get("resume_req") or job.get("cancelled") or job.get("stop_keep")):
        time.sleep(0.25)
    resumed = bool(job.pop("resume_req", None)) and not (job.get("cancelled") or job.get("stop_keep"))
    _live_run_ended(job)
    if resumed:
        _egm_log("live recording resumed")
    return resumed

def _live_finish(job, job_id, out_dir, cmd, out_tmpl, url, ffmpeg, want_ext, audio_only, rc):
    """After the first yt-dlp run of a live job has ended (any exit code): keep what was
    captured and, when the stream is still live and the user did not stop it, record
    again (up to _LIVE_MAX_RETRIES times in a row, see _LIVE_RECOVERED_S) and join the pieces into {job_id}<ext>.
    Returns "saved" (a usable recording sits at {job_id}<ext>), "cancelled", or None
    (nothing was captured)."""
    _live_run_ended(job)
    first = _live_collect(job_id, out_dir, ffmpeg, want_ext, audio_only)
    segs = [first] if first else []
    attempts = unknown = 0
    resumed = paused = reconnected = ended_paused = False
    # A pause the user asked for (/api/pause) ends the run like a cut, but the loop waits for Resume
    # instead of reconnecting. Resumed runs are not reconnects: they never count against the cap.
    while (segs and not job.get("stop_keep") and not job.get("cancelled")
           and (attempts < _LIVE_MAX_RETRIES or job.get("pause_req"))):
        if job.pop("pause_req", None):
            if not _live_pause(job):
                break
            resumed = paused = True
            unknown = 0
        elif not resumed and not _live_wait(job, 2 if unknown == 0 else _LIVE_UNKNOWN_WAITS[unknown - 1]):
            break
        elif resumed and unknown and not _live_wait(job, _LIVE_UNKNOWN_WAITS[unknown - 1]):
            break
        state = _live_is_still_live(job, url)
        if job.get("cancelled") or job.get("stop_keep"):
            break
        if state is False:
            ended_paused = resumed      # the stream ended while the recording was paused
            break
        if state is None:
            unknown += 1
            if unknown > len(_LIVE_UNKNOWN_WAITS):
                break
            continue
        unknown = 0
        manual, resumed = resumed, False
        job.pop("resume_req", None)   # a second Resume press that came after the first was taken is not a Resume for the next pause
        job.pop("_live_check", None)
        job["status"] = "downloading"
        job.pop("progress", None)   # a run that ended cleanly printed 100 %, and the card would read Converting
        if manual:
            job.pop("live_reconnecting", None)
            job.pop("live_retries_max", None)
        else:
            attempts += 1
            reconnected = True
            job["live_reconnecting"] = attempts
            job["live_retries_max"] = _LIVE_MAX_RETRIES
        sid = f"{job_id}_r{len(segs) + 1}"   # attempts can start over, so it cannot name the piece
        cmd2 = [str(Path(out_dir) / f"{sid}.%(ext)s") if c == out_tmpl else c for c in cmd]
        base_s = _live_hms_to_s(job.get("live_time") or "00:00:00")
        base_kib = _live_size_kib(job.get("live_size")) or 0
        rc = _run_live_attempt(job, job_id, cmd2, base_s, base_kib)
        if job.get("cancelled"):
            break
        _live_run_ended(job)
        seg = _live_collect(sid, out_dir, ffmpeg, want_ext, audio_only)
        if not seg:
            if not job.get("pause_req"):
                break
            # Pause pressed before this run recorded anything: it still pauses. The next run uses this
            # run's name again, so what it left goes first.
            for p in glob.glob(os.path.join(glob.escape(str(out_dir)), f"{sid}.*")):
                try: os.remove(p)
                except OSError: pass
            continue
        segs.append(seg)
        recorded = _live_hms_to_s(job.get("live_time") or "00:00:00") - base_s
        if recorded < _LIVE_RECOVERED_S and ffmpeg:
            # live_time comes only from ffmpeg's stats lines, and a run can end without one
            # (time=N/A, a downloader that does not print it): measure the piece itself.
            probe = Path(ffmpeg).with_name(Path(ffmpeg).name.replace("ffmpeg", "ffprobe"))
            piece = int(_media_duration_s(probe, seg) or 0)
            if piece > recorded:
                recorded = piece
                job["live_time"] = _live_s_to_hms(base_s + piece)   # the next piece counts on from here
        _egm_log(f"live piece {len(segs)}: {recorded}s recorded after resume" if manual else
                 f"live piece {len(segs)}: {recorded}s recorded after reconnect {attempts}/{_LIVE_MAX_RETRIES}")
        if recorded >= _LIVE_RECOVERED_S:
            attempts = 0
            job.pop("live_reconnecting", None)   # only a stats line clears it otherwise: a run that printed none kept the old count on the card
    job.pop("live_reconnecting", None)
    job.pop("live_retries_max", None)
    job.pop("_live_check", None)
    if job.get("cancelled"):
        return "cancelled"
    if not segs:
        return None
    if len(segs) > 1:
        job["status"] = "converting"; job["speed"] = ""; job["eta"] = ""
        job.pop("progress", None)
        for n, s in enumerate(segs, 1):
            _live_av_note(ffmpeg, f"piece {n}", s)
        if not _live_join(job_id, out_dir, segs, ffmpeg):
            _live_keep_parts(job, job_id, out_dir, segs)
            job["warning"] = "The recording could not be joined into one file, so it was saved in separate parts."
            job["warning_key"] = "download.warning.live_parts"
        elif ended_paused:
            job["warning"] = "The stream ended while paused. Saved what was recorded."
            job["warning_key"] = "download.warning.live_ended_paused"
        elif reconnected:
            job["warning"] = "The stream was interrupted and reconnected. A few seconds may be missing or repeated."
            job["warning_key"] = "download.warning.live_gap"
        else:
            job["warning"] = "The recording was paused. The paused time is not in the file."
            job["warning_key"] = "download.warning.live_paused"
    elif ended_paused:
        job["warning"] = "The stream ended while paused. Saved what was recorded."
        job["warning_key"] = "download.warning.live_ended_paused"
    elif rc != 0 and not job.get("stop_keep") and not paused:
        job["warning"] = "The recording ended early. Saved what was captured."
        job["warning_key"] = "download.warning.live_partial"
    # Whatever is left of the retry runs ({job_id}_r2.mp4.part, the thumbnail an audio
    # job writes for --embed-thumbnail, the joined pieces) is removed here.
    for p in glob.glob(os.path.join(glob.escape(str(out_dir)), f"{job_id}_*")):
        try: os.remove(p)
        except OSError: pass
    # run_download delivers exactly this file. Picking by extension alone fails for
    # audio: the salvage is an .m4a stream copy whatever audio format was chosen.
    if job.get("_live_sync") and not audio_only:
        _live_trim_silent_start(job, ffmpeg, segs[0])
    if job.get("cancelled"):
        # Cancel pressed during the join or the cut (neither ffmpeg is registered to be killed): it still
        # discards, the "(part n)" files of a join that failed included (they no longer carry the job id)
        for p in job.pop("_live_parts", []):
            try: os.remove(p)
            except OSError: pass
        return "cancelled"
    job["_live_file"] = segs[0]
    _live_av_note(ffmpeg, "saved", segs[0])
    return "saved"

def _cleanup(job_id, out_dir):
    # {job_id}.* plus the extra pieces of an interrupted live recording ({job_id}_r2.*, {job_id}_join.*)
    for f in glob.glob(os.path.join(glob.escape(str(out_dir)), f"{job_id}.*")) + glob.glob(os.path.join(glob.escape(str(out_dir)), f"{job_id}_*")):
        try: os.remove(f)
        except Exception: pass

# ── Routes ─────────────────────────────────────────────────────────────────────

@app.errorhandler(500)
def _internal_error(e):
    """Unhandled exceptions land here. Electron spawns Flask with stdio ignored,
    so without this the traceback is lost — append it to egm_error.log so field
    failures are diagnosable (this is how first-launch 500s get captured)."""
    try:
        import traceback
        with open(get_data_dir() / "egm_error.log", "a", encoding="utf-8") as f:
            f.write("\n[" + time.strftime("%Y-%m-%d %H:%M:%S") + "] 500 on " + request.path + "\n")
            f.write(traceback.format_exc())
    except Exception:
        pass
    return jsonify({"error": "internal server error"}), 500

# ── Template warm-up ──────────────────────────────────────────────────────────
# Jinja compiles a template the first time it is rendered, and index.html's includes
# (the theme CSS alone is 680 KB) are compiled during that first render: about 150 ms
# on a fast machine, paid today by the Electron shell's first successful poll of GET /.
# The __main__ block renders index.html once in a background thread as soon as the
# server accepts connections, while the shell is still polling (the output is discarded;
# what matters is that the templates are now in Jinja's cache). index() and the warm-up
# take the same lock around their render, so a request that arrives mid-warm-up waits
# for the compile instead of repeating it in parallel, and a request that arrives before
# the warm-up has started compiles the templates itself exactly as today (the warm-up
# then finds them cached). Outside __main__ (tests, imports) the lock is never contended.
_TEMPLATES_LOCK = threading.Lock()

def _warm_templates(host=None, port=None):
    """Compile index.html and everything it includes into app.jinja_env's cache, after
    the server is listening when host and port are given. Never raises; a template that
    does not compile fails in its own request exactly as before."""
    try:
        if port is not None:
            import socket
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                try:
                    socket.create_connection((host, port), timeout=0.05).close()
                    break
                except OSError:
                    time.sleep(0.005)
        with _TEMPLATES_LOCK:
            app.jinja_env.get_template("index.html").render(egm_token="", platform_url="")
    except Exception:
        pass

@app.route("/")
def index():
    with _TEMPLATES_LOCK:
        return render_template("index.html", egm_token=_API_TOKEN, platform_url="https://egerena.com/apps/egm.html")

@app.route("/api/info", methods=["POST"])
def get_info():
    data = request.get_json(silent=True) or {}
    url  = _text(data.get("url")).strip()
    if not url: return jsonify({"error": "No URL provided"}), 400
    if not url.lower().startswith(("http://", "https://")):
        return jsonify({"error": "Only http and https URLs are supported",
                        "error_key": "fetch.error.url_scheme"}), 400
    try:
        r = _ytdlp("--no-playlist", "-j", url, timeout=60)
        if r.returncode != 0:
            err = [l for l in r.stderr.splitlines() if l.strip() and not l.startswith("WARNING")]
            raw = err[-1] if err else "yt-dlp error"
            code = _classify_error(raw)
            return jsonify({"error": raw,
                            "error_key": f"download.error.{code}" if code else None}), 400
        jl = next((l for l in r.stdout.splitlines() if l.strip().startswith("{")), None)
        if not jl: return jsonify({"error": "No metadata returned",
                                   "error_key": "fetch.error.no_metadata"}), 400
        info = json.loads(jl)
        return jsonify({"title": info.get("title",""), "thumbnail": info.get("thumbnail",""),
                        "thumbnails": _thumb_candidates(info),
                        "duration": info.get("duration"),
                        "uploader": info.get("uploader") or info.get("channel") or "",
                        "formats": _build_formats(info), "audio_formats": _build_audio_formats(info),
                        "width": info.get("width"), "height": info.get("height"),
                        "is_live": bool(info.get("is_live"))})
    except subprocess.TimeoutExpired: return jsonify({"error": "Timed out",
                                                      "error_key": "fetch.error.timeout"}), 400
    except Exception as e: return jsonify({"error": str(e),
                                           "error_key": (lambda c: f"download.error.{c}" if c else None)(_classify_error(str(e)))}), 400

def _video_key(e):
    """Site plus video id of a yt-dlp entry, so one video reached through two link forms is one entry.
    Empty when either is unknown, and for the Generic extractor, whose ids are not stable."""
    site = str(e.get("ie_key") or e.get("extractor_key") or "").lower()   # site data: a non-string must not drop the entry
    vid = str(e.get("id") or "")
    return f"{site}:{vid}" if site and site != "generic" and vid else ""

@app.route("/api/playlist", methods=["POST"])
def get_playlist():
    data = request.get_json(silent=True) or {}
    url  = _text(data.get("url")).strip()
    if not url: return jsonify({"error": "No URL provided"}), 400
    if not url.lower().startswith(("http://", "https://")):
        return jsonify({"error": "Only http and https URLs are supported"}), 400
    try:
        r = _ytdlp("--flat-playlist", "-j", url, timeout=90)
        lines = [l.strip() for l in r.stdout.splitlines() if l.strip().startswith("{")]
        entries = []
        for line in lines:
            try:
                e  = json.loads(line)
                eu = e.get("webpage_url") or e.get("url") or ""
                if eu and not eu.startswith("http"): eu = f"https://www.youtube.com/watch?v={eu}"
                th = (e.get("thumbnails") or [{}])[-1].get("url","") if e.get("thumbnails") else e.get("thumbnail","")
                entries.append({"url": eu, "title": e.get("title") or e.get("id") or "Unknown",
                                 "thumbnail": th, "duration": e.get("duration"),
                                 "uploader": e.get("uploader") or e.get("channel") or "",
                                 "vkey": _video_key(e)})
            except Exception: continue
        if not entries: return jsonify({"is_playlist": False}), 200
        pl = ""
        for l in r.stderr.splitlines():
            if "Downloading playlist:" in l: pl = l.split("Downloading playlist:")[-1].strip(); break
        return jsonify({"is_playlist": True, "playlist_title": pl, "entries": entries})
    except subprocess.TimeoutExpired: return jsonify({"error": "Timed out"}), 400
    except Exception as e: return jsonify({"error": str(e)}), 400

@app.route("/api/download", methods=["POST"])
def start_download():
    data = request.get_json(silent=True) or {}
    url  = _text(data.get("url")).strip()
    if not url: return jsonify({"error": "No URL provided"}), 400
    if not url.lower().startswith(("http://", "https://")):
        return jsonify({"error": "Only http and https URLs are supported"}), 400
    job_id = uuid.uuid4().hex[:10]
    dl_dir = data.get("download_dir") or _get_last_folder() or str(Path.home())

    ok, resolved_dir, err = _validate_download_dir(dl_dir)
    if not ok:
        return jsonify({"error": err}), 400
    dl_dir = resolved_dir

    # #13 — format_id validation: only safe yt-dlp selector characters allowed
    raw_format_id = _text(data.get("format_id"))
    if raw_format_id and not _re.fullmatch(r'[A-Za-z0-9_+\-]+', raw_format_id):
        return jsonify({"error": "Invalid format_id"}), 400

    # #12 — bitrate validation: extract bitrate from m4a_NNN / opus_NNN and range-check
    audio_quality = _text(data.get("audio_quality")) or "320"
    if audio_quality.startswith(("m4a_", "opus_")):
        _bitrate_str = audio_quality.split("_", 1)[1]
        if not (_bitrate_str.isdigit() and 32 <= int(_bitrate_str) <= 320):
            return jsonify({"error": "Invalid audio bitrate"}), 400

    with _jobs_lock:
        if len(jobs) >= MAX_JOBS:
            return jsonify({"error": "Too many jobs — please restart the app to clear history"}), 429
        jobs[job_id] = {"status": "queued", "url": url,
                        "title": data.get("title",""), "proc": None, "cancelled": False,
                        "download_dir": dl_dir, "format": data.get("format", "video"),
                        "thumbnail": data.get("thumbnail", ""),
                        "live": bool(data.get("is_live"))}
    threading.Thread(target=_run_download_slot,
                     args=(job_id, url, data.get("format","video"),
                           raw_format_id or None, dl_dir,
                           data.get("audio_codec") or "",
                           _clamp_int(data.get("concurrent_fragments"), 1, 1, 16),
                           audio_quality,
                           (int(data.get("video_height")) if str(data.get("video_height","")) in ("360","480","720","1080","1440","2160","4320") else None),
                           bool(data.get("subtitles", False)),
                           bool(data.get("embed_metadata", True)),
                           data.get("output_format", "mp4_h264"),
                           bool(data.get("hdr", False)),
                           _clean_sponsorblock_categories(data.get("sponsorblock_categories"))),
                     daemon=True).start()
    return jsonify({"job_id": job_id})

@app.route("/api/cancel/<job_id>", methods=["POST"])
def cancel_download(job_id):
    with _jobs_lock:
        job = jobs.get(job_id)
        if not job: return jsonify({"error": "Job not found"}), 404
        if job.get("status") not in ("downloading", "queued", "converting", "paused"):
            return jsonify({"error": "Not downloading"}), 400
        job["cancelled"] = True
        proc = job.get("proc")
    # Release lock before kill — _kill_proc is slow and shouldn't hold the lock
    if proc:
        _kill_proc(proc)
    # Don't set status here — the worker thread sets it to "cancelled"
    # after proc.wait() confirms the process is dead and temp files are cleaned up.
    # Setting it here would race with the worker and could cause clearCompleted
    # to remove the card before the file cleanup is complete.
    return jsonify({"success": True})

@app.route("/api/stop/<job_id>", methods=["POST"])
def stop_and_keep(job_id):
    """Live recordings only: stop the download but keep what was captured
    (cancel_download throws it away). The worker thread salvages the partial
    file after the process is dead, same hand off as cancel."""
    with _jobs_lock:
        job = jobs.get(job_id)
        if not job: return jsonify({"error": "Job not found"}), 404
        status = job.get("status")
        if not job.get("live") or not (status in ("downloading", "paused") or (status == "converting" and job.get("_live_check"))):
            return jsonify({"error": "Not a live recording in progress"}), 400
        job["stop_keep"] = True
        proc = job.get("proc")
    if proc:
        _kill_proc(proc)
    return jsonify({"success": True})

@app.route("/api/pause/<job_id>", methods=["POST"])
def pause_live(job_id):
    """Live recordings only, while they record (not while they reconnect): end the run and keep its
    piece, like Stop and save, but the worker then waits with no process running until Resume, Stop
    and save or Cancel (_live_pause). The time while paused is not recorded."""
    with _jobs_lock:
        job = jobs.get(job_id)
        if not job: return jsonify({"error": "Job not found"}), 404
        if (not job.get("live") or job.get("status") != "downloading" or not job.get("live_time")
                or job.get("live_reconnecting") or job.get("pause_req")
                or job.get("stop_keep") or job.get("cancelled")):
            return jsonify({"error": "Not a live recording that can be paused"}), 400
        job["pause_req"] = True
        proc = job.get("proc")
    if proc:
        _kill_proc(proc)
    return jsonify({"success": True})

@app.route("/api/resume/<job_id>", methods=["POST"])
def resume_live(job_id):
    """A paused live recording: check the stream is still live, then record from what is live now."""
    with _jobs_lock:
        job = jobs.get(job_id)
        if not job: return jsonify({"error": "Job not found"}), 404
        if job.get("status") != "paused" or job.get("stop_keep") or job.get("cancelled"):
            return jsonify({"error": "Not a paused recording"}), 400
        job["resume_req"] = True
    return jsonify({"success": True})

@app.route("/api/live-jobs")
def live_jobs():
    """The live recordings that are recording, paused or being saved, for the shell's quit question."""
    with _jobs_lock:
        out = [{"id": k, "status": j.get("status")} for k, j in jobs.items()
               if j.get("live") and j.get("status") in ("downloading", "converting", "paused")]
    return jsonify({"jobs": out})

@app.route("/api/status/<job_id>")
def check_status(job_id):
    with _jobs_lock:
        job = jobs.get(job_id)
        if not job: return jsonify({"error": "Job not found"}), 404
        status = job["status"]
        thumb = job.get("thumb_pending")
        resp = {"status": status, "error": job.get("error"), "error_code": job.get("error_code"),
                "filename": job.get("filename"), "progress": job.get("progress", 0),
                "speed": job.get("speed", ""), "eta": job.get("eta", ""),
                "filesize": job.get("filesize", ""),
                "encoder": job.get("encoder") if status == "converting" else None}
        if job.get("live"):
            resp["live_time"] = job.get("live_time", ""); resp["live_size"] = job.get("live_size", "")
            if job.get("live_reconnecting"):
                resp["live_reconnecting"] = job["live_reconnecting"]; resp["live_retries_max"] = job.get("live_retries_max", 0)
        if job.get("warning_key"):
            resp["warning"] = job.get("warning", ""); resp["warning_key"] = job["warning_key"]
        # Remove completed jobs from memory once the UI has consumed the result.
        if status in ("done", "error", "cancelled") and job.get("_ack"):
            jobs.pop(job_id, None)
        elif status in ("done", "error", "cancelled"):
            job["_ack"] = True   # mark — will be removed on next poll
    out = jsonify(resp)
    if thumb and thumb in _thumb_pending:
        out.headers["X-EGM-Thumbnail"] = thumb   # read by the shell's main process (History thumbnails in main.js)
    return out

@app.route("/api/settings")
def get_settings():
    s = _load_settings()
    return jsonify({
        "last_folder":             s.get("last_folder", ""),
        "concurrency":             s.get("concurrency", 6),
        "fragments":               s.get("fragments", 4),
        "settings_open":           s.get("settings_open", True),
        "upd_open":                s.get("upd_open", False),
        "ck_open":                 s.get("ck_open", False),
        "quit_on_done":            s.get("quit_on_done", False),
        "check_updates_on_launch": s.get("check_updates_on_launch", False),
        "last_seen_version":       s.get("last_seen_version", ""),
        # Promoted UI controls — must be returned so frontend can restore on init.
        # Without these, defaults always win regardless of what was saved.
        "subtitles":               s.get("subtitles", False),
        "embed_metadata":          s.get("embed_metadata", True),
        "output_format":           s.get("output_format", "mp4_h264"),
        "default_audio_format":    s.get("default_audio_format", "320"),
        "theme":                   s.get("theme", ""),
        "yt_dlp_channel":          s.get("yt_dlp_channel", "stable"),
        "ffmpeg_channel":          s.get("ffmpeg_channel", "stable"),
        "favorite_themes":         s.get("favorite_themes", []),
        "random_theme_on_launch":  s.get("random_theme_on_launch", False),
        "random_theme_scope":      s.get("random_theme_scope", "favorites"),
        "language":                _get_language_setting(s),
        "show_language_selector":  s.get("show_language_selector", True),
        "show_settings_panel":     s.get("show_settings_panel", True),
        "show_footer":             s.get("show_footer", True),
        "upscale_to_quality":      s.get("upscale_to_quality", False),
        "sponsorblock_enabled":    s.get("sponsorblock_enabled", False),
        "sponsorblock_categories": s.get("sponsorblock_categories", list(SPONSORBLOCK_CATEGORIES)),
    })

@app.route("/api/language/<code>")
def get_language(code):
    # Allowlist gate BEFORE any path is built — never interpolate a raw code.
    if code not in SUPPORTED_LANGUAGES:
        return jsonify({"error": "unsupported language"}), 400
    try:
        return jsonify(json.loads((LANGUAGES_DIR / (code + ".json")).read_text(encoding="utf-8")))
    except Exception:
        return jsonify({"error": "language file unavailable"}), 404

@app.route("/api/settings/save", methods=["POST"])
def save_settings():
    data = request.get_json(silent=True) or {}
    ALLOWED = {"last_folder", "concurrency", "fragments", "settings_open",
               "upd_open", "ck_open", "quit_on_done",
               "last_seen_version", "window_bounds", "window_maximized", "check_updates_on_launch", "theme",
               "subtitles", "embed_metadata", "output_format",
               "default_audio_format", "default_video_format",
               "yt_dlp_channel", "ffmpeg_channel",
               "favorite_themes", "random_theme_on_launch", "random_theme_scope",
               "language", "show_language_selector", "show_settings_panel", "show_footer", "upscale_to_quality",
               "sponsorblock_enabled", "sponsorblock_categories"}
    if "last_folder" in data:
        folder = data["last_folder"]
        if folder:
            # Same check as every other download folder, and BEFORE anything touches
            # the disk: this route also receives the whole settings object of an
            # imported export file, which can come from anyone. The old code created
            # the directory first, never validated it, and stored the raw value of
            # any type -- and the startup cleanup deletes files in the stored folder.
            ok, resolved, _err = (_validate_download_dir(folder) if isinstance(folder, str)
                                  else (False, "", ""))
            if ok:
                try: Path(resolved).mkdir(parents=True, exist_ok=True)
                except Exception: pass
                data["last_folder"] = resolved
            else:
                data.pop("last_folder", None)
    # Sanitize favorites / random-theme settings — defense-in-depth (the UI already
    # validates, but never trust client input). Keep only valid theme keys, capped.
    if "favorite_themes" in data:
        fav = data.get("favorite_themes")
        if isinstance(fav, list):
            cleaned, seen = [], set()
            for _k in fav:
                if isinstance(_k, str) and _re.fullmatch(r"[a-z0-9-]+", _k) and _k not in seen:
                    seen.add(_k); cleaned.append(_k)
                    if len(cleaned) >= 1000: break
            data["favorite_themes"] = cleaned
        else:
            data.pop("favorite_themes", None)
    if data.get("random_theme_scope") not in (None, "favorites", "all"):
        data.pop("random_theme_scope", None)
    if "random_theme_on_launch" in data:
        data["random_theme_on_launch"] = bool(data["random_theme_on_launch"])
    # i18n — same allowlist as detection and /api/language: reject unknown codes.
    if "language" in data and data.get("language") not in SUPPORTED_LANGUAGES:
        data.pop("language", None)
    if "show_language_selector" in data:
        data["show_language_selector"] = bool(data["show_language_selector"])
    if "show_settings_panel" in data:
        data["show_settings_panel"] = bool(data["show_settings_panel"])
    if "show_footer" in data:
        data["show_footer"] = bool(data["show_footer"])
    if "upscale_to_quality" in data:
        data["upscale_to_quality"] = bool(data["upscale_to_quality"])
    if "sponsorblock_enabled" in data:
        data["sponsorblock_enabled"] = bool(data["sponsorblock_enabled"])
    if "sponsorblock_categories" in data:
        data["sponsorblock_categories"] = _clean_sponsorblock_categories(data["sponsorblock_categories"])
    _clean_setting_types(data)
    _save_settings({k: v for k, v in data.items() if k in ALLOWED})
    return jsonify({"ok": True})

_SETTING_FLAGS = ("settings_open", "upd_open", "ck_open", "quit_on_done", "window_maximized",
                  "check_updates_on_launch", "subtitles", "embed_metadata")
_SETTING_CHOICES = {
    "output_format":        ("mp4_h264", "mp4_h265", "mp4", "mkv"),
    "default_audio_format": ("320", "192", "128", "flac", "m4a_256", "opus_192", "opus_128"),
    "yt_dlp_channel":       ("stable", "nightly"),
    "ffmpeg_channel":       ("stable", "nightly"),
    "random_theme_scope":   ("favorites", "all"),
}
_SETTING_WORDS = {"theme": r"[a-z0-9-]{1,64}", "default_video_format": r"[A-Za-z0-9_.+-]{1,32}",
                  "last_seen_version": r"[0-9][0-9.]{0,31}"}

def _clean_setting_types(data):
    """The settings route also stores whole imported settings files, which can come from
    anyone: keep each key only with the type and values the page itself writes."""
    for k in _SETTING_FLAGS:
        if k in data:
            data[k] = bool(data[k])
    for k, hi in (("concurrency", 20), ("fragments", 16)):
        if k in data:
            v = data[k]
            n = None if isinstance(v, bool) else _clamp_int(v, None, 1, hi)
            if n is None:
                data.pop(k)
            else:
                data[k] = n
    for k, choices in _SETTING_CHOICES.items():
        if k in data and not (isinstance(data[k], str) and data[k] in choices):
            data.pop(k)
    for k, pattern in _SETTING_WORDS.items():
        if k in data and not (isinstance(data[k], str) and _re.fullmatch(pattern, data[k])):
            data.pop(k)
    if "window_bounds" in data:
        b = data["window_bounds"]
        ok = isinstance(b, dict) and set(b) == {"x", "y", "width", "height"} and all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 100000 for v in b.values())
        if ok:
            data["window_bounds"] = {k: int(v) for k, v in b.items()}
        else:
            data.pop("window_bounds")

@app.route("/api/open-folder", methods=["POST"])
def open_folder():
    data   = request.get_json(silent=True) or {}
    folder = data.get("folder", _get_last_folder() or str(Path.home()))
    try:
        path = Path(folder) if isinstance(folder, str) and folder else None
        found = path is not None and path.is_dir()
    except (OSError, ValueError):   # a name too long for the system, a null character
        found = False
    if not found:
        return jsonify({"error": "Folder not found"}), 400
    try:
        if sys.platform == "win32": os.startfile(str(path))
        elif sys.platform == "darwin": _popen("open", str(path))
        else: _popen("xdg-open", str(path))
        return jsonify({"success": True})
    except Exception as e: return jsonify({"error": str(e)}), 500

@app.route("/api/rename", methods=["POST"])
def rename_file():
    data = request.get_json(silent=True) or {}
    job_id, new_name = _text(data.get("job_id")).strip(), _text(data.get("name")).strip()
    if not job_id or not new_name: return jsonify({"error": "job_id and name required"}), 400
    job = jobs.get(job_id)
    if not job or job.get("status") != "done": return jsonify({"error": "Not complete"}), 404
    old_path = Path(job["file"])
    if not old_path.exists(): return jsonify({"error": "File not found"}), 404
    ext  = old_path.suffix
    safe = _safe_filename(new_name.removesuffix(ext), ext)
    new_path = old_path.parent / safe
    n, stem  = 1, Path(safe).stem
    while new_path.exists() and new_path != old_path:
        new_path = old_path.parent / f"{stem} ({n}){ext}"; n += 1
    try:
        old_path.rename(new_path)
        job["file"] = str(new_path); job["filename"] = new_path.name
        return jsonify({"success": True, "filename": new_path.name})
    except ValueError as e: return jsonify({"error": str(e)}), 400   # e.g. a null character in the name
    except Exception as e: return jsonify({"error": str(e)}), 500

# ── Update system ──────────────────────────────────────────────────────────────
def _get_ytdlp_version():
    try: return _run(*_PY_CMD, "-m", "yt_dlp", "--ignore-config", "--version", timeout=10).stdout.strip()
    except Exception: return "unknown"

def _get_ffmpeg_version():
    exe = FFMPEG_DIR / "ffmpeg.exe"
    if not exe.exists(): return "not installed"
    tag = _get_ffmpeg_installed_tag()
    if tag: return tag
    try:
        r = _run(str(exe), "-version", timeout=10)
        parts = (r.stdout.splitlines()[0] if r.stdout else "").split()
        return parts[2] if len(parts) > 2 else "unknown"
    except Exception: return "unknown"

def _get_ffmpeg_installed_tag():
    try: return FFMPEG_TAG_FILE.read_text().strip()
    except Exception: return ""


# ── Short-TTL cache for GitHub "latest release" lookups ──────────────────────
# These endpoints are unauthenticated (60 req/hour/IP, shared with everything
# else on the user's network). A burst of Check-for-Updates clicks or several
# passive refreshes could exhaust the budget and silently degrade every
# version display to "unknown". Successful responses are cached briefly;
# failures are never cached, so a transient error retries immediately.
_GH_CACHE: dict = {}
_GH_CACHE_TTL = 600  # seconds

def _gh_latest_json(url: str):
    """GET a GitHub releases/latest endpoint with a short success-only TTL cache.
    Returns the parsed JSON dict, or raises on failure (caller handles)."""
    now = time.time()
    hit = _GH_CACHE.get(url)
    if hit and now - hit[0] < _GH_CACHE_TTL:
        return hit[1]
    req = urllib.request.Request(url, headers={"User-Agent": "EGM-Downloader"})
    with _safe_urlopen(req, HTTP_TIMEOUT_SHORT) as r:
        data = json.loads(r.read())
    _GH_CACHE[url] = (now, data)
    return data


def _get_latest_ffmpeg_tag():
    try:
        return _gh_latest_json("https://api.github.com/repos/BtbN/FFmpeg-Builds/releases/latest").get("tag_name","unknown")
    except Exception: return "unknown"

def _get_latest_ytdlp_version(channel=None):
    if channel is None:
        channel = _load_settings().get("yt_dlp_channel", "stable")
    repo = "yt-dlp/yt-dlp-nightly-builds" if channel == "nightly" else "yt-dlp/yt-dlp"
    try:
        return _gh_latest_json(f"https://api.github.com/repos/{repo}/releases/latest").get("tag_name","unknown")
    except Exception: return "unknown"

update_status: dict = {}

def _get_mutagen_version() -> str:
    try:
        return importlib.metadata.version("mutagen")
    except Exception:
        return "not installed"


def _get_latest_mutagen_version() -> str:
    try:
        req = urllib.request.Request("https://pypi.org/pypi/mutagen/json", headers={"User-Agent": "EGM-Downloader"})
        with _safe_urlopen(req, HTTP_TIMEOUT_SHORT) as r:
            return json.loads(r.read())["info"]["version"]
    except Exception:
        return "unknown"


OPTLIBS = ["curl-cffi", "brotli", "pycryptodomex", "websockets", "certifi"]

def _get_optlibs_versions() -> dict:
    importlib.invalidate_caches()  # see dists installed while the app is running
    result = {}
    for lib in OPTLIBS:
        try:
            result[lib] = importlib.metadata.version(lib)
        except Exception:
            result[lib] = "not installed"
    return result

def _parse_simple_version(v):
    """Parses a plain 'X.Y.Z'-style version string into a comparable tuple.
    Returns None for anything that doesn't cleanly split into integers
    (pre-releases, beta tags, etc.) -- callers should skip those rather than
    guess at ordering."""
    try:
        return tuple(int(p) for p in v.split("."))
    except (ValueError, AttributeError):
        return None

# yt-dlp's curl_cffi support has a hard version ceiling (see requirements.txt's
# curl_cffi pin and the comment there). Kept in sync manually across four
# places -- requirements.txt (both), this constant, the do_optlibs pip spec
# below, and windows/launch.py's two bootstrap installs --
# test_curl_cffi_ceiling_also_enforced_on_every_live_update_path holds the
# code-side three together; test_curl_cffi_stays_within_yt_dlps_supported_
# version_range covers requirements.txt.
_CURL_CFFI_CEILING = (0, 18, 0)

def _get_latest_optlibs_versions() -> dict:
    def _one(lib):
        try:
            req = urllib.request.Request(f"https://pypi.org/pypi/{lib}/json", headers={"User-Agent": "EGM-Downloader"})
            with _safe_urlopen(req, HTTP_TIMEOUT_SHORT) as r:
                data = json.loads(r.read())
            if lib == "curl-cffi":
                # Report the latest version actually installable within
                # yt-dlp's supported range, not PyPI's raw latest -- otherwise
                # "Update Plugins" nags forever for an update that would just
                # break Kick (and every other impersonation-dependent site)
                # again, and clicking it would silently reinstall a version
                # that can't work.
                best = None
                for v in data.get("releases", {}):
                    parsed = _parse_simple_version(v)
                    if parsed is None or parsed >= _CURL_CFFI_CEILING:
                        continue
                    if best is None or parsed > best:
                        best = parsed
                if best is not None:
                    return lib, ".".join(str(p) for p in best)
            return lib, data["info"]["version"]
        except Exception:
            return lib, "unknown"
    result = {}
    # 5 independent PyPI calls -- sequential was up to 5x HTTP_TIMEOUT_SHORT (75s)
    # worst case, blocking /api/check-updates the whole time. Parallelized so the
    # bound is one slow call, not the sum of all five.
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(OPTLIBS)) as ex:
        for lib, version in ex.map(_one, OPTLIBS):
            result[lib] = version
    return result


# What _ytdlp_ejs_pin returns when the read itself failed: a failure to report, not a yt-dlp without one
EJS_PIN_UNREADABLE = "could not read"

def _ytdlp_ejs_pin():
    """The yt-dlp-ejs version the installed yt-dlp requires (it pins it with ==), or None. yt-dlp loads
    its YouTube solver script from that package first and refuses another version, falling back to a
    GitHub download. Read by a child process, which sees the packages yt-dlp itself runs on. A child
    that times out, fails to start or exits non zero gives EJS_PIN_UNREADABLE."""
    code = "import importlib.metadata as m\nprint('\\n'.join(m.requires('yt-dlp') or []))"
    try:
        r = _run_yt(*_PY_CMD, "-c", code, timeout=30)
    except Exception:
        return EJS_PIN_UNREADABLE
    if r.returncode != 0:
        return EJS_PIN_UNREADABLE
    out = r.stdout
    for line in (out or "").splitlines():
        m = _re.match(r"\s*yt-dlp-ejs==([0-9][0-9A-Za-z.]*)\s*;\s*extra\s*==\s*['\"]default['\"]\s*$", line)
        if m:
            return m.group(1)
    return None

def _ytdlp_ejs_paired():
    """False only when the installed yt-dlp names a yt-dlp-ejs version and another one (or none) is
    installed, read the same way as the pin, without the network. Check for Updates then offers yt-dlp
    again, and Update Plugins pairs the solver after it. A yt-dlp that names none, or a failed read: True."""
    pin = _ytdlp_ejs_pin()
    if pin in (None, EJS_PIN_UNREADABLE):
        return True
    code = ("import importlib.metadata as m\n"
            "try: print(m.version('yt-dlp-ejs'))\n"
            "except m.PackageNotFoundError: print('')")
    try:
        r = _run_yt(*_PY_CMD, "-c", code, timeout=30)
    except Exception:
        return True
    return r.returncode != 0 or r.stdout.strip() == pin

def _install_ytdlp_ejs(log, failed):
    """Install, after a yt-dlp update, the solver package that yt-dlp names, so the pair never drifts."""
    pin = _ytdlp_ejs_pin()
    if pin == EJS_PIN_UNREADABLE:
        log("yt-dlp-ejs: could not read which solver version this yt-dlp needs")
        failed.append("yt-dlp-ejs")
        return
    if not pin:
        log("yt-dlp-ejs: this yt-dlp names no solver package, so it downloads the script when needed")
        return
    r = _run(*_PY_CMD, "-m", "pip", "install", "--isolated", "--disable-pip-version-check", "--no-cache-dir", f"yt-dlp-ejs=={pin}", timeout=120, env=_pip_env())
    if r.returncode == 0:
        log(f"yt-dlp-ejs -> {pin}")
    else:
        err = (r.stderr.strip().splitlines() or ["unknown error"])[-1]
        log(f"yt-dlp-ejs update failed: {err}")
        failed.append("yt-dlp-ejs")

def _run_update(do_ytdlp, do_ffmpeg, do_mutagen=False, do_optlibs=False):
    global update_status
    update_status = {"running": True, "log": [], "done": False, "error": None}
    def log(m): _egm_log(f"{m}"); update_status["log"].append(m)
    failed = []   # parts that did not install: the run then ends with an error, not "done"
    try:
        if do_ytdlp:
            channel = _load_settings().get("yt_dlp_channel", "stable")
            if channel == "nightly":
                log("Installing yt-dlp nightly...")
                # --no-cache-dir (on every pip run): the URL never changes, so pip's cache saves nothing here, and
                # one bad entry in the person's own pip cache ended every nightly update with "empty file" until purged.
                r = _run(*_PY_CMD, "-m", "pip", "install", "--isolated", "--disable-pip-version-check", "--no-cache-dir", "--upgrade",
                         "--force-reinstall",
                         "https://github.com/yt-dlp/yt-dlp-nightly-builds/releases/latest/download/yt-dlp.tar.gz",
                         timeout=120, env=_pip_env())
            else:
                latest_ver = _get_latest_ytdlp_version("stable")
                if latest_ver and latest_ver != "unknown":
                    log(f"Installing yt-dlp stable {latest_ver}...")
                    r = _run(*_PY_CMD, "-m", "pip", "install", "--isolated", "--disable-pip-version-check", "--no-cache-dir",
                             f"yt-dlp=={latest_ver}", "--force-reinstall",
                             timeout=120, env=_pip_env())
                else:
                    log("Installing yt-dlp stable (latest)...")
                    r = _run(*_PY_CMD, "-m", "pip", "install", "--isolated", "--disable-pip-version-check", "--no-cache-dir", "--upgrade",
                             "--force-reinstall", "yt-dlp", timeout=120, env=_pip_env())
            v = _get_ytdlp_version()
            if r.returncode == 0:
                log(f"yt-dlp -> {v}")
                _install_ytdlp_ejs(log, failed)
            else:
                err = (r.stderr.strip().splitlines() or ["unknown error"])[-1]
                log(f"yt-dlp update failed: {err}")
                failed.append("yt-dlp")
        if do_ffmpeg:
            log("Downloading latest ffmpeg...")
            FFMPEG_DIR.mkdir(exist_ok=True)
            tmp = FFMPEG_DIR / "ffmpeg_update.zip"
            ffmpeg_url = _get_ffmpeg_url()
            req = urllib.request.Request(ffmpeg_url, headers={"User-Agent": "EGM-Downloader"})
            with _safe_urlopen(req, HTTP_TIMEOUT_LONG) as r, open(tmp, "wb") as f:
                shutil.copyfileobj(r, f)
            ok, msg = _verify_upstream_checksum(tmp, "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/checksums.sha256", os.path.basename(ffmpeg_url))
            log(msg)
            if not ok:
                tmp.unlink(missing_ok=True)
                update_status["error"] = "Checksum mismatch — update aborted"
                update_status["done"]  = True
                return
            log("Extracting...")
            stage = _ffmpeg_stage()
            try:
                with zipfile.ZipFile(tmp, "r") as z:
                    for m in z.namelist():
                        if ".." in m.replace("\\", "/").split("/") or m.startswith(("/", "\\")):
                            continue
                        fn = Path(m).name
                        if fn in ("ffmpeg.exe","ffprobe.exe"):
                            with z.open(m) as src, open(stage/fn,"wb") as dst:
                                shutil.copyfileobj(src, dst)
                _place_ffmpeg(stage)
            finally:
                shutil.rmtree(stage, ignore_errors=True)
                tmp.unlink(missing_ok=True)
            try: FFMPEG_TAG_FILE.write_text(_get_latest_ffmpeg_tag() + " · " + _load_settings().get("ffmpeg_channel", "stable"))
            except Exception: pass
            log(f"ffmpeg -> {_get_ffmpeg_version()}")
        if do_mutagen:
            log("Updating mutagen...")
            r = _run(*_PY_CMD, "-m", "pip", "install", "--isolated", "--disable-pip-version-check", "--no-cache-dir", "--upgrade",
                     "mutagen", "--break-system-packages", timeout=60, env=_pip_env())
            if r.returncode == 0:
                log(f"mutagen -> {_get_mutagen_version()}")
            else:
                err = (r.stderr.strip().splitlines() or ["unknown error"])[-1]
                log(f"mutagen update failed: {err}")
                failed.append("mutagen")
        if do_optlibs:
            log("Updating optional libraries...")
            r = _run(*_PY_CMD, "-m", "pip", "install", "--isolated", "--disable-pip-version-check", "--no-cache-dir", "--upgrade",
                     "curl-cffi<0.18.0", "brotli", "pycryptodomex", "websockets", "certifi",
                     "--break-system-packages", timeout=120, env=_pip_env())
            if r.returncode == 0:
                vers = _get_optlibs_versions()
                log("optional libs -> " + ", ".join(f"{k} {v}" for k, v in vers.items()))
            else:
                err = (r.stderr.strip().splitlines() or ["unknown error"])[-1]
                log(f"optional libs update failed: {err}")
                failed.append("optional libraries")
        if failed:
            update_status["error"] = "Update failed: " + ", ".join(failed)
        else:
            log("All done.")
            update_status["done"] = True
    except Exception as e:
        log(f"Error: {e}"); update_status["error"] = str(e)
    finally:
        update_status["running"] = False

@app.route("/api/check-updates")
def check_updates():
    # Local version reads are cheap and stay inline; the four network
    # "latest" lookups fan out concurrently — sequential was the sum of
    # every timeout, so one slow endpoint stalled the whole response.
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=4) as _pool:
        _f_ly = _pool.submit(_get_latest_ytdlp_version)
        _f_lf = _pool.submit(_get_latest_ffmpeg_tag)
        _f_lm = _pool.submit(_get_latest_mutagen_version)
        _f_ol = _pool.submit(_get_latest_optlibs_versions)
        cy, cf = _get_ytdlp_version(), _get_ffmpeg_version()
        cm, oc = _get_mutagen_version(), _get_optlibs_versions()
        ly, lf = _f_ly.result(), _f_lf.result()
        lm, ol = _f_lm.result(), _f_ol.result()
    settings = _load_settings()
    ytdlp_ch  = settings.get("yt_dlp_channel", "stable")
    ffmpeg_ch = settings.get("ffmpeg_channel", "stable")
    ytdlp_ok   = cy != "unknown" and cy == ly and _ytdlp_ejs_paired()
    mutagen_ok = cm != "not installed" and lm != "unknown" and cm == lm
    optlibs_updates = sum(
        1 for lib in oc
        if oc[lib] != "not installed" and ol.get(lib, "unknown") != "unknown" and oc[lib] != ol[lib]
    )
    optlibs_ok = optlibs_updates == 0 and all(v != "not installed" for v in oc.values())
    return jsonify({
        "ytdlp":   {"current": cy, "latest": ly, "up_to_date": ytdlp_ok, "channel": ytdlp_ch},
        "ffmpeg":  {"current": cf, "latest": lf,
                    # Tag AND channel must both match: the two BtbN channels can
                    # share a version tag, so a tag-only compare right after a
                    # channel switch would claim "up to date" while the installed
                    # build is still from the other channel (and the switch toast
                    # says "Update via Plugins to apply"). Legacy tag files with
                    # no " · channel" suffix skip the channel check (pre-suffix
                    # installs keep the old behavior until their next update).
                    "up_to_date": cf not in ("not installed","unknown") and lf != "unknown"
                                  and cf.split(" ")[0] == lf
                                  and (" · " not in cf or cf.split(" · ")[1] == ffmpeg_ch),
                    "channel": ffmpeg_ch},
        "mutagen": {"current": cm, "latest": lm, "up_to_date": mutagen_ok},
        "optlibs": {"current": oc, "latest": ol, "updates_available": optlibs_updates, "up_to_date": optlibs_ok},
    })

@app.route("/api/run-update", methods=["POST"])
def run_update():
    with _update_lock:
        if update_status.get("running"): return jsonify({"error": "Already running"}), 409
        update_status["running"] = True
    data = request.get_json(silent=True) or {}
    threading.Thread(target=_run_update,
                     args=(bool(data.get("ytdlp", True)),
                           bool(data.get("ffmpeg", False)),
                           bool(data.get("mutagen", False)),
                           bool(data.get("optlibs", False))),
                     daemon=True).start()
    return jsonify({"started": True})

@app.route("/api/cookies/status")
def cookies_status():
    """Return whether cookies.txt is present — for optional UI use."""
    exists = COOKIES_FILE.exists() and COOKIES_FILE.stat().st_size > 0
    age_days = None
    if exists:
        saved_at = _load_settings().get("cookies_saved_at")
        if saved_at is None:
            # Fallback: use file mtime when settings don't have the timestamp
            # (fresh install or settings reset while cookies are loaded)
            saved_at = int(COOKIES_FILE.stat().st_mtime)
        age_days = int((time.time() - saved_at) / 86400)
    return jsonify({"active": exists, "path": str(COOKIES_FILE), "age_days": age_days})

@app.route("/api/cookies/save", methods=["POST"])
def cookies_save():
    data = request.get_json(silent=True) or {}
    text = _text(data.get("content")).strip()
    if not text:
        return jsonify({"error": "No content provided"}), 400
    if len(text) > 1 * 1024 * 1024:  # 1 MB cap for cookies content
        return jsonify({"error": "Cookies file too large (max 1 MB)"}), 413
    try:
        _atomic_write_text(COOKIES_FILE, text, owner_only=True)
        _save_settings({"cookies_saved_at": int(time.time())})
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/cookies/clear", methods=["POST"])
def cookies_clear():
    try:
        if COOKIES_FILE.exists():
            COOKIES_FILE.unlink()
        _save_settings({"cookies_saved_at": None})
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


def _get_latest_deno_version() -> str:
    try:
        return _gh_latest_json("https://api.github.com/repos/denoland/deno/releases/latest").get("tag_name", "unknown").lstrip("v")
    except Exception:
        return "unknown"

@app.route("/api/deno/status")
def deno_status():
    """Installed Deno version; latest/up_to_date only when explicitly requested
    (?latest=1, i.e. Check for Updates) — passive grid loads show the same
    "—" placeholder as the other plugins and skip the GitHub API call."""
    installed = DENO_EXE.exists()
    version   = _get_deno_version() if installed else "not installed"
    latest    = _get_latest_deno_version() if request.args.get("latest") == "1" else None
    up_to_date = None
    if latest and latest != "unknown" and installed and version not in ("unknown", "not installed"):
        up_to_date = version == latest
    return jsonify({"installed": installed, "version": version, "latest": latest,
                    "up_to_date": up_to_date})

deno_install_status: dict = {}

def _run_deno_install():
    global deno_install_status
    deno_install_status = {"running": True, "log": [], "done": False, "error": None}
    def log(m): _egm_log(f"{m}"); deno_install_status["log"].append(m)
    tmp = DENO_DIR / "deno_tmp.zip"
    try:
        DENO_DIR.mkdir(parents=True, exist_ok=True)
        log("Fetching latest Deno release info...")

        # Resolve the actual download URL via the GitHub API (avoids 302 redirect issues)
        release = _gh_latest_json("https://api.github.com/repos/denoland/deno/releases/latest")
        tag = release.get("tag_name", "")
        assets = release.get("assets", [])
        url = next(
            (a["browser_download_url"] for a in assets
             if a["name"] == "deno-x86_64-pc-windows-msvc.zip"),
            DENO_ZIP_URL)  # fallback to latest redirect URL
        version_label = tag or "latest"
        log(f"Downloading Deno {version_label} (~35 MB)...")
        deno_filename = url.split("/")[-1]
        deno_checksum_url = url + ".sha256sum"

        # Stream download with progress logging every 5 MB
        downloaded = 0
        chunk = 1024 * 256  # 256 KB chunks
        req = urllib.request.Request(url, headers={"User-Agent": "EGM-Downloader"})
        with _safe_urlopen(req, HTTP_TIMEOUT_LONG) as resp, open(tmp, "wb") as f:
            total = int(resp.headers.get("Content-Length", 0))
            next_report = 5 * 1024 * 1024  # report every 5 MB
            while True:
                block = resp.read(chunk)
                if not block:
                    break
                f.write(block)
                downloaded += len(block)
                if downloaded >= next_report:
                    mb = downloaded / (1024 * 1024)
                    if total:
                        pct = int(downloaded / total * 100)
                        log(f"  {mb:.0f} MB / {total/1024/1024:.0f} MB ({pct}%)")
                    else:
                        log(f"  {mb:.0f} MB downloaded...")
                    next_report += 5 * 1024 * 1024

        ok, msg = _verify_upstream_checksum(tmp, deno_checksum_url, deno_filename)
        log(msg)
        if not ok:
            tmp.unlink(missing_ok=True)
            deno_install_status["error"] = "Checksum mismatch — install aborted"
            deno_install_status["done"]  = True
            return
        log("Extracting deno.exe...")
        with zipfile.ZipFile(tmp, "r") as z:
            if "deno.exe" not in z.namelist():
                raise RuntimeError("deno.exe not found in zip archive")
            _safe_extract(z, "deno.exe", DENO_DIR)
        tmp.unlink(missing_ok=True)

        # Verify it actually runs
        ver = _get_deno_version()
        if ver in ("unknown", "not installed"):
            raise RuntimeError("deno.exe extracted but failed to run")

        log(f"Deno {ver} ready. Done.")
        deno_install_status["done"] = True
    except Exception as e:
        log(f"Error: {e}")
        deno_install_status["error"] = str(e)
        try: tmp.unlink(missing_ok=True)
        except Exception: pass
        # Remove broken exe if present
        try:
            if DENO_EXE.exists(): DENO_EXE.unlink()
        except Exception: pass
    finally:
        deno_install_status["running"] = False

@app.route("/api/deno/install", methods=["POST"])
def install_deno():
    with _deno_install_lock:
        if deno_install_status.get("running"):
            return jsonify({"error": "Install already running"}), 409
        if DENO_EXE.exists():
            return jsonify({"error": "Deno already installed"}), 400
        deno_install_status["running"] = True
    threading.Thread(target=_run_deno_install, daemon=True).start()
    return jsonify({"started": True})

@app.route("/api/deno/install-status")
def deno_install_progress():
    return jsonify(deno_install_status or {"running": False, "done": False, "log": []})

@app.route("/api/update-status")
def get_update_status():
    return jsonify(update_status or {"running": False, "done": False, "log": []})

@app.route("/api/installed-versions")
def installed_versions():
    """Return only locally-installed versions — no network calls. Fast, for panel expand."""
    cy = _get_ytdlp_version()
    cf = _get_ffmpeg_version()
    cm = _get_mutagen_version()
    deno_installed = DENO_EXE.exists()
    deno_version   = _get_deno_version() if deno_installed else "not installed"
    return jsonify({
        "ytdlp":   {"current": cy, "latest": None, "up_to_date": None},
        "ffmpeg":  {"current": cf, "latest": None, "up_to_date": None},
        "mutagen": {"current": cm, "latest": None, "up_to_date": None},
        "deno":    {"installed": deno_installed, "version": deno_version},
        "optlibs": {"current": _get_optlibs_versions()},
    })


@app.route("/api/portable-status")
def portable_status():
    """Return whether the app is running in portable mode and its data directory, and whether it is
    the installer edition that ships Electron and Python inside the app folder (bundled). Bundled,
    nothing reads the Reinstall Electron marker, so the page hides that button."""
    return jsonify({
        "portable": PORTABLE_MODE,
        "bundled": bool(_INSTALL_DIR_ENV) and not PORTABLE_MODE,
        "data_dir": str(get_data_dir()),
    })


# What's New lists the notes of the RUNNING version, read from the patchnotes.txt that ships
# next to app.py (the same bullets and the same platform filter the signed feed carries), so
# the list always matches the version in the heading, also offline. That file is the only source:
# What's New never asks the network, so it cannot reach egerena.com with the update check off or
# in the portable. Every package ships the file; a version without a block shows no bullets.
_PATCHNOTES_FILE = Path(__file__).parent / "patchnotes.txt"
_PATCHNOTES_TAG  = "WINDOWS"


def _bundled_version_notes(version):
    try:
        text = _PATCHNOTES_FILE.read_text(encoding="utf-8")
    except Exception:
        return []
    notes, inside = [], False
    for line in text.splitlines():
        head = _re.match(r"^v(\S+)\s+-", line)
        if head:
            inside = head.group(1) == version
        elif inside:
            m = _re.match(r"^\s+•\s+((?:\[[A-Z]+\]\s*)+)(.+?)\s*$", line)
            if m and {"ALL", _PATCHNOTES_TAG} & set(_re.findall(r"\[([A-Z]+)\]", m.group(1))):
                notes.append(m.group(2))
    return notes


@app.route("/api/whats-new")
def whats_new():
    """Return the release notes of the running version for the What's New modal. They come from the
    patchnotes.txt shipped next to app.py and from nowhere else: this route makes no network request.
    A version without a block there gets an empty list, and the modal stays shown without bullets."""
    return jsonify({"version": APP_VERSION, "notes_list": _bundled_version_notes(APP_VERSION)})

@app.route("/api/check-app-update")
def check_app_update():
    """Fetch egm-version.json and compare to running version.
    Returns portable:True and suppresses update in portable mode."""
    if PORTABLE_MODE:
        return jsonify({
            "portable": True,
            "up_to_date": True,
            "current_version": APP_VERSION,
            "current_build": APP_BUILD,
            "notes": "",
        })
    try:
        req = urllib.request.Request(APP_UPDATE_URL,
                                     headers={"User-Agent": "EGM-Downloader"})
        with _safe_urlopen(req, HTTP_TIMEOUT_SHORT) as r:
            data = json.loads(r.read())
        # Verify manifest signature before trusting any content. Parsed once: every value used
        # below comes from this same object, and both signatures must hold on it.
        if not isinstance(data, dict) or not _verify_manifest(data):
            _sec_event("Manifest signature INVALID or MISSING — update check aborted")
            return jsonify({"error": "Manifest verification failed"}), 502
        if not _verify_manifest_mldsa87(data):
            _sec_event("Manifest ML-DSA-87 signature INVALID or MISSING — update check aborted")
            return jsonify({"error": "Manifest verification failed"}), 502
        latest_ver   = str(data.get("version", "")).strip()
        # The page shows this text in the update window: only ASCII digits and dots, two to five
        # numbers, as every release has had; anything else refuses the whole feed.
        if not _re.fullmatch(r"[0-9]+(\.[0-9]+){1,4}", latest_ver):
            _sec_event("Manifest version is not digits and dots — update check aborted")
            return jsonify({"error": "Manifest verification failed"}), 502
        latest_build = int(data.get("build", 0))
        # _version_notes (new format) is a list; old "notes" was a plain string — handle both
        notes        = data.get("_version_notes", data.get("notes", []))
        if isinstance(notes, list): notes = "\n".join(notes)
        else: notes = str(notes).strip()
        # "download" was a web page URL in old format — new format has no equivalent; leave blank
        download     = str(data.get("download", "")).strip()
        # The page opens this link in the browser (the update dialog's Open Page button): only a link
        # on egerena.com is passed on, and any other gives way to the download page.
        if download and not download.startswith("https://egerena.com/"):
            _sec_event("Update link outside egerena.com — download page used instead")
            download = "https://egerena.com/apps/egm.html"
        # "downloadUrl" in new format; "zip_url" in old format; fallback to hardcoded constant
        zip_url      = str(data.get("downloadUrl", data.get("zip_url", APP_UPDATE_ZIP_URL))).strip()
        # Decided by build number alone: builds rise with every release, so an older signed
        # feed served again (lower build) is never an update, and a rebuild of the same
        # version (higher build) still is. A missing build reads as 0: not an update.
        up_to_date   = latest_build <= APP_BUILD
        # A kept download the signed feed no longer names goes now, not only at the next start.
        feed_sha     = (data.get("_checksums") or {}).get("sha256") if isinstance(data.get("_checksums"), dict) else None
        kept         = _kept_update()
        if kept is not None and kept["sha256"] != str(feed_sha or "").lower():
            _drop_kept_update()
        # The download size from the signed feed, for the dialog to show before Update Now; only a
        # positive whole number is passed on.
        size_bytes   = data.get("size_bytes")
        size_ok      = isinstance(size_bytes, int) and not isinstance(size_bytes, bool) and size_bytes > 0
        return jsonify({
            "up_to_date":      up_to_date,
            "current_version": APP_VERSION,
            "current_build":   APP_BUILD,
            "latest_version":  latest_ver,
            "latest_build":    latest_build,
            "notes":           notes,
            "download":        download,
            "zip_url":         zip_url,
            "_checksums":      data.get("_checksums"),
            **({"size_bytes": size_bytes} if size_ok else {}),
        })
    except urllib.error.URLError:
        return jsonify({"error": "Could not reach update server"}), 503
    except Exception as e:
        return jsonify({"error": str(e)}), 500

_UPDATE_BLOCK = 1024 * 1024   # the update zip is read, written and hashed in blocks of this size


# A finished update download is kept in UPDATE_TMP_DIR across starts: EGMd.zip and its record
# EGMd.json (the build, the SHA-256 and the size). It is reused while its SHA-256 still equals the
# signed feed's; any doubt about it means it goes, and the update downloads again.
def _kept_update():
    """The record of the kept download, or None if there is none or anything about it is in doubt."""
    try:
        rec = json.loads((UPDATE_TMP_DIR / "EGMd.json").read_text(encoding="utf-8"))
        build, sha, size = rec.get("build"), rec.get("sha256"), rec.get("size")
        if (type(build) is int and build > APP_BUILD and type(size) is int and size > 0
                and isinstance(sha, str) and _re.fullmatch(r"[0-9a-f]{64}", sha)
                and (UPDATE_TMP_DIR / "EGMd.zip").stat().st_size == size):
            return rec
    except Exception:
        pass
    return None


def _drop_kept_update():
    for name in ("EGMd.zip", "EGMd.json"):
        try: (UPDATE_TMP_DIR / name).unlink(missing_ok=True)
        except Exception: pass


def _tidy_update_dir():
    """At start: a sound kept download of a newer build stays; everything else in the folder goes (an
    installer taken out before, a partial file). Any doubt about the kept download removes it all."""
    try:
        if not UPDATE_TMP_DIR.exists():
            return
        if _kept_update() is None:
            shutil.rmtree(UPDATE_TMP_DIR, ignore_errors=True)
            return
        for p in UPDATE_TMP_DIR.iterdir():
            if p.name not in ("EGMd.zip", "EGMd.json"):
                if p.is_dir(): shutil.rmtree(p, ignore_errors=True)
                else: p.unlink(missing_ok=True)
    except Exception:
        pass


def _sha256_file(path):
    """SHA-256 of a file, read in blocks (the update zip is over 100 MB)."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(_UPDATE_BLOCK), b""):
            h.update(block)
    return h.hexdigest().lower()


@app.route("/api/download-update", methods=["POST"])
def download_update():
    """Download EGMd.zip, verify SHA256 checksum, extract egm-setup.exe, return installer path."""
    if PORTABLE_MODE:
        return jsonify({"error": "Auto-update is disabled in portable mode. Download the latest portable zip from egerena.com/apps/egm.html."}), 400
    data    = request.get_json(silent=True) or {}
    zip_url = _text(data.get("zip_url", APP_UPDATE_ZIP_URL)).strip()
    expected_checksum = _text(data.get("expected_checksum")).strip().lower()
    if not zip_url:
        return jsonify({"error": "No zip URL provided"}), 400
    if not expected_checksum:
        return jsonify({"error": "Checksum required for update verification"}), 400
    # The size from the signed feed, sent by the page like the checksum: the download stops there.
    expected_size = data.get("expected_size")
    if not (isinstance(expected_size, int) and not isinstance(expected_size, bool) and expected_size > 0):
        return jsonify({"error": "The update information has no download size, so the download cannot be checked. Try again later."}), 400
    # SSRF guard: only allow downloads from the official distribution server
    if not zip_url.startswith("https://egerena.com/"):
        return jsonify({"error": "Invalid update URL"}), 400

    UPDATE_TMP_DIR.mkdir(parents=True, exist_ok=True)
    zip_path       = UPDATE_TMP_DIR / "EGMd.zip"
    installer_path = UPDATE_TMP_DIR / "egm-setup.exe"
    latest_build   = data.get("latest_build")

    try:
        kept = _kept_update()
        if kept and kept["sha256"] == expected_checksum and _sha256_file(zip_path) == expected_checksum:
            pass   # the download kept from before is the one the signed feed names: no new download
        else:
            _drop_kept_update()
            # Download zip — LONG timeout: this is a multi-MB installer payload, not
            # a metadata call. SHORT (15s) would spuriously fail on slow connections.
            req = urllib.request.Request(zip_url, headers={"User-Agent": "EGM-Downloader"})
            too_large = "The download is larger than the update information says. The update was stopped."
            with _safe_urlopen(req, HTTP_TIMEOUT_LONG) as r:
                announced = str(r.headers.get("Content-Length") or "").strip()
                if announced.isdigit() and int(announced) > expected_size:
                    raise RuntimeError(too_large)
                with open(zip_path, "wb") as f:
                    got = 0
                    for block in iter(lambda: r.read(_UPDATE_BLOCK), b""):
                        got += len(block)
                        if got > expected_size:
                            raise RuntimeError(too_large)
                        f.write(block)

            # Verify SHA256 checksum (required: anything else fails closed)
            actual_checksum = _sha256_file(zip_path)
            if actual_checksum != expected_checksum:
                _drop_kept_update()
                return jsonify({"error": "Checksum verification failed — download may be corrupted or tampered. Please try again."}), 500
            # Its record: the download is kept only if the record names a newer build (checked below).
            _atomic_write_text(UPDATE_TMP_DIR / "EGMd.json", json.dumps(
                {"build": latest_build, "sha256": actual_checksum, "size": zip_path.stat().st_size}))

        # Extract egm-setup.exe using standard zipfile
        with zipfile.ZipFile(zip_path, "r") as z:
            names = z.namelist()
            if "egm-setup.exe" not in names:
                z.close()
                _drop_kept_update()
                return jsonify({"error": "egm-setup.exe not found in zip"}), 500
            _safe_extract(z, "egm-setup.exe", UPDATE_TMP_DIR)

        if _kept_update() is None:
            _drop_kept_update()
        return jsonify({"success": True, "installer_path": str(installer_path)})

    except Exception as e:
        _drop_kept_update()
        return jsonify({"error": str(e)}), 500

@app.route("/api/settings/reset", methods=["POST"])
def settings_reset():
    """Reset all settings to defaults — keeps downloads and history."""
    global _settings_cache
    try:
        with _settings_lock:
            _atomic_write_text(SETTINGS_FILE, "{}", owner_only=True)
            _settings_cache = {}
            try: SETTINGS_FILE.with_name(SETTINGS_FILE.name + ".unreadable").unlink(missing_ok=True)   # the kept copy of a damaged file goes too
            except Exception: pass
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/deno/reinstall", methods=["POST"])
def deno_reinstall():
    """Reinstall Deno live — remove the current binary and re-download it in the
    background, no app restart. The frontend polls /api/deno/install-status for
    progress (the same worker as first-time install). Refused while a download is
    active: a running Deno process can't be replaced (Windows file lock) and
    swapping it mid-run would break an in-flight bgutil token fetch."""
    with _active_procs_lock:
        busy = bool(_active_procs)
    if busy:
        return jsonify({"error": "A download is in progress — please wait for it to finish, then reinstall Deno."}), 409
    with _deno_install_lock:
        if deno_install_status.get("running"):
            return jsonify({"error": "Deno install already running"}), 409
        try:
            if DENO_EXE.exists(): DENO_EXE.unlink()
        except Exception as e:
            return jsonify({"error": f"Could not remove the current Deno binary: {e}"}), 500
        deno_install_status["running"] = True
    threading.Thread(target=_run_deno_install, daemon=True).start()
    return jsonify({"started": True})

@app.route("/api/electron/reinstall", methods=["POST"])
def electron_reinstall():
    """Create marker so launch.py strips Electron on next restart."""
    try:
        marker = BASE_DIR / ".electron-update"
        marker.write_text("reinstall", encoding="utf-8")
        return jsonify({"ok": True, "message": "Electron will reinstall on next restart"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# ── Show-window signal (Windows tray) ────────────────────────────────────────
# launch.py POSTs /api/show-window when the user launches the shortcut while
# the app is already running. main.js polls /api/show-window-check every 500ms
# and shows the window when the flag is set. This avoids spawning a second
# Electron process and prevents the Tkinter "launching" splash from appearing.
_show_window_flag = threading.Event()

@app.route("/api/show-window", methods=["POST"])
def show_window():
    """Signal from launch.py — app already running, bring window to front.
    It carries no token, so it takes JSON only, as launch.py sends it: any web page can send a form
    here, but not JSON (the browser would ask this app first, and it never agrees)."""
    if not request.is_json:
        return jsonify({"error": "JSON only"}), 415
    _show_window_flag.set()
    return jsonify({"ok": True})

@app.route("/api/show-window-check")
def show_window_check():
    """Polled by main.js every 500ms — returns show:true once, then clears."""
    if _show_window_flag.is_set():
        _show_window_flag.clear()
        return jsonify({"show": True})
    return jsonify({"show": False})

# ── History routes ────────────────────────────────────────────────────────────
@app.route("/api/history")
def get_history():
    page     = _clamp_int(request.args.get("page"), 1, 1, 10_000_000)
    per_page = _clamp_int(request.args.get("per_page"), 10, 1, 500)
    with _history_lock:
        items = _load_history()
    total = len(items)
    pages = max(1, (total + per_page - 1) // per_page)
    page  = max(1, min(page, pages))
    start = (page - 1) * per_page
    return jsonify({"items": items[start:start+per_page], "total": total,
                    "page": page, "pages": pages, "per_page": per_page})

@app.route("/api/history/<entry_id>", methods=["DELETE"])
def delete_history_entry(entry_id):
    with _history_lock:
        items = _load_history()
        # Find and delete associated thumbnail
        for i in items:
            # Validate the stored name with the SAME allowlist the serve side
            # uses: an imported history file can set `thumbnail` to a traversal
            # ("../cookies.txt") or an absolute path, and pathlib's / with an
            # absolute RHS escapes THUMBNAILS_DIR entirely — unlinking an
            # arbitrary user-writable file.
            if i.get("id") == entry_id and i.get("thumbnail") \
                    and _re.fullmatch(r'[a-f0-9\-]{1,64}\.(jpg|png|webp)', i["thumbnail"]):
                try: (THUMBNAILS_DIR / i["thumbnail"]).unlink(missing_ok=True)
                except Exception: pass
        items = [i for i in items if i.get("id") != entry_id]
        _save_history(items)
        _thumb_pending.pop(entry_id, None)     # its picture is no longer waited for: nothing fetches it
    return jsonify({"ok": True})

@app.route("/api/history/clear", methods=["POST"])
def clear_history():
    with _history_lock:
        _save_history([])
        _thumb_pending.clear()     # nothing is fetched any more for the downloads it clears
        try: HISTORY_FILE.with_name(HISTORY_FILE.name + ".unreadable").unlink(missing_ok=True)   # the kept copy of a damaged file goes too
        except Exception: pass
        # All thumbnails, under the same lock: a picture a finishing download stores is either in the
        # history this clears or finds its entry gone and is not written.
        try:
            for f in THUMBNAILS_DIR.iterdir():
                try: f.unlink()
                except Exception: pass
        except Exception: pass
    # A backend killed during a download leaves yt-dlp's headers file, which can name the site. A download
    # still running keeps its own: it reads the file when yt-dlp ends and only then leaves _active_procs.
    with _active_procs_lock:
        _remove_headers_files(get_data_dir(), keep=set(_active_procs))
    # The debug log lists the sites of past downloads with the time (and rotates into .old), and a
    # traceback in the error log can name one, so clearing the history clears them too. A log a thread
    # is writing can refuse the delete on Windows: one more try after a short wait, then go on.
    for name in ("egm_debug.log", "egm_debug.log.old", "egm_error.log"):
        for attempt in (1, 2):
            try:
                (get_data_dir() / name).unlink(missing_ok=True)
                break
            except Exception:
                if attempt == 1: time.sleep(0.2)
    # The Console's four rings (memory only) list what the downloads just cleared did: their URLs
    # (yt-dlp output), requests (Flask output), the same lines as the debug log file removed above
    # (diagnostics) and converted file paths (ffmpeg output). The line counters keep counting, so a
    # Console that is open goes on.
    with _LOG_RING_LOCK:
        _YT_RING.clear()
        _FLASK_RING.clear()
        _LOG_RING.clear()
        _FFMPEG_RING.clear()
    return jsonify({"ok": True})

@app.route("/api/thumbnail/<filename>")
def serve_thumbnail(filename):
    """Serve a cached thumbnail image."""
    # Validate filename — only allow safe characters
    if not _re.fullmatch(r'[a-f0-9\-]{1,64}\.(jpg|png|webp)', filename):
        _sec_event(f"Thumbnail filename rejected (invalid pattern): {filename!r}")
        return "Not found", 404
    thumb_path = THUMBNAILS_DIR / filename
    if not thumb_path.exists():
        return "Not found", 404
    ext = thumb_path.suffix.lower()
    mime = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}.get(ext.lstrip("."), "image/jpeg")
    resp = app.response_class(thumb_path.read_bytes(), mimetype=mime)
    resp.headers["Cache-Control"] = "max-age=86400"
    return resp

@app.route("/api/history/<entry_id>/thumbnail", methods=["GET", "POST"])
def shell_thumbnail(entry_id):
    """The shell's side of a finished download's picture (token protected, like every /api/ route but
    /api/thumbnail/). GET: the URL to fetch, only while the backend waits for that entry's picture.
    POST: the picture the shell fetched, at most _THUMB_CAP bytes, checked again here (a JPEG, PNG or
    WebP by its first bytes) and stored under the name rule (entry id plus extension) by
    _attach_thumbnail. Anything else (an empty body: the shell could not fetch it; too big; not a
    picture) leaves it to the backend, which fetches the picture itself now."""
    if not _re.fullmatch(r'[a-f0-9\-]{1,64}', entry_id):
        return jsonify({"error": "Not found"}), 404
    with _history_lock:
        pending = _thumb_pending.get(entry_id)
    if not pending:
        return jsonify({"error": "Not found"}), 404
    if request.method == "GET":
        return jsonify({"url": pending[0]})
    too_big = (request.content_length or 0) > _THUMB_CAP
    data = b"" if too_big else request.stream.read(_THUMB_CAP + 1)
    if len(data) <= _THUMB_CAP and _thumb_image_ext(data):
        with _history_lock:
            ours = _thumb_pending.pop(entry_id, None) is not None
        if ours and _attach_thumbnail(entry_id, data):
            return jsonify({"ok": True})
        return jsonify({"error": "Not found"}), 404
    threading.Thread(target=_thumbnail_by_backend, args=(entry_id,), daemon=True).start()
    if too_big or len(data) > _THUMB_CAP:
        return jsonify({"error": "Too large"}), 413
    if data:
        return jsonify({"error": "Not a picture"}), 400
    return jsonify({"ok": False}), 202

_HISTORY_TEXT_FIELDS = ("url", "title", "filename", "download_dir", "file_path", "completed_at")

def _clean_history_entry(item):
    """One imported history entry, reduced to what _append_history writes. An imported file
    can come from anyone, and these fields are shown in the page and the thumbnail name is
    used as a file name, so a wrong type or a markup or path value is dropped here."""
    if not isinstance(item, dict):
        return None
    eid = item.get("id")
    if not isinstance(eid, str) or not _re.fullmatch(r"[A-Za-z0-9_-]{1,64}", eid):
        return None
    out = {"id": eid}
    for k in _HISTORY_TEXT_FIELDS:
        if isinstance(item.get(k), str):
            out[k] = item[k][:4096]
    fmt = item.get("format")
    if isinstance(fmt, str) and _re.fullmatch(r"[a-z0-9]{1,16}", fmt):
        out["format"] = fmt
    size = item.get("size_bytes")
    if isinstance(size, int) and not isinstance(size, bool) and size >= 0:
        out["size_bytes"] = size
    thumb = item.get("thumbnail")
    out["thumbnail"] = thumb if isinstance(thumb, str) and _re.fullmatch(r'[a-f0-9\-]{1,64}\.(jpg|png|webp)', thumb) else ""
    return out

@app.route("/api/history/import", methods=["POST"])
def import_history():
    """Replace history with the provided list. Used by Import Settings flow."""
    data = request.get_json(silent=True) or {}
    items = data.get("items", [])
    if not isinstance(items, list):
        return jsonify({"error": "items must be a list"}), 400
    # Light validation — keep only entries with the expected shape
    cleaned = [c for c in (_clean_history_entry(i) for i in items) if c]
    with _history_lock:
        # The replaced entries take their cached pictures with them, except any the new list still names.
        replaced = _load_history()
        _save_history(cleaned)
        _remove_thumbnails_of(replaced, keep=cleaned)
        ids = {c.get("id") for c in cleaned}
        for k in [k for k in _thumb_pending if k not in ids]: del _thumb_pending[k]   # entries gone: their pictures are not waited for
    return jsonify({"ok": True, "count": len(cleaned)})

@app.route("/api/logs")
def api_logs():
    since = request.args.get("since", 0, type=int)
    want_yt = request.args.get("yt", 0, type=int)
    yts = request.args.get("yts", 0, type=int)
    want_flask = request.args.get("flask", 0, type=int)
    fs = request.args.get("fs", 0, type=int)
    want_ffmpeg = request.args.get("ffmpeg", 0, type=int)
    fm = request.args.get("fm", 0, type=int)
    with _LOG_RING_LOCK:
        lines = [e for e in _LOG_RING if e["n"] > since]
        nxt = _LOG_SEQ
        resp = {"lines": lines, "next": nxt}
        if want_yt:
            resp["yt_lines"] = [e for e in _YT_RING if e["n"] > yts]
            resp["yt_next"] = _YT_SEQ
        if want_flask:
            resp["flask_lines"] = [e for e in _FLASK_RING if e["n"] > fs]
            resp["flask_next"] = _FLASK_SEQ
        if want_ffmpeg:
            resp["ffmpeg_lines"] = [e for e in _FFMPEG_RING if e["n"] > fm]
            resp["ffmpeg_next"] = _FFMPEG_SEQ
    return jsonify(resp)

@app.route("/console-page")
def console_page(): return render_template("console.html", egm_token=_API_TOKEN)

@app.route("/history-page")
def history_page(): return render_template("history.html", egm_token=_API_TOKEN)

@app.route("/themes-page")
def themes_page(): return render_template("themes.html", egm_token=_API_TOKEN)

@app.route("/subscriptions-page")
def subscriptions_page(): return render_template("subscriptions.html", egm_token=_API_TOKEN)


# ── Subscriptions API ─────────────────────────────────────────────────────────

_YOUTUBE_HOST_RE = _re.compile(r"(?:[a-z0-9-]+\.)*youtube(?:kids)?\.com|youtu\.be")   # YouTube Kids has the same channels and video ids

def _is_youtube_url(url):
    """The host itself, never a part of the text: youtube.com.example.com and example.com/youtube.com are
    other sites. A backslash is refused, since programs do not agree on which side of it the host is."""
    try:
        host = urllib.parse.urlparse(url).hostname or ""
    except ValueError:
        return False
    return "\\" not in url and _YOUTUBE_HOST_RE.fullmatch(host) is not None

@app.route("/api/subscriptions", methods=["GET"])
def get_subscriptions():
    return jsonify({"subscriptions": _load_subscriptions()})

@app.route("/api/subscriptions/add", methods=["POST"])
def add_subscription():
    data = request.get_json(silent=True) or {}
    url = _text(data.get("url")).strip()
    if not url or not url.startswith(("http://", "https://")):
        return jsonify({"error": "Valid HTTP(S) URL is required"}), 400
    # The Subscriptions window builds each video's link as a YouTube one
    if not _is_youtube_url(url):
        return jsonify({"error": "Subscriptions works with YouTube channels and playlists only.",
                        "error_key": "subscriptions.error.youtube_only"}), 400

    name = _text(data.get("name"))[:200].strip()

    sub = {
        "id": str(uuid.uuid4()),
        "url": url,
        "name": name,
        "description": "",
        "thumbnail_url": "",
        "added_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "last_fetched": None,
        "auto_fetch_on_open": False,
        "download_folder": None,
        "format": "video",
        "sponsorblock_enabled": False,
        "sponsorblock_categories": [],
        "videos": []
    }

    # Add is INSTANT: validate + append atomically and return immediately. The
    # channel name + avatar are filled in by the first fetch (kicked off by the
    # client right after add). Previously this route ran a blocking yt-dlp
    # metadata fetch (up to 30s) that froze the add UI.
    def _add(subs):
        if len(subs) >= 500:
            raise _AbortMutation(("Subscription limit reached (500)", 400))
        if any(s.get("url") == url for s in subs):
            raise _AbortMutation(("Already subscribed", 409))
        subs.append(sub)
        return None
    err = _mutate_subscriptions(_add)
    if err:
        return jsonify({"error": err[0]}), err[1]
    return jsonify({"subscription": sub})

@app.route("/api/subscriptions/remove", methods=["POST"])
def remove_subscription():
    data = request.get_json(silent=True) or {}
    sub_id = _text(data.get("id")).strip()
    if not sub_id:
        return jsonify({"error": "ID is required"}), 400

    def _remove(subs):
        before = len(subs)
        subs[:] = [s for s in subs if s.get("id") != sub_id]
        return len(subs) != before
    removed = _mutate_subscriptions(_remove)
    if not removed:
        return jsonify({"error": "Not found"}), 404
    return jsonify({"ok": True})

@app.route("/api/subscriptions/update", methods=["POST"])
def update_subscription():
    data = request.get_json(silent=True) or {}
    sub_id = _text(data.get("id")).strip()
    if not sub_id:
        return jsonify({"error": "ID is required"}), 400

    allowed = {"name", "download_folder", "format", "quality", "auto_fetch_on_open",
               "sponsorblock_enabled", "sponsorblock_categories"}

    _VALID_QUALITY = {"best", "2160", "1440", "1080", "720", "480",
                      "mp3_320", "mp3_128", "flac", "wav", "opus_128", "opus_192"}

    def _update(subs):
        for s in subs:
            if s.get("id") == sub_id:
                for k, v in data.items():
                    if k not in allowed:
                        continue
                    if k == "name":
                        v = str(v)[:200].strip()
                    elif k == "download_folder":
                        if v:
                            ok, resolved, err = _validate_download_dir(str(v))
                            if not ok:
                                raise _AbortMutation(("err", err))
                            v = resolved
                        else:
                            v = None
                    elif k == "format":
                        v = v if v in ("video", "audio") else "video"
                    elif k == "quality":
                        v = v if isinstance(v, str) and v in _VALID_QUALITY else "best"
                    elif k == "auto_fetch_on_open":
                        v = bool(v)
                    elif k == "sponsorblock_enabled":
                        v = bool(v)
                    elif k == "sponsorblock_categories":
                        v = _clean_sponsorblock_categories(v)
                    s[k] = v
                return ("ok", s)
        return ("notfound", None)
    status, payload = _mutate_subscriptions(_update)
    if status == "err":
        return jsonify({"error": payload}), 400
    if status == "notfound":
        return jsonify({"error": "Not found"}), 404
    return jsonify({"subscription": payload})

# ── Subscription fetch jobs ───────────────────────────────────────────────────
# A channel fetch calls yt-dlp (up to ~90s). Running it inside the HTTP request
# would hold a browser connection that whole time, saturating the per-host pool
# and freezing add/delete. So we run fetches as background jobs and let the
# client poll a tiny status endpoint — every HTTP request stays sub-second.
_subfetch_jobs: dict = {}
_subfetch_lock = threading.Lock()
_subfetch_cancel: set = set()
_subfetch_pool = concurrent.futures.ThreadPoolExecutor(max_workers=4, thread_name_prefix="subfetch")

def _run_subfetch(fetch_id, sub_id, url, force, need_meta):
    with _subfetch_lock:
        if fetch_id in _subfetch_cancel:
            _subfetch_cancel.discard(fetch_id)
            _subfetch_jobs[fetch_id] = {"status": "error", "error": "Cancelled", "_ts": time.time()}
            return
        j = _subfetch_jobs.get(fetch_id)
        if j and j.get("status") == "pending":
            j["status"] = "running"
    try:
        meta_name, meta_thumb = "", ""
        if need_meta:
            try:
                mr = _ytdlp("--flat-playlist", "--dump-single-json",
                            "--playlist-end", "1", url, timeout=30)
                if mr.returncode == 0 and mr.stdout:
                    meta = json.loads(mr.stdout.strip())
                    cname = (meta.get("channel") or meta.get("uploader") or meta.get("title") or "")
                    meta_name = cname.replace(" - Videos", "").replace(" - Playlists", "").strip()[:200]
                    thumbs = meta.get("thumbnails") or []
                    if thumbs and isinstance(thumbs, list):
                        avatars = [t for t in thumbs if isinstance(t, dict) and
                                   t.get("id", "").startswith("avatar")]
                        src = avatars[-1] if avatars else thumbs[-1]
                        meta_thumb = _safe_thumb_url(src.get("url", "") if isinstance(src, dict) else "")
            except Exception:
                pass

        r = _run_yt(
            *_PY_CMD, "-m", "yt_dlp", "--ignore-config",
            "--flat-playlist", "-j",
            "--playlist-end", "200",
            "--extractor-args", "youtubetab:approximate_date",
            url, timeout=90
        )
        if r.returncode != 0:
            result = {"status": "error", "error": "Failed to fetch videos",
                      "detail": (r.stderr or "")[:500]}
        else:
            fetched = []          # all parsed entries; dedup happens in the atomic merge
            entry_channel = ""
            for line in (r.stdout or "").strip().split("\n"):
                if not line.strip():
                    continue
                try:
                    entry = json.loads(line)
                except Exception:
                    continue
                vid = _safe_video_id(entry.get("id", ""))
                if not vid:
                    continue
                if not entry_channel:
                    entry_channel = (entry.get("channel") or entry.get("uploader") or "")[:200]
                    entry_channel = entry_channel.replace(" - Videos", "").replace(" - Playlists", "").strip()
                vid_thumb = ""
                vid_thumbs = entry.get("thumbnails") or []
                if vid_thumbs and isinstance(vid_thumbs, list):
                    vid_thumb = _safe_thumb_url(vid_thumbs[-1].get("url", "") if isinstance(vid_thumbs[-1], dict) else "")
                if not vid_thumb:
                    vid_thumb = _safe_thumb_url(entry.get("thumbnail") or "")
                upload_date = ""
                if entry.get("upload_date"):
                    upload_date = str(entry["upload_date"])
                elif entry.get("timestamp"):
                    import datetime as dt
                    upload_date = dt.datetime.utcfromtimestamp(entry["timestamp"]).strftime("%Y%m%d")
                fetched.append({
                    "video_id": vid,
                    "title": (entry.get("title") or "Untitled")[:300],
                    "duration": entry.get("duration") or 0,
                    "upload_date": upload_date,
                    "thumbnail_url": vid_thumb,
                    "availability": entry.get("availability") or "public",
                    "is_new": True,
                    "formats": [],
                    "downloaded": False,
                    "download_path": None
                })

            def _merge(subs):
                sub = next((s for s in subs if s.get("id") == sub_id), None)
                if sub is None:
                    return None
                for v in (sub.get("videos") or []):
                    v["is_new"] = False
                if force:
                    # Start from scratch (every video found again is New), but what was already
                    # downloaded stays marked: the files are still there.
                    done = {v.get("video_id"): v for v in (sub.get("videos") or []) if v.get("downloaded") is True}
                    for v in fetched:
                        o = done.get(v["video_id"])
                        if o:
                            v["downloaded"], v["download_path"] = True, o.get("download_path")
                    new_videos = fetched
                    sub["videos"] = list(new_videos)
                else:
                    cur_ids = {v.get("video_id") for v in (sub.get("videos") or [])}
                    new_videos = [v for v in fetched if v["video_id"] not in cur_ids]
                    sub["videos"] = new_videos + (sub.get("videos") or [])
                if meta_name and not sub.get("name"):
                    sub["name"] = meta_name
                if meta_thumb and not sub.get("thumbnail_url"):
                    sub["thumbnail_url"] = meta_thumb
                if entry_channel and not sub.get("name"):
                    sub["name"] = entry_channel
                sub["last_fetched"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                return {"sub": sub, "new_count": len(new_videos)}
            merged = _mutate_subscriptions(_merge)
            if merged is None:
                result = {"status": "error", "error": "Subscription not found"}
            else:
                result = {"status": "done", "subscription": merged["sub"],
                          "new_count": merged["new_count"], "total": len(merged["sub"]["videos"])}
    except Exception as e:
        result = {"status": "error", "error": str(e)[:500]}
    result["_ts"] = time.time()
    with _subfetch_lock:
        _subfetch_jobs[fetch_id] = result

@app.route("/api/subscriptions/fetch", methods=["POST"])
def fetch_subscription_videos():
    data = request.get_json(silent=True) or {}
    sub_id = _text(data.get("id")).strip()
    force = bool(data.get("force", False))
    if not sub_id:
        return jsonify({"error": "ID is required"}), 400
    sub0 = next((s for s in _load_subscriptions() if s.get("id") == sub_id), None)
    if not sub0:
        return jsonify({"error": "Not found"}), 404
    url = sub0.get("url", "")
    if not url:
        return jsonify({"error": "No URL"}), 400
    need_meta = (not sub0.get("name")) or (not sub0.get("thumbnail_url"))

    fetch_id = str(uuid.uuid4())
    now = time.time()
    with _subfetch_lock:
        # Lazy GC: drop finished jobs whose result was never collected (window closed).
        for k in [k for k, v in _subfetch_jobs.items()
                  if v.get("status") in ("done", "error") and now - v.get("_ts", now) > 120]:
            _subfetch_jobs.pop(k, None)
        _subfetch_jobs[fetch_id] = {"status": "pending", "_ts": now}
    _subfetch_pool.submit(_run_subfetch, fetch_id, sub_id, url, force, need_meta)
    return jsonify({"fetch_id": fetch_id})

@app.route("/api/subscriptions/fetch-status", methods=["POST"])
def fetch_subscription_status():
    data = request.get_json(silent=True) or {}
    fetch_id = _text(data.get("fetch_id")).strip()
    with _subfetch_lock:
        job = _subfetch_jobs.get(fetch_id)
        if job and job.get("status") in ("done", "error"):
            job = _subfetch_jobs.pop(fetch_id)   # one-shot delivery of the terminal result
    if job is None:
        return jsonify({"status": "unknown"}), 200
    return jsonify({k: v for k, v in job.items() if k != "_ts"})

@app.route("/api/subscriptions/fetch-all", methods=["POST"])
def fetch_all_subscriptions():
    data  = request.get_json(silent=True) or {}
    force = bool(data.get("force", False))
    now   = time.time()
    out   = {}
    with _subfetch_lock:
        for k in [k for k, v in _subfetch_jobs.items()
                  if v.get("status") in ("done", "error") and now - v.get("_ts", now) > 120]:
            _subfetch_jobs.pop(k, None)
        _subfetch_cancel.difference_update(
            _subfetch_cancel - _subfetch_jobs.keys())
        for s in _load_subscriptions():
            sub_id, url = s.get("id"), s.get("url", "")
            if not sub_id or not url:
                continue
            need_meta = (not s.get("name")) or (not s.get("thumbnail_url"))
            fetch_id  = str(uuid.uuid4())
            _subfetch_jobs[fetch_id] = {"status": "pending", "_ts": now}
            out[sub_id] = fetch_id
            _subfetch_pool.submit(_run_subfetch, fetch_id, sub_id, url, force, need_meta)
    return jsonify({"jobs": out})

@app.route("/api/subscriptions/fetch-cancel", methods=["POST"])
def fetch_cancel():
    ids = (request.get_json(silent=True) or {}).get("fetch_ids") or []
    if not isinstance(ids, list):
        return jsonify({"error": "fetch_ids list required"}), 400
    with _subfetch_lock:
        for fid in ids:
            if isinstance(fid, str):
                _subfetch_cancel.add(fid)
    return jsonify({"ok": True})

@app.route("/api/subscriptions/mark-downloaded", methods=["POST"])
def mark_downloaded():
    data = request.get_json(silent=True) or {}
    sub_id = _text(data.get("sub_id")).strip()
    video_id = _text(data.get("video_id")).strip()
    if not sub_id or not video_id:
        return jsonify({"error": "sub_id and video_id required"}), 400
    downloaded = data.get("downloaded", True) is True

    def _mark(subs):
        for s in subs:
            if s.get("id") == sub_id:
                for v in (s.get("videos") or []):
                    if v.get("video_id") == video_id:
                        v["downloaded"] = downloaded
                        return "ok"
                return "novideo"
        return "nosub"
    res = _mutate_subscriptions(_mark)
    if res == "novideo":
        return jsonify({"error": "Video not found"}), 404
    if res == "nosub":
        return jsonify({"error": "Subscription not found"}), 404
    return jsonify({"ok": True})

@app.route("/api/subscriptions/mark-all-seen", methods=["POST"])
def mark_all_seen():
    """Mark all videos for a subscription as seen (is_new = False)."""
    data = request.get_json(silent=True) or {}
    sub_id = _text(data.get("id")).strip()
    if not sub_id:
        return jsonify({"error": "id required"}), 400
    def _mark(subs):
        sub = next((s for s in subs if s.get("id") == sub_id), None)
        if sub is None:
            return False
        for v in sub.get("videos", []):
            v["is_new"] = False
        return True
    ok = _mutate_subscriptions(_mark)
    if not ok:
        return jsonify({"error": "Subscription not found"}), 404
    return jsonify({"ok": True})

@app.route("/api/subscriptions/reorder-absolute", methods=["POST"])
def reorder_subscription_absolute():
    """Reorder subscriptions to match a provided full ID order."""
    data = request.get_json(silent=True) or {}
    ids = data.get("ids", [])
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        return jsonify({"error": "ids must be a list of strings"}), 400
    def _reorder(subs):
        order = {sid: idx for idx, sid in enumerate(ids)}
        subs.sort(key=lambda s: order.get(s.get("id", ""), len(ids)))
        return True
    _mutate_subscriptions(_reorder)
    return jsonify({"ok": True})

@app.route("/api/subscriptions/reorder", methods=["POST"])
def reorder_subscription():
    data = request.get_json(silent=True) or {}
    sub_id = _text(data.get("id")).strip()
    direction = _text(data.get("direction")).strip()
    if not sub_id or direction not in ("top", "up", "down", "bottom"):
        return jsonify({"error": "id and direction (top/up/down/bottom) required"}), 400
    def _reorder(subs):
        idx = next((i for i, s in enumerate(subs) if s.get("id") == sub_id), None)
        if idx is None:
            return False
        item = subs.pop(idx)
        if direction == "top":
            subs.insert(0, item)
        elif direction == "up" and idx > 0:
            subs.insert(idx - 1, item)
        elif direction == "down" and idx < len(subs):
            subs.insert(idx + 1, item)
        elif direction == "bottom":
            subs.append(item)
        else:
            subs.insert(idx, item)
        return True
    ok = _mutate_subscriptions(_reorder)
    if not ok:
        return jsonify({"error": "Subscription not found"}), 404
    return jsonify({"ok": True})

@app.route("/api/shutdown", methods=["POST"])
def shutdown():
    """Clean shutdown requested by Electron before-quit.
    Kills all active yt-dlp/ffmpeg processes BEFORE os._exit so they don't
    survive as orphans after Flask exits."""
    def _do_shutdown():
        time.sleep(0.15)
        # Kill all active yt-dlp+ffmpeg trees before Flask exits.
        # Must happen before os._exit — once Flask is gone, these become
        # orphans that taskkill /F /T on Flask's PID can no longer reach.
        with _active_procs_lock:
            procs = list(_active_procs.values())
        for p in procs:
            _kill_proc(p)
        os._exit(0)
    threading.Thread(target=_do_shutdown, daemon=True).start()
    return jsonify({"ok": True})

def _exit_when_electron_is_gone():
    """Electron starts this backend and ends it with /api/shutdown when the app quits. When Electron
    is killed instead (a crash, End task), nothing tells this process: it runs on alone, downloads
    keep going, it keeps the port, and the next launch finds it answering and quietly exits without
    opening a window. Windows has no change of parent to poll for (Mac and Linux do), so wait on the
    parent's process handle. End it the way /api/shutdown does."""
    import ctypes
    from ctypes import wintypes
    SYNCHRONIZE, INFINITE, WAIT_OBJECT_0, ERROR_INVALID_PARAMETER = 0x00100000, 0xFFFFFFFF, 0, 87
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.WaitForSingleObject.restype = wintypes.DWORD
    k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    handle = k32.OpenProcess(SYNCHRONIZE, False, os.getppid())
    if handle:
        if k32.WaitForSingleObject(handle, INFINITE) != WAIT_OBJECT_0:
            return                                     # cannot wait on it: leave things as they are
    elif ctypes.get_last_error() != ERROR_INVALID_PARAMETER:
        return                                         # access denied and the like: cannot watch it
    # Reached when the parent has ended (or there is no such process any more).
    with _active_procs_lock:
        procs = list(_active_procs.values())
    for p in procs:
        _kill_proc(p)
    os._exit(0)

def _probe_own_port(host, port):
    """The HTTP status the port gives for /api/settings with this run's token: 200 from this backend.
    None when nothing answers (yet); -1 when something answers that is not speaking HTTP. Plain
    http.client, so no proxy setting can stand in the way."""
    import http.client
    try:
        conn = http.client.HTTPConnection(host, port, timeout=2)
        try:
            conn.request("GET", "/api/settings", headers={"X-EGM-Token": _API_TOKEN})
            return conn.getresponse().status
        finally:
            conn.close()
    except http.client.HTTPException:
        return -1
    except Exception:
        return None

def _port_verdict(host, port, probes=3, pause=0.3, patience=10.0):
    """'ours' when `probes` answers in a row are 200, 'taken' as soon as one is not, 'unknown' when
    nothing (more) answers within `patience` seconds. Windows lets a second program listen on a port
    that is already in use, so the bind can succeed behind it, and which of the two gets a connection
    is not something to rely on: one good answer proves nothing. Not answering yet is never 'taken'."""
    deadline = time.monotonic() + patience
    good = 0
    while good < probes:
        status = _probe_own_port(host, port)
        if status is None:
            if time.monotonic() >= deadline:
                return "unknown"
            time.sleep(0.05)
            continue
        if status != 200:
            return "taken"
        good += 1
        if good < probes:
            time.sleep(pause)
    return "ours"

def _watch_own_port(host, port):
    """End the backend with code 3, as when the bind fails on Mac and Linux, when another program
    answers on its port; the shell then says so instead of waiting out its three minutes."""
    if _port_verdict(host, port) == "taken":
        os._exit(3)

def _cleanup_orphan_partials(last_folder):
    """Remove this app's own *.part / *.ytdl leftovers from a crashed session.
    Only job files -- {job_id}.* or {job_id}_r2.*, job_id being 10 hex digits.
    A bare *.part also matched other programs' in-progress downloads (Firefox
    writes *.part into the same Downloads folder), and last_folder can arrive
    from an imported settings file. *.f*.mp4 / *.f*.webm stay excluded as too
    broad for a user download folder. Never raises."""
    try:
        if not last_folder or not isinstance(last_folder, str):
            return
        dl_path = Path(last_folder)
        if not dl_path.is_dir():
            return
        for pattern in ("*.part", "*.ytdl"):
            for f in dl_path.glob(pattern):
                if not _re.match(r"[0-9a-f]{10}[._]", f.name):
                    continue
                try: f.unlink()
                except Exception: pass
    except Exception:
        pass


def _remove_headers_files(folder, keep=()):
    """Remove the <job id>.headers.json files yt-dlp wrote for downloads (run_download, --print-to-file)
    that a run killed in the middle of a download left in the data folder (folder): they can name the
    site of a download. Only the exact name this app writes (10 lowercase hex digits, the job id) directly
    in that folder; the job ids in keep (downloads still running, which read their file when they end) stay."""
    try:
        for f in folder.iterdir():
            if _re.fullmatch(r"[0-9a-f]{10}\.headers\.json", f.name) and f.name[:10] not in keep and f.is_file():
                try: f.unlink()
                except Exception: pass
    except Exception:
        pass

if __name__ == "__main__":
    # Clean up the update temp folder: only a finished download of a newer build stays, for reuse
    _tidy_update_dir()

    # Clean up any orphaned .part and .ytdl files left by a crashed session
    _cleanup_orphan_partials(_load_settings().get("last_folder", ""))
    # yt-dlp's headers files of downloads a killed run left behind (no download runs yet)
    _remove_headers_files(get_data_dir())

    if os.environ.get("EGM_ELECTRON") == "1":
        threading.Thread(target=_exit_when_electron_is_gone, daemon=True, name="parent-watch").start()
    threading.Thread(target=_setup_ffmpeg_at_start, daemon=True, name="ffmpeg-setup").start()
    # Electron launches Flask with PORT in the env and then polls that exact port.
    # The env value MUST win over the persisted flask_port setting — otherwise a
    # stale or hand-edited setting binds Flask to a port Electron never connects
    # to, bricking the app with no visible error. Settings value is the fallback
    # only when launched outside Electron (e.g. bare `python app.py`).
    # Safe port resolution: env PORT (from Electron) wins; persisted flask_port is
    # the fallback. Parse defensively and validate the range so a corrupted or
    # hand-edited setting can never crash startup — fall back to 8899 if invalid.
    def _resolve_port():
        for candidate in (os.environ.get("PORT"), _load_settings().get("flask_port")):
            try:
                p = int(candidate)
            except (TypeError, ValueError):
                continue
            if 1024 <= p <= 65535:
                return p
        return 8899
    port = _resolve_port()
    host = "127.0.0.1"  # always localhost — never exposed to network
    def _serve():
        try:
            app.run(host=host, port=port, threaded=True, use_reloader=False)
        finally:
            # app.run only comes back when the server could not start (the port is taken by another
            # program or by a backend from an earlier run); waiting on with no server helps nobody.
            # Code 3 tells the shell why.
            os._exit(3)
    threading.Thread(target=_serve, daemon=True, name="flask").start()
    if os.environ.get("EGM_ELECTRON") == "1":
        threading.Thread(target=_watch_own_port, args=(host, port), daemon=True, name="port-check").start()
    threading.Thread(target=_warm_templates, args=(host, port), daemon=True, name="template-warmup").start()

    # Under Electron: keep Flask alive; Electron manages the window and lifecycle.
    print(f"[EGM Downloader] running on http://{host}:{port}")
    try: threading.Event().wait()
    except KeyboardInterrupt: pass
