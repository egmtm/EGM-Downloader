"""Known answers: four feeds signed with the real keys, checked with what the repository holds.

tests/signed_feeds/ holds the four 1.5.6.0 feeds, signed again on Dec 7, 2026 by scripts/sign-manifest.py with
both real keys (on Windows, cryptography 48.0.0). They were never published in this form; their content is the
published one. Every other signing test makes throwaway keys, so only these show that

* keys/egm_manifest_mldsa87_public.pem is the pair of the key that really signs,
* the cryptography installed today still verifies what 48.0.0 signed,
* the payload rule and the four labels of the script are the ones real signatures were made under.

They hold no secret: the content is public, and a signature tells nothing about its key. The files are kept with
LF line ends; both signatures are over the parsed content, so line ends do not matter.
"""
import base64
import importlib.util
import json
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric import mldsa
from cryptography.hazmat.primitives.serialization import load_pem_public_key

ROOT = Path(__file__).resolve().parent.parent
FEEDS = ROOT / "tests" / "signed_feeds"
# Written out here on purpose, not read from the script: the labels the real signatures were made under.
LABELS = {
    "egm-version.json": b"egm-feed:windows",
    "egm-portable-version.json": b"egm-feed:portable",
    "egmac-update.json": b"egm-feed:mac",
    "egmlinux-update.json": b"egm-feed:linux",
}
ML_DSA_87_SIGNATURE_BYTES = 4627


def _script():
    spec = importlib.util.spec_from_file_location("egm_sign_manifest_known", ROOT / "scripts" / "sign-manifest.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _feed(name):
    """Kept as <name>.signed.json: .gitignore leaves a file with a feed's own name out of the repository."""
    return json.loads((FEEDS / name.replace(".json", ".signed.json")).read_bytes())


def _key():
    key = load_pem_public_key((ROOT / "keys" / "egm_manifest_mldsa87_public.pem").read_bytes())
    assert isinstance(key, mldsa.MLDSA87PublicKey)
    return key


def _verifies(data, label):
    """The rule written out a second time: ML-DSA-87 over the canonical feed without every field whose name
    starts with "signature", with the label as its context."""
    kept = {k: v for k, v in data.items() if not k.startswith("signature")}
    payload = json.dumps(kept, sort_keys=True, separators=(",", ":")).encode("utf-8")
    try:
        _key().verify(base64.b64decode(data["signature_mldsa87"], validate=True), payload, label)
        return True
    except Exception:
        return False


def _flip(b64):
    raw = bytearray(base64.b64decode(b64))
    raw[len(raw) // 2] ^= 1
    return base64.b64encode(bytes(raw)).decode()


@pytest.mark.parametrize("name", sorted(LABELS))
def test_a_feed_signed_with_the_real_keys_carries_exactly_the_two_signatures(name):
    data = _feed(name)
    assert (data["version"], data["build"]) == ("1.5.6.0", 180)
    assert sorted(k for k in data if k.startswith("signature")) == ["signature", "signature_mldsa87"]
    assert len(base64.b64decode(data["signature"], validate=True)) == 64
    assert len(base64.b64decode(data["signature_mldsa87"], validate=True)) == ML_DSA_87_SIGNATURE_BYTES


@pytest.mark.parametrize("name", sorted(LABELS))
def test_the_key_file_verifies_it_under_its_own_label_and_under_no_other(name):
    data = _feed(name)
    assert _verifies(data, LABELS[name]) is True
    for other in [label for label in LABELS.values() if label != LABELS[name]] + [b"", None]:
        assert _verifies(data, other) is False, other


@pytest.mark.parametrize("name", sorted(LABELS))
def test_the_scripts_own_rule_and_label_verify_it_too(name):
    mod, data = _script(), _feed(name)
    assert mod._mldsa_verifies(data, _key(), mod.LABELS[name]) is True


@pytest.mark.parametrize("name", sorted(LABELS))
def test_the_installed_apps_check_accepts_it_with_the_key_the_apps_trust(name):
    mod, data = _script(), _feed(name)
    assert mod._old_app_check(data, mod.TRUSTED_ED25519_PEM) is True


@pytest.mark.parametrize("name", sorted(LABELS))
def test_a_changed_copy_is_refused(name):
    mod, data = _script(), _feed(name)
    one_bit = dict(data, signature_mldsa87=_flip(data["signature_mldsa87"]))
    assert _verifies(one_bit, LABELS[name]) is False
    assert mod._old_app_check(one_bit, mod.TRUSTED_ED25519_PEM) is False        # Ed25519 covers that field too
    newer = dict(data, build=data["build"] + 1)
    assert _verifies(newer, LABELS[name]) is False
    assert mod._old_app_check(newer, mod.TRUSTED_ED25519_PEM) is False
    without = {k: v for k, v in data.items() if k != "signature_mldsa87"}
    assert _verifies(without, LABELS[name]) is False
    assert mod._old_app_check(without, mod.TRUSTED_ED25519_PEM) is False


# ── The check 1.5.6.1 and later run, with the keys they embed (nothing replaced) ─────────────────────

APP_OF = {"egm-version.json": "app.py", "egmac-update.json": "mac/app.py", "egmlinux-update.json": "linux/app.py"}


@pytest.fixture(scope="module", params=sorted(APP_OF.items()))
def own(request, tmp_path_factory):
    """Each checker with its own feed. The portable feed has no checker: the portable app does not update."""
    name, rel = request.param
    if rel == "app.py":
        return name, request.getfixturevalue("app_module")
    home = str(tmp_path_factory.mktemp("home"))
    mp = pytest.MonkeyPatch()
    for var in ("HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME"):
        mp.setenv(var, home)
    try:
        spec = importlib.util.spec_from_file_location("egm_known_answer_" + rel.split("/")[0], ROOT / rel)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        mp.undo()
    return name, mod


def test_each_app_accepts_its_own_real_feed_with_both_signatures(own):
    name, app = own
    data = _feed(name)
    assert app._verify_manifest(data) is True
    assert app._verify_manifest_mldsa87(data) is True


def test_each_app_refuses_the_other_real_feeds_on_the_ml_dsa_signature(own):
    name, app = own
    for other in sorted(LABELS):
        if other != name:
            assert app._verify_manifest_mldsa87(_feed(other)) is False, other


def test_each_app_refuses_its_own_real_feed_changed(own):
    name, app = own
    data = _feed(name)
    assert app._verify_manifest_mldsa87(dict(data, signature_mldsa87=_flip(data["signature_mldsa87"]))) is False
    assert app._verify_manifest_mldsa87(dict(data, build=data["build"] + 1)) is False
    assert app._verify_manifest_mldsa87({k: v for k, v in data.items() if k != "signature_mldsa87"}) is False


def test_each_apps_update_check_offers_its_own_real_feed(own, monkeypatch):
    import io

    class _Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    name, app = own
    body = (FEEDS / name.replace(".json", ".signed.json")).read_bytes()
    monkeypatch.setattr(app, "PORTABLE_MODE", False, raising=False)
    monkeypatch.setattr(app, "APP_BUILD", 179)
    monkeypatch.setattr(app, "_safe_urlopen", lambda req, t: _Resp(body))
    d = app.app.test_client().get("/api/check-app-update", headers={"X-EGM-Token": app._API_TOKEN}).get_json()
    assert d.get("up_to_date") is False and d.get("latest_build") == 180, d
    assert d.get("latest_version") == json.loads(body)["version"] == "1.5.6.0"     # passes the version rule
