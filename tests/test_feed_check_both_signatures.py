"""The update check on all three backends requires both signatures on the app's own feed.

* Ed25519 as released: `signature`, over the feed without that field, with the key in _MANIFEST_PUBLIC_KEY_PEM.
* ML-DSA-87, beside it: `signature_mldsa87`, over the feed without every field whose name starts with
  "signature", under the app's own label (fixed in code), with the key in _MANIFEST_MLDSA87_PUBLIC_KEY_PEM.
  Other `signature…` fields are not read. A build whose cryptography cannot check ML-DSA-87 refuses every feed.
* On Mac and Linux the link the page opens comes only from egerena.com; any other gives way to the download page.

Feeds here are written by scripts/sign-manifest.py itself with throwaway keys, so the tool and the check can never
drift apart. Nothing here contacts any outside server.
"""
import base64
import hashlib
import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric import mldsa
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (BestAvailableEncryption, Encoding, PrivateFormat,
                                                          PublicFormat)

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "sign-manifest.py"
APP_FILES = ("app.py", "mac/app.py", "linux/app.py")
# Each backend, its own feed and the label that feed is signed under. The portable feed has no checker.
OWN = {
    "app.py": ("egm-version.json", b"egm-feed:windows"),
    "mac/app.py": ("egmac-update.json", b"egm-feed:mac"),
    "linux/app.py": ("egmlinux-update.json", b"egm-feed:linux"),
}
ARCHIVE_OF = {"egm-version.json": "EGMd.zip", "egm-portable-version.json": "EGMd-portable.zip",
              "egmac-update.json": "EGMdM.zip", "egmlinux-update.json": "EGMdL.zip"}
ED25519_PEM_AS_RELEASED = (
    b"-----BEGIN PUBLIC KEY-----\n"
    b"MCowBQYDK2VwAyEAFiI0KygA+dzE3dAFiL2jYFg5XDtkLHpY5WAX0GgC+xM=\n"
    b"-----END PUBLIC KEY-----\n"
)


def _load(path, tmp_path_factory, name):
    home = str(tmp_path_factory.mktemp("home"))
    mp = pytest.MonkeyPatch()
    for var in ("HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME"):
        mp.setenv(var, home)
    try:
        spec = importlib.util.spec_from_file_location(name, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        mp.undo()
    return mod


@pytest.fixture(scope="module", params=APP_FILES)
def backend(request, tmp_path_factory):
    if request.param == "app.py":
        mod = request.getfixturevalue("app_module")
    else:
        mod = _load(ROOT / request.param, tmp_path_factory, "egm_feed_check_" + request.param.split("/")[0])
    mod._rel = request.param
    return mod


@pytest.fixture
def events(backend, monkeypatch):
    seen = []
    monkeypatch.setattr(backend, "_sec_event", seen.append)
    return seen


def _pem_public(key):
    return key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)


def _feed_content(name):
    archive = ARCHIVE_OF[name]
    return {"_comment": f"feed {name}", "version": "9.9.9.9", "build": 999,
            "_version_notes": ["[ALL] Fixed: a line with ü, ✓ and 日本"], "downloadUrl": "https://egerena.com/apps/x",
            "zip": archive, "_checksums": {"sha256": "ab" * 32, "algorithm": "SHA-256", "file": archive}}


@pytest.fixture
def kit(backend, tmp_path, monkeypatch):
    """The signing tool, trusting throwaway keys; the backend trusts the same keys for one test."""
    spec = importlib.util.spec_from_file_location("egm_sign_manifest_for_check", SCRIPT)
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    ed, ml = Ed25519PrivateKey.generate(), mldsa.MLDSA87PrivateKey.generate()
    monkeypatch.setattr(tool, "TRUSTED_ED25519_PEM", _pem_public(ed))
    monkeypatch.setattr(tool, "TRUSTED_MLDSA87_PEM_SHA256", hashlib.sha256(_pem_public(ml)).hexdigest())
    monkeypatch.setattr(tool.getpass, "getpass", lambda *a, **k: "pw")
    monkeypatch.setattr(backend, "_MANIFEST_PUBLIC_KEY_PEM", _pem_public(ed))
    monkeypatch.setattr(backend, "_MANIFEST_MLDSA87_PUBLIC_KEY_PEM", _pem_public(ml))
    files = {}
    for k, name in ((ed, "ed.pem"), (ml, "ml.pem")):
        files[name] = tmp_path / name
        files[name].write_bytes(k.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, BestAvailableEncryption(b"pw")))

    def sign(name, content=None):
        feed = tmp_path / name
        feed.write_text(json.dumps(content or _feed_content(name), indent=2) + "\n", encoding="utf-8")
        tool.sign_manifest(str(feed), str(files["ed.pem"]), str(files["ml.pem"]))
        return json.loads(feed.read_text(encoding="utf-8"))

    def resign_ed25519(data):
        """Ed25519 made again over everything but `signature`, as the tool makes it last."""
        kept = {k: v for k, v in data.items() if k != "signature"}
        return dict(kept, signature=base64.b64encode(ed.sign(tool._ed25519_payload(kept))).decode("ascii"))

    class Kit:
        pass
    k = Kit()
    k.tool, k.ed, k.ml, k.sign, k.resign_ed25519 = tool, ed, ml, sign, resign_ed25519
    k.own = OWN[backend._rel][0]
    return k


def _both(backend, data):
    return backend._verify_manifest(data) and backend._verify_manifest_mldsa87(data)


def _flip(b64):
    raw = bytearray(base64.b64decode(b64))
    raw[len(raw) // 2] ^= 1
    return base64.b64encode(bytes(raw)).decode()


# ── The constants ─────────────────────────────────────────────────────────────────────────────────

def test_each_backend_embeds_the_real_ml_dsa_key_and_keeps_the_ed25519_key(backend):
    key_file = (ROOT / "keys" / "egm_manifest_mldsa87_public.pem").read_bytes()
    assert backend._MANIFEST_MLDSA87_PUBLIC_KEY_PEM == key_file
    assert hashlib.sha256(backend._MANIFEST_MLDSA87_PUBLIC_KEY_PEM).hexdigest() == \
        "b8403d0de30e6be5b267a0331b8e0b85a125b4cd747b7ccf6b75641186af6a8f"
    from cryptography.hazmat.primitives.serialization import load_pem_public_key
    key = load_pem_public_key(backend._MANIFEST_MLDSA87_PUBLIC_KEY_PEM)
    assert isinstance(key, mldsa.MLDSA87PublicKey)
    der = key.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    raw = key.public_bytes(Encoding.Raw, PublicFormat.Raw)
    assert hashlib.sha256(der).hexdigest() == "e2ba035b7daf5fb5c3d24903c6ebec020f8bf84dc4b696ab8526de2ee1815bcc"
    assert hashlib.sha256(raw).hexdigest() == "43eb00c6956c3a5bfb3eb05d4fe4fa145ada761e0596080f490532724ca295d6"
    assert len(raw) == 2592
    assert backend._MANIFEST_PUBLIC_KEY_PEM == ED25519_PEM_AS_RELEASED


def test_each_backend_checks_under_its_own_label_and_the_size_of_an_ml_dsa_87_signature(backend):
    assert backend._MANIFEST_MLDSA87_LABEL == OWN[backend._rel][1]
    assert backend._MLDSA87_SIGNATURE_BYTES == 4627


def test_the_label_is_the_one_the_signing_tool_uses_for_that_feed(backend):
    spec = importlib.util.spec_from_file_location("egm_sign_manifest_labels", SCRIPT)
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    assert tool.LABELS[OWN[backend._rel][0]] == backend._MANIFEST_MLDSA87_LABEL


def test_the_three_ml_dsa_checks_are_the_same_but_for_the_label():
    def function(rel):
        src = (ROOT / rel).read_text(encoding="utf-8")
        start = src.index("_MANIFEST_MLDSA87_PUBLIC_KEY_PEM = (")
        end = src.index("def _is_allowed_host(")
        return src[start:end].replace(OWN[rel][1].decode(), "LABEL")
    assert function("app.py") == function("mac/app.py") == function("linux/app.py")


def test_the_ml_dsa_check_reads_one_field_of_the_feed_and_takes_its_label_from_the_code():
    """Nothing in the feed chooses how it is checked: the function reads `signature_mldsa87`, walks the fields
    for the payload, and verifies under the constant label. A label, key or length taken from the feed fails here."""
    import ast
    for rel in APP_FILES:
        tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
        check = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_verify_manifest_mldsa87")
        from_feed = sorted(ast.unparse(n) for n in ast.walk(check)
                           if isinstance(n, (ast.Attribute, ast.Subscript)) and getattr(n.value, "id", None) == "data")
        assert from_feed == ["data.get", "data.items"], (rel, from_feed)
        calls = [n for n in ast.walk(check) if isinstance(n, ast.Call)]
        gets = [ast.unparse(n) for n in calls if ast.unparse(n.func) == "data.get"]
        assert gets == ["data.get('signature_mldsa87')"], (rel, gets)
        verifies = [ast.unparse(n) for n in calls if ast.unparse(n.func) == "pub_key.verify"]
        assert verifies == ["pub_key.verify(sig, payload, _MANIFEST_MLDSA87_LABEL)"], (rel, verifies)


# ── What the tool writes, the check accepts ──────────────────────────────────────────────────────────

def test_the_feed_the_tool_writes_passes_both_checks_with_a_non_ascii_note(backend, kit):
    data = kit.sign(kit.own)
    assert any(ord(c) > 127 for c in json.dumps(data, ensure_ascii=False))
    assert backend._verify_manifest(data) is True
    assert backend._verify_manifest_mldsa87(data) is True
    assert kit.tool._old_app_check(data, _pem_public(kit.ed)) is True      # and the apps already installed


@pytest.mark.parametrize("other", sorted(ARCHIVE_OF))
def test_a_feed_signed_for_another_platform_is_refused(backend, kit, other):
    if other == kit.own:
        pytest.skip("its own feed")
    data = kit.sign(other)
    assert backend._verify_manifest(data) is True                         # Ed25519 knows no platform
    assert backend._verify_manifest_mldsa87(data) is False


# ── The signing order (option 2) ────────────────────────────────────────────────────────────────────

def test_a_third_signature_made_before_ed25519_is_ignored(backend, kit):
    """A later signature (SLH-DSA, say) is added before Ed25519 is made last: this release must not refuse it."""
    data = kit.sign(kit.own)
    third = kit.resign_ed25519(dict(data, signature_slhdsa=base64.b64encode(b"\x01" * 49856).decode("ascii")))
    assert _both(backend, third) is True


def test_a_field_added_after_ed25519_is_refused(backend, kit):
    data = dict(kit.sign(kit.own), signature_slhdsa="added after the last signature")
    assert backend._verify_manifest(data) is False


def test_a_large_later_signature_is_not_refused_for_its_size(backend, kit, monkeypatch, events):
    """No size limit on the feed: an SLH-DSA signature as base64 is up to about 66 KB."""
    data = kit.resign_ed25519(dict(kit.sign(kit.own), signature_slhdsa="A" * 66_000))
    monkeypatch.setattr(backend, "PORTABLE_MODE", False, raising=False)
    monkeypatch.setattr(backend, "_safe_urlopen", lambda req, t: _Resp(json.dumps(data).encode()))
    d = _route(backend)
    assert "error" not in d and d["latest_build"] == 999, d


# ── Refusals ─────────────────────────────────────────────────────────────────────────────────────────

def test_an_ed25519_only_feed_is_refused(backend, kit):
    """The downgrade: the feed as apps before 1.5.6.1 accept it, with the ML-DSA signature taken out."""
    data = kit.sign(kit.own)
    ed_only = kit.resign_ed25519({k: v for k, v in data.items() if k != "signature_mldsa87"})
    assert backend._verify_manifest(ed_only) is True
    assert backend._verify_manifest_mldsa87(ed_only) is False


def test_each_signature_tampered_alone_and_the_content_changed_are_refused(backend, kit):
    data = kit.sign(kit.own)
    bad_ml = kit.resign_ed25519(dict(data, signature_mldsa87=_flip(data["signature_mldsa87"])))
    assert backend._verify_manifest(bad_ml) is True and backend._verify_manifest_mldsa87(bad_ml) is False
    bad_ed = dict(data, signature=_flip(data["signature"]))
    assert backend._verify_manifest(bad_ed) is False and backend._verify_manifest_mldsa87(bad_ed) is True
    changed = kit.resign_ed25519(dict(data, build=1000))
    assert backend._verify_manifest_mldsa87(changed) is False


def test_signatures_swapped_between_two_feeds_are_refused(backend, kit):
    own = kit.sign(kit.own)
    content = _feed_content(kit.own)
    content["build"] = 998
    other = kit.sign(kit.own, content)
    swapped = kit.resign_ed25519(dict(own, signature_mldsa87=other["signature_mldsa87"]))
    assert backend._verify_manifest_mldsa87(swapped) is False


@pytest.mark.parametrize("value", [
    "%%%", " " + "A" * 6168, "A" * 6168 + "\n", "A" * 6168 + "=",       # not strict base64
    None, 5, ["A" * 6168], {"sig": "A" * 6168}, "",                        # not a string, or empty
])
def test_a_malformed_ml_dsa_field_is_refused(backend, kit, value):
    data = kit.resign_ed25519(dict(kit.sign(kit.own), signature_mldsa87=value))
    assert backend._verify_manifest_mldsa87(data) is False


@pytest.mark.parametrize("junk", ["\n", " ", "!", "*"])
def test_a_valid_signature_with_a_stray_character_is_refused(backend, kit, junk):
    """Lenient base64 would skip the character and decode the valid signature: only strict base64 is read."""
    data = kit.sign(kit.own)
    sig = data["signature_mldsa87"]
    data = kit.resign_ed25519(dict(data, signature_mldsa87=sig[:100] + junk + sig[100:]))
    assert base64.b64decode(data["signature_mldsa87"]) == base64.b64decode(sig)      # what lenient base64 reads
    assert backend._verify_manifest_mldsa87(data) is False


@pytest.mark.parametrize("change", [b"\x00", b""])
def test_only_exactly_4627_decoded_bytes_are_accepted(backend, kit, change):
    data = kit.sign(kit.own)
    raw = base64.b64decode(data["signature_mldsa87"])
    bad = raw + change if change else raw[:-1]
    assert len(raw) == 4627
    data = kit.resign_ed25519(dict(data, signature_mldsa87=base64.b64encode(bad).decode("ascii")))
    assert backend._verify_manifest_mldsa87(data) is False


def test_a_build_without_ml_dsa_refuses_every_feed_and_logs_why(backend, kit, monkeypatch, events):
    data = kit.sign(kit.own)
    import cryptography.hazmat.primitives.asymmetric as asymmetric
    monkeypatch.setitem(sys.modules, "cryptography.hazmat.primitives.asymmetric.mldsa", None)
    monkeypatch.delattr(asymmetric, "mldsa", raising=False)
    assert backend._verify_manifest_mldsa87(data) is False
    assert events == ["ML-DSA-87 cannot be checked in this build (ModuleNotFoundError) — update check aborted"]


def test_a_cryptography_that_cannot_load_the_key_refuses_every_feed_and_logs_why(backend, kit, monkeypatch, events):
    """As cryptography 47 does: the module imports, but an ML-DSA-87 key is an unknown key type."""
    from cryptography.exceptions import UnsupportedAlgorithm
    from cryptography.hazmat.primitives import serialization
    data = kit.sign(kit.own)

    def unknown(pem):
        raise UnsupportedAlgorithm("Unknown key type: 2.16.840.1.101.3.4.3.19")
    monkeypatch.setattr(serialization, "load_pem_public_key", unknown)
    assert backend._verify_manifest_mldsa87(data) is False
    assert len(events) == 1 and "(UnsupportedAlgorithm)" in events[0]


def test_a_key_that_is_not_ml_dsa_87_refuses_every_feed(backend, kit, monkeypatch, events):
    monkeypatch.setattr(backend, "_MANIFEST_MLDSA87_PUBLIC_KEY_PEM", _pem_public(kit.ed))
    assert backend._verify_manifest_mldsa87(kit.sign(kit.own)) is False
    assert len(events) == 1 and "(TypeError)" in events[0]


# ── Through the route ────────────────────────────────────────────────────────────────────────────────

class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _route(backend):
    return backend.app.test_client().get("/api/check-app-update",
                                         headers={"X-EGM-Token": backend._API_TOKEN}).get_json()


def _serve(backend, monkeypatch, body):
    monkeypatch.setattr(backend, "PORTABLE_MODE", False, raising=False)
    monkeypatch.setattr(backend, "APP_BUILD", 100)
    monkeypatch.setattr(backend, "_safe_urlopen", lambda req, t: _Resp(body))


def test_the_route_offers_a_feed_with_both_signatures(backend, kit, monkeypatch):
    _serve(backend, monkeypatch, json.dumps(kit.sign(kit.own)).encode())
    d = _route(backend)
    assert d.get("up_to_date") is False and d.get("latest_build") == 999, d


def test_the_route_refuses_a_feed_without_the_ml_dsa_signature_and_logs_it(backend, kit, monkeypatch, events):
    data = kit.sign(kit.own)
    _serve(backend, monkeypatch, json.dumps(kit.resign_ed25519(
        {k: v for k, v in data.items() if k != "signature_mldsa87"})).encode())
    d = _route(backend)
    assert d.get("error") == "Manifest verification failed" and "latest_build" not in d, d
    assert events == ["Manifest ML-DSA-87 signature INVALID or MISSING — update check aborted"]


def test_the_address_each_backend_asks_is_the_feed_its_own_label_is_for(backend, kit, monkeypatch):
    """The label a backend checks under and the address it fetches are two constants. Were they for two different
    feeds, that app would refuse every feed for good. So the address the route really asks is looked up in the
    signing tool's own table of labels."""
    asked = []

    def answer(req, timeout):
        asked.append(req if isinstance(req, str) else req.full_url)
        return _Resp(json.dumps(kit.sign(kit.own)).encode())
    monkeypatch.setattr(backend, "PORTABLE_MODE", False, raising=False)
    monkeypatch.setattr(backend, "APP_BUILD", 100)
    monkeypatch.setattr(backend, "_safe_urlopen", answer)
    assert _route(backend).get("latest_build") == 999
    assert asked == ["https://egerena.com/apps/" + OWN[backend._rel][0]]
    assert kit.tool.LABELS[asked[0].rsplit("/", 1)[-1]] == backend._MANIFEST_MLDSA87_LABEL


@pytest.mark.parametrize("body", [b"[1, 2]", b'"a feed"', b"7", b"null"])
def test_the_route_refuses_a_feed_that_is_not_an_object(backend, monkeypatch, events, body):
    monkeypatch.setattr(backend, "_verify_manifest", lambda d: pytest.fail("checked a feed that is not an object"))
    _serve(backend, monkeypatch, body)
    d = _route(backend)
    assert d.get("error") == "Manifest verification failed", d
    assert events == ["Manifest signature INVALID or MISSING — update check aborted"]


# ── The link the page opens (Mac and Linux) ──────────────────────────────────────────────────────────

PAGE = {"mac/app.py": "https://egerena.com/apps/egmac.html", "linux/app.py": "https://egerena.com/apps/egml.html"}
FOREIGN = [
    "https://evil.example/EGMd.zip", "http://egerena.com/apps/EGMdM.zip", "https://egerena.com.evil/",
    "https://evil/egerena.com/", "https://egerena.com@evil.com/", "https://egerena.com:443@evil.com/",
    "javascript:alert(1)", "file:///etc/passwd", "", "None", "//evil.com/", "https://egerena.co/",
]


def _link_check(backend, monkeypatch, feed):
    monkeypatch.setattr(backend, "_verify_manifest", lambda d: True)
    monkeypatch.setattr(backend, "_verify_manifest_mldsa87", lambda d: True)
    _serve(backend, monkeypatch, json.dumps(feed).encode())
    return _route(backend)


def _links(backend, d):
    return [d["zip_url"], d["download_url"]] if backend._rel == "mac/app.py" else [d["download_url"]]


@pytest.mark.parametrize("url", ["https://egerena.com/apps/EGMdM.zip", "https://egerena.com/apps/egml.html"])
def test_a_link_on_egerena_com_is_passed_on(backend, monkeypatch, events, url):
    if backend._rel == "app.py":
        pytest.skip("Windows downloads the zip itself, and its download route holds it to egerena.com")
    d = _link_check(backend, monkeypatch, {"version": "9.9", "build": 999, "downloadUrl": url})
    assert _links(backend, d) == [url] * len(_links(backend, d)) and events == []


@pytest.mark.parametrize("url", FOREIGN)
def test_any_other_link_gives_way_to_the_download_page(backend, monkeypatch, events, url):
    if backend._rel == "app.py":
        pytest.skip("Windows downloads the zip itself, and its download route holds it to egerena.com")
    d = _link_check(backend, monkeypatch, {"version": "9.9", "build": 999, "downloadUrl": url})
    assert _links(backend, d) == [PAGE[backend._rel]] * len(_links(backend, d)), d
    assert events == ["Update link outside egerena.com — download page used instead"]


def test_on_mac_an_old_style_zip_url_is_held_to_egerena_com_too(backend, monkeypatch, events):
    if backend._rel != "mac/app.py":
        pytest.skip("only the Mac route reads zip_url")
    d = _link_check(backend, monkeypatch, {"version": "9.9", "build": 999, "zip_url": "https://egerena.com@evil.com/"})
    assert d["zip_url"] == d["download_url"] == PAGE["mac/app.py"]


@pytest.mark.parametrize("url", [u for u in FOREIGN if u])
def test_on_mac_the_old_style_download_link_is_held_to_egerena_com_too(backend, monkeypatch, events, url):
    """The Mac route also hands the page a `download` link, which the update dialog opens from its Open Page
    button. Today's feeds carry none; one that does is held to the same rule as the other two links."""
    if backend._rel != "mac/app.py":
        pytest.skip("only the Mac route is held here: Linux hands on no download link")
    good = "https://egerena.com/apps/EGMdM.zip"
    d = _link_check(backend, monkeypatch, {"version": "9.9", "build": 999, "downloadUrl": good, "download": url})
    assert (d["zip_url"], d["download_url"], d["download"]) == (good, good, PAGE["mac/app.py"]), d
    assert events == ["Update link outside egerena.com — download page used instead"]


def test_on_mac_a_download_link_on_egerena_com_is_passed_on_and_none_stays_none(backend, monkeypatch, events):
    if backend._rel != "mac/app.py":
        pytest.skip("only the Mac route is held here: Linux hands on no download link")
    good = "https://egerena.com/apps/EGMdM.zip"
    page = "https://egerena.com/apps/egmac.html"
    d = _link_check(backend, monkeypatch, {"version": "9.9", "build": 999, "downloadUrl": good, "download": page})
    assert d["download"] == page
    d = _link_check(backend, monkeypatch, {"version": "9.9", "build": 999, "downloadUrl": good})
    assert d["download"] == "" and events == []            # no link, so the dialog shows no Open Page button


@pytest.mark.parametrize("url", [u for u in FOREIGN if u])
def test_on_windows_the_old_style_download_link_is_held_to_egerena_com(backend, monkeypatch, events, url):
    """Windows downloads its update itself, but its update dialog has the same Open Page button for `download`."""
    if backend._rel != "app.py":
        pytest.skip("the Mac route is held above, and Linux hands on no download link")
    good = "https://egerena.com/apps/EGMd.zip"
    d = _link_check(backend, monkeypatch, {"version": "9.9", "build": 999, "downloadUrl": good, "download": url})
    assert (d["zip_url"], d["download"]) == (good, "https://egerena.com/apps/egm.html"), d
    assert events == ["Update link outside egerena.com — download page used instead"]


def test_on_windows_a_download_link_on_egerena_com_is_passed_on_and_none_stays_none(backend, monkeypatch, events):
    if backend._rel != "app.py":
        pytest.skip("the Mac route is held above, and Linux hands on no download link")
    good = "https://egerena.com/apps/EGMd.zip"
    page = "https://egerena.com/apps/egm.html"
    d = _link_check(backend, monkeypatch, {"version": "9.9", "build": 999, "downloadUrl": good, "download": page})
    assert d["download"] == page
    d = _link_check(backend, monkeypatch, {"version": "9.9", "build": 999, "downloadUrl": good})
    assert d["download"] == "" and events == []


# ── The builds (Mac and Linux run the Python they pack) ──────────────────────────────────────────────

def _build_check(rel):
    src = (ROOT / rel).read_text(encoding="utf-8")
    start = src.index("# ── The bundled Python must check ML-DSA-87")
    begin = src.index("\n", src.index("<<'PYEOF'", start)) + 1      # the program starts on the next line
    end = src.index("\nPYEOF\n", start)
    return src, start, src[start:begin], src[begin:end]


BUILDS = [("mac/BUILD.sh", "$MAC_DIR/app.py", "mac/app.py", b"egm-feed:mac"),
          ("linux/BUILD.sh", "$LINUX_DIR/app.py", "linux/app.py", b"egm-feed:linux")]


def _run(program, app_file):
    import subprocess
    return subprocess.run([sys.executable, "-I", "-B", "-", str(app_file)], input=program, text=True,
                          capture_output=True)


@pytest.mark.parametrize("rel,arg,app_rel,label", BUILDS)
def test_the_build_check_sits_after_the_strip_and_reads_only_the_apps_own_app_py(rel, arg, app_rel, label):
    """The Mac source zip carries app.py but no keys/ and no tests/: the check must need nothing else."""
    src, start, shell, program = _build_check(rel)
    assert src.index('echo "   ✓ Python bundle stripped"') < start < src.index("# ── Build Electron")
    assert f'"$PYTHON_DIR/bin/python3" -I -B - "{arg}"' in shell and shell.rstrip().endswith("exit 1; }")
    block = src[start:src.index("\nPYEOF\n", start)]
    for outside in ("keys/", "tests/", "signed_feeds", "REPO_ROOT"):
        assert outside not in block, outside
    assert f'label != b"{label.decode()}"' in program


@pytest.mark.parametrize("rel,arg,app_rel,label", BUILDS)
def test_the_build_check_passes_on_the_real_app_py_and_stops_on_a_wrong_key_or_label(rel, arg, app_rel, label,
                                                                                    tmp_path):
    program = _build_check(rel)[3]
    ok = _run(program, ROOT / app_rel)
    assert ok.returncode == 0 and "✓ ML-DSA-87 works in the bundled Python" in ok.stdout, ok.stderr
    app_src = (ROOT / app_rel).read_text(encoding="utf-8")
    pem_start = app_src.index("_MANIFEST_MLDSA87_PUBLIC_KEY_PEM = (")
    pem_end = app_src.index(")\n", pem_start) + 2
    ed_pem = ("_MANIFEST_MLDSA87_PUBLIC_KEY_PEM = (\n" + "".join(f'    b"{line}\\n"\n' for line in
              ED25519_PEM_AS_RELEASED.decode().splitlines()) + ")\n")
    wrong = {
        "an Ed25519 key": app_src[:pem_start] + ed_pem + app_src[pem_end:],
        "another label": app_src.replace(f'_MANIFEST_MLDSA87_LABEL = b"{label.decode()}"',
                                         '_MANIFEST_MLDSA87_LABEL = b"egm-feed:windows"'),
        "no key": app_src.replace("_MANIFEST_MLDSA87_PUBLIC_KEY_PEM = (", "_SOMETHING_ELSE = ("),
    }
    for what, text in wrong.items():
        assert text != app_src, what
        bad_file = tmp_path / f"{what}.py"
        bad_file.write_text(text, encoding="utf-8")
        assert _run(program, bad_file).returncode != 0, what


# A stand in for the key the build check makes for itself: its verify does what the case says.
_OWN_KEY_STAND_IN = """
from cryptography.exceptions import InvalidSignature as _Invalid
from cryptography.hazmat.primitives.asymmetric import mldsa as _mldsa
class _Public:
    def verify(self, signature, message, context=None):
        {verify}
class _Private:
    def sign(self, message, context=None):
        return b"signature"
    def public_key(self):
        return _Public()
_mldsa.MLDSA87PrivateKey.generate = classmethod(lambda cls: _Private())
"""


@pytest.mark.parametrize("rel,arg,app_rel,label", BUILDS)
@pytest.mark.parametrize("verify,says", [("raise _Invalid()", "InvalidSignature"),
                                         ("pass", "accepted a signature over another message")])
def test_the_build_check_stops_when_its_own_sign_and_verify_does_not_hold(rel, arg, app_rel, label, verify, says):
    """The key and label loading alone is not the proof: the packed Python has to sign and verify, and has to
    refuse a signature over another message. With a library that verifies nothing, or anything, the build stops."""
    program = _OWN_KEY_STAND_IN.format(verify=verify) + _build_check(rel)[3]
    r = _run(program, ROOT / app_rel)
    assert r.returncode != 0 and says in r.stderr, (r.stdout, r.stderr)


# ── The version text (the page shows it in the update window) ────────────────────────────────────────

BAD_VERSIONS = [
    "9.9<img src=x onerror=alert(1)>", "", "1", "1.2.3.4.5.6", "1..2", "1.2.", ".1.2", "1.2.3a",
    "１.５.６.１",                     # fullwidth digits: \d would take them
    "١.٥.٦.١",                         # Arabic-Indic digits: \d would take them too
    "1.5.6.1\n2", "1.5.6.1<b>", ["1.5.6.1"], {"v": "1.5.6.1"}, None, True,
]


@pytest.mark.parametrize("version", BAD_VERSIONS, ids=repr)
def test_a_feed_whose_version_is_not_digits_and_dots_is_refused_whole(backend, kit, monkeypatch, events, version):
    """Signed with both keys, so only the version rule stands between it and the update window."""
    content = dict(_feed_content(kit.own), version=version)
    data = kit.sign(kit.own, content)
    assert _both(backend, data) is True
    _serve(backend, monkeypatch, json.dumps(data).encode())
    r = backend.app.test_client().get("/api/check-app-update", headers={"X-EGM-Token": backend._API_TOKEN})
    assert r.status_code == 502 and r.get_json() == {"error": "Manifest verification failed"}, r.get_json()
    assert events == ["Manifest version is not digits and dots — update check aborted"]


@pytest.mark.parametrize("version,shown", [("1.5.6.1", "1.5.6.1"), ("10.20", "10.20"), ("1.2.3.4.5", "1.2.3.4.5"),
                                           (" 1.5.6.1\n", "1.5.6.1"),
                                           (1.5, "1.5")])          # a plain number reads as its text
def test_a_version_of_two_to_five_numbers_is_passed_on(backend, kit, monkeypatch, events, version, shown):
    data = kit.sign(kit.own, dict(_feed_content(kit.own), version=version))
    _serve(backend, monkeypatch, json.dumps(data).encode())
    d = _route(backend)
    assert d.get("latest_version") == shown and d.get("latest_build") == 999 and events == [], d


def test_the_version_rule_is_the_same_in_the_three_routes():
    rule = 'if not _re.fullmatch(r"[0-9]+(\\.[0-9]+){1,4}", latest_ver):'
    for rel in APP_FILES:
        src = (ROOT / rel).read_text(encoding="utf-8")
        assert src.count(rule) == 1, rel
        at = src.index(rule)
        assert src.index("if not _verify_manifest_mldsa87(data):") < at < src.index('"latest_version":  latest_ver')
