"""scripts/sign-manifest.py signs every feed with both keys: ML-DSA-87 first, Ed25519 last.

ML-DSA-87 covers the feed without every field whose name starts with "signature", with the
feed's label as its context; Ed25519 covers everything but `signature`, today's rule, which the
installed apps check. The command checks both before it writes, and writes nothing when a check
fails. All keys here are throwaway keys made in the test. ML-DSA signing is randomized, so the
tests verify signatures and never compare their bytes.
"""
import base64
import hashlib
import importlib.util
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives.asymmetric import mldsa
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    BestAvailableEncryption,
    Encoding,
    PrivateFormat,
    PublicFormat,
)

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "sign-manifest.py"
APP_FILES = ("app.py", "mac/app.py", "linux/app.py")


def _load(path=SCRIPT):
    spec = importlib.util.spec_from_file_location("egm_sign_manifest_" + str(abs(hash(path))), path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _pem(key):
    return key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)


def _save(key, path):
    path.write_bytes(key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, BestAvailableEncryption(b"pw")))
    return path


ARCHIVE_OF = {"egm-version.json": "EGMd.zip", "egm-portable-version.json": "EGMd-portable.zip",
              "egmac-update.json": "EGMdM.zip", "egmlinux-update.json": "EGMdL.zip"}


def _feed_content(name):
    archive = ARCHIVE_OF.get(name, "Other.zip")
    return {"_comment": f"feed {name}", "version": "9.9.9.9", "build": 999,
            "notes": ["[ALL] Fixed: a line with ü and ✓"], "downloadUrl": f"https://egerena.com/apps/{name}",
            "zip": archive, "_checksums": {"sha256": "ab" * 32, "algorithm": "SHA-256", "file": archive},
            "history": [{"version": "9.9.9.8", "notes": ["x"]}]}


@pytest.fixture
def kit(tmp_path, monkeypatch):
    mod = _load()
    ed, ml = Ed25519PrivateKey.generate(), mldsa.MLDSA87PrivateKey.generate()
    monkeypatch.setattr(mod, "TRUSTED_ED25519_PEM", _pem(ed))
    monkeypatch.setattr(mod, "TRUSTED_MLDSA87_PEM_SHA256", hashlib.sha256(_pem(ml)).hexdigest())
    monkeypatch.setattr(mod.getpass, "getpass", lambda *a, **k: "pw")
    feeds = {}
    for name in mod.LABELS:
        feeds[name] = tmp_path / name
        feeds[name].write_text(json.dumps(_feed_content(name), indent=2) + "\n", encoding="utf-8")
    return SimpleNamespace(mod=mod, ed=ed, ml=ml, ed_file=_save(ed, tmp_path / "ed.pem"),
                           ml_file=_save(ml, tmp_path / "ml.pem"), feeds=feeds, folder=tmp_path)


def _sign(kit, name):
    kit.mod.sign_manifest(str(kit.feeds[name]), str(kit.ed_file), str(kit.ml_file))
    return json.loads(kit.feeds[name].read_text(encoding="utf-8"))


def _app_accepts(app_module, monkeypatch, kit, data):
    monkeypatch.setattr(app_module, "_MANIFEST_PUBLIC_KEY_PEM", _pem(kit.ed))
    return app_module._verify_manifest(data)


def _new_checker_accepts(app_module, monkeypatch, kit, data, label):
    """What a first checker release would do under decision 16, option 2: today's check, plus
    ML-DSA-87 required, over the feed without every `signature…` field, under the feed's label."""
    return _app_accepts(app_module, monkeypatch, kit, data) and kit.mod._mldsa_verifies(
        data, kit.ml.public_key(), label)


def _flip(b64):
    raw = bytearray(base64.b64decode(b64))
    raw[len(raw) // 2] ^= 1
    return base64.b64encode(bytes(raw)).decode()


def _without_mldsa(monkeypatch):
    """As in a cryptography older than 48.0.0: the module is not there to import."""
    import cryptography.hazmat.primitives.asymmetric as asymmetric
    monkeypatch.delattr(asymmetric, "mldsa", raising=False)
    monkeypatch.setitem(sys.modules, "cryptography.hazmat.primitives.asymmetric.mldsa", None)


# ── What the command writes ──────────────────────────────────────────────────────────────────

def test_every_feed_it_writes_passes_the_installed_apps_check_and_its_own_label(kit, app_module, monkeypatch):
    for name, label in kit.mod.LABELS.items():
        signed = _sign(kit, name)
        assert sorted(k for k in signed if k.startswith("signature")) == ["signature", "signature_mldsa87"]
        assert _app_accepts(app_module, monkeypatch, kit, signed) is True
        assert kit.mod._mldsa_verifies(signed, kit.ml.public_key(), label) is True


def test_only_the_two_signature_fields_are_added(kit):
    for name in kit.mod.LABELS:
        signed = _sign(kit, name)
        assert {k: v for k, v in signed.items() if not k.startswith("signature")} == _feed_content(name)


def test_signing_again_replaces_the_signatures_of_an_earlier_run(kit, app_module, monkeypatch):
    _sign(kit, "egm-version.json")
    again = _sign(kit, "egm-version.json")
    assert _new_checker_accepts(app_module, monkeypatch, kit, again, b"egm-feed:windows")


def test_the_file_is_written_as_today_indented_with_a_final_newline(kit):
    _sign(kit, "egmac-update.json")
    text = kit.feeds["egmac-update.json"].read_text(encoding="utf-8")
    assert text == json.dumps(json.loads(text), indent=2) + "\n"


# ── The order table (pack section 10) under option 2 ────────────────────────────────────────

@pytest.mark.parametrize("order, old_app, new_checker", [
    (("ml", "ed"), True, True),
    (("third", "ml", "ed"), True, True),
    (("ml", "third", "ed"), True, True),
    (("third", "ed", "ml"), False, False),
])
def test_the_signing_order_table_under_option_2(kit, app_module, monkeypatch, order, old_app, new_checker):
    """A later third signature (a second ML-DSA-87 key stands in for it) can be added before or
    after ML-DSA-87; only Ed25519 has to come last."""
    third = mldsa.MLDSA87PrivateKey.generate()
    label = b"egm-feed:windows"
    data = _feed_content("egm-version.json")
    for step in order:
        if step == "ml":
            data["signature_mldsa87"] = base64.b64encode(kit.ml.sign(kit.mod._mldsa_payload(data), label)).decode()
        elif step == "third":
            data["signature_third"] = base64.b64encode(third.sign(kit.mod._mldsa_payload(data), label)).decode()
        else:
            data["signature"] = base64.b64encode(kit.ed.sign(kit.mod._ed25519_payload(data))).decode()
    assert _app_accepts(app_module, monkeypatch, kit, data) is old_app
    assert _new_checker_accepts(app_module, monkeypatch, kit, data, label) is new_checker


# ── Tampering ────────────────────────────────────────────────────────────────────────────────

def test_each_signature_tampered_alone_is_refused(kit, app_module, monkeypatch):
    signed = _sign(kit, "egm-version.json")
    label = b"egm-feed:windows"
    bad_ml = dict(signed, signature_mldsa87=_flip(signed["signature_mldsa87"]))
    assert kit.mod._mldsa_verifies(bad_ml, kit.ml.public_key(), label) is False
    assert _app_accepts(app_module, monkeypatch, kit, bad_ml) is False   # Ed25519 covers it too
    bad_ed = dict(signed, signature=_flip(signed["signature"]))
    assert _app_accepts(app_module, monkeypatch, kit, bad_ed) is False
    assert _new_checker_accepts(app_module, monkeypatch, kit, bad_ed, label) is False
    changed = dict(signed, build=1000)
    assert _app_accepts(app_module, monkeypatch, kit, changed) is False
    assert kit.mod._mldsa_verifies(changed, kit.ml.public_key(), label) is False


def test_the_ml_dsa_signature_stripped_is_refused(kit, app_module, monkeypatch):
    signed = _sign(kit, "egm-version.json")
    stripped = {k: v for k, v in signed.items() if k != "signature_mldsa87"}
    assert kit.mod._mldsa_verifies(stripped, kit.ml.public_key(), b"egm-feed:windows") is False
    assert _app_accepts(app_module, monkeypatch, kit, stripped) is False


def test_a_signature_verifies_only_under_its_own_feeds_label(kit):
    for name, label in kit.mod.LABELS.items():
        signed = _sign(kit, name)
        for other in [v for v in kit.mod.LABELS.values() if v != label] + [b""]:
            assert kit.mod._mldsa_verifies(signed, kit.ml.public_key(), other) is False


def test_signatures_swapped_between_two_feeds_are_refused(kit, app_module, monkeypatch):
    same = _feed_content("egm-version.json")      # the same content in two feeds: only the label differs
    # the tool would refuse EGMd.zip in the Mac feed; that check is set aside so the label alone is tested
    monkeypatch.setitem(kit.mod.ARCHIVES, "egmac-update.json", "EGMd.zip")
    for name in ("egm-version.json", "egmac-update.json"):
        kit.feeds[name].write_text(json.dumps(same), encoding="utf-8")
    win, mac = _sign(kit, "egm-version.json"), _sign(kit, "egmac-update.json")
    mac_with_win_ml = dict(mac, signature_mldsa87=win["signature_mldsa87"])
    assert kit.mod._mldsa_verifies(mac_with_win_ml, kit.ml.public_key(), b"egm-feed:mac") is False
    assert _app_accepts(app_module, monkeypatch, kit, mac_with_win_ml) is False
    assert _new_checker_accepts(app_module, monkeypatch, kit, win, b"egm-feed:mac") is False
    swapped_both = dict(mac, signature=win["signature"], signature_mldsa87=win["signature_mldsa87"])
    assert _new_checker_accepts(app_module, monkeypatch, kit, swapped_both, b"egm-feed:mac") is False


# ── Refusals write nothing ───────────────────────────────────────────────────────────────────

def _refused(kit, name="egm-version.json", ed=None, ml=None):
    before = kit.feeds[name].read_bytes()
    with pytest.raises(SystemExit) as stop:
        kit.mod.sign_manifest(str(kit.feeds[name]), str(ed or kit.ed_file), str(ml or kit.ml_file))
    assert stop.value.code == 1
    assert kit.feeds[name].read_bytes() == before


def test_a_stray_signature_data_field_is_refused_by_name_before_any_key_is_asked(kit, monkeypatch, capsys):
    data = dict(_feed_content("egm-version.json"), signature_note="not covered by ML-DSA")
    kit.feeds["egm-version.json"].write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(kit.mod.getpass, "getpass", lambda *a, **k: pytest.fail("no passphrase asked"))
    _refused(kit)
    assert "signature_note" in capsys.readouterr().out


def test_an_ed25519_key_the_apps_do_not_trust_writes_nothing(kit, tmp_path):
    _refused(kit, ed=_save(Ed25519PrivateKey.generate(), tmp_path / "other_ed.pem"))


def test_an_untrusted_ed25519_key_is_refused_by_name_before_the_ml_dsa_key_is_asked(kit, tmp_path, monkeypatch,
                                                                                    capsys):
    asked = []
    monkeypatch.setattr(kit.mod.getpass, "getpass", lambda prompt, *a, **k: asked.append(prompt) or "pw")
    _refused(kit, ed=_save(Ed25519PrivateKey.generate(), tmp_path / "other_ed.pem"))
    assert "is not the key the apps trust" in capsys.readouterr().out
    assert asked == ["Passphrase for other_ed.pem: "]


def test_an_ml_dsa_key_that_is_not_the_pinned_one_writes_nothing(kit, tmp_path):
    _refused(kit, ml=_save(mldsa.MLDSA87PrivateKey.generate(), tmp_path / "other_ml.pem"))


def test_the_two_keys_given_in_the_wrong_order_write_nothing(kit):
    _refused(kit, ed=kit.ml_file, ml=kit.ed_file)


def test_a_wrong_passphrase_writes_nothing(kit, monkeypatch):
    monkeypatch.setattr(kit.mod.getpass, "getpass", lambda *a, **k: "wrong")
    _refused(kit)


def test_no_pinned_ml_dsa_key_writes_nothing(kit, monkeypatch):
    monkeypatch.setattr(kit.mod, "TRUSTED_MLDSA87_PEM_SHA256", None)
    _refused(kit)


def test_a_file_that_is_not_one_of_the_four_feeds_is_refused(kit):
    other = kit.folder / "other.json"
    other.write_text(json.dumps(_feed_content("other.json")), encoding="utf-8")
    kit.feeds["other.json"] = other
    _refused(kit, name="other.json")


def test_each_feed_names_its_own_archive_and_no_other():
    assert _load().ARCHIVES == ARCHIVE_OF
    assert set(ARCHIVE_OF) == set(_load().LABELS)


@pytest.mark.parametrize("name", list(ARCHIVE_OF))
@pytest.mark.parametrize("change", ["zip of another feed", "no zip", "checksums file of another feed"])
def test_a_feed_pointing_at_another_archive_is_refused_before_any_key_is_asked(kit, monkeypatch, capsys, name,
                                                                              change):
    data = _feed_content(name)
    other = next(a for n, a in ARCHIVE_OF.items() if n != name)
    if change == "zip of another feed":
        data["zip"] = other
    elif change == "no zip":
        del data["zip"]
    else:
        data["_checksums"]["file"] = other
    kit.feeds[name].write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(kit.mod.getpass, "getpass", lambda *a, **k: pytest.fail("no passphrase asked"))
    _refused(kit, name=name)
    assert f"must point at {ARCHIVE_OF[name]}" in capsys.readouterr().out


def test_a_checksums_block_without_a_file_name_is_still_signed(kit, app_module, monkeypatch):
    data = _feed_content("egm-version.json")
    del data["_checksums"]["file"]
    kit.feeds["egm-version.json"].write_text(json.dumps(data), encoding="utf-8")
    assert _app_accepts(app_module, monkeypatch, kit, _sign(kit, "egm-version.json")) is True


def test_without_ml_dsa_in_cryptography_it_stops_and_writes_nothing(kit, monkeypatch):
    _without_mldsa(monkeypatch)
    _refused(kit)


def test_a_cryptography_with_the_module_but_no_working_ml_dsa_87_stops_before_any_key_is_asked(kit, monkeypatch,
                                                                                               capsys):
    """As in cryptography 47: the module imports, but ML-DSA-87 is not supported."""
    from cryptography.exceptions import UnsupportedAlgorithm

    def unsupported():
        raise UnsupportedAlgorithm("ML-DSA-87 is not supported by this backend")
    monkeypatch.setattr(mldsa.MLDSA87PrivateKey, "generate", staticmethod(unsupported))
    monkeypatch.setattr(kit.mod.getpass, "getpass", lambda *a, **k: pytest.fail("no passphrase asked"))
    _refused(kit)
    assert "has no ML-DSA-87" in capsys.readouterr().out


def test_a_feed_the_installed_apps_would_refuse_is_not_written(kit, monkeypatch):
    monkeypatch.setattr(kit.mod, "_old_app_check", lambda data, pem: False)
    _refused(kit)


def test_an_ml_dsa_signature_that_also_passes_another_label_is_not_written(kit, monkeypatch):
    monkeypatch.setattr(kit.mod, "_mldsa_verifies", lambda data, key, label: True)
    _refused(kit)


# ── It runs on its own, in a signing folder outside the repository ───────────────────────────

def test_it_signs_from_a_folder_outside_the_repository(kit, app_module, monkeypatch, tmp_path):
    folder = tmp_path / "signing"
    folder.mkdir()
    copy = _load(Path(shutil.copy(SCRIPT, folder / "sign-manifest.py")))
    monkeypatch.setattr(copy, "TRUSTED_ED25519_PEM", _pem(kit.ed))
    monkeypatch.setattr(copy, "TRUSTED_MLDSA87_PEM_SHA256", hashlib.sha256(_pem(kit.ml)).hexdigest())
    monkeypatch.setattr(copy.getpass, "getpass", lambda *a, **k: "pw")
    feed = Path(shutil.copy(kit.feeds["egmlinux-update.json"], folder / "egmlinux-update.json"))
    copy.sign_manifest(str(feed), str(kit.ed_file), str(kit.ml_file))
    signed = json.loads(feed.read_text(encoding="utf-8"))
    assert _new_checker_accepts(app_module, monkeypatch, kit, signed, b"egm-feed:linux")


def test_the_command_line_takes_a_feed_and_two_keys_or_makes_the_key(tmp_path):
    for args in ([], ["egm-version.json"], ["egm-version.json", "a.pem"], ["--help"]):
        r = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, cwd=tmp_path)
        assert r.returncode == 1 and "Usage" in r.stdout
    assert list(tmp_path.iterdir()) == []


# ── Passphrases come from the prompt and from nowhere else ───────────────────────────────────

def test_a_passphrase_that_is_refused_is_never_shown(kit, monkeypatch, capsys):
    typed = "a wrong phrase nobody should see"
    for answer in (lambda prompt, *a, **k: typed,                                    # refused for the first key
                   lambda prompt, *a, **k: "pw" if "ed.pem" in prompt else typed):   # refused for the second
        monkeypatch.setattr(kit.mod.getpass, "getpass", answer)
        _refused(kit)
        shown = capsys.readouterr()
        assert "could not load" in shown.out
        assert typed not in shown.out + shown.err


def test_the_command_line_has_no_place_for_a_passphrase(tmp_path):
    """Three file names and nothing else: a fourth argument, or one that starts with a dash, gets the usage."""
    for args in (["egm-version.json", "a.pem", "b.pem", "a passphrase"],
                 ["egm-version.json", "a.pem", "--passphrase=x"],
                 ["egm-version.json", "-p", "b.pem"]):
        r = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, cwd=tmp_path,
                           stdin=subprocess.DEVNULL)
        assert r.returncode == 1 and "Usage" in r.stdout, args
    assert list(tmp_path.iterdir()) == []


def test_it_prints_its_own_sha256_first(tmp_path):
    r = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, cwd=tmp_path,
                       stdin=subprocess.DEVNULL)
    first = r.stdout.splitlines()[0]
    assert first == f"sign-manifest.py SHA-256: {hashlib.sha256(SCRIPT.read_bytes()).hexdigest()}"
    assert "not proof against tampering" in SCRIPT.read_text(encoding="utf-8")


def test_a_console_that_cannot_show_the_tick_does_not_fail_a_good_run(tmp_path, monkeypatch):
    """As on a Windows console in a legacy code page: the run that wrote the files must still end well."""
    import getpass
    import io
    import runpy
    out = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(out, encoding="ascii", errors="strict"))
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--new-mldsa87-key"])
    monkeypatch.setattr(getpass, "getpass", lambda *a, **k: "secret phrase")
    monkeypatch.chdir(tmp_path)
    runpy.run_path(str(SCRIPT), run_name="__main__")
    sys.stdout.flush()
    assert "? Made" in out.getvalue().decode("ascii")
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(
        ["egm_manifest_mldsa87_private.pem", "egm_manifest_mldsa87_public.pem"])


def test_the_script_reads_no_environment_variable_and_its_arguments_in_one_place():
    import ast
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    names = [node.attr if isinstance(node, ast.Attribute) else node.id
             for node in ast.walk(tree) if isinstance(node, (ast.Attribute, ast.Name))]
    assert not {"environ", "environb", "getenv", "getenvb"} & set(names)
    assert names.count("argv") == 1


# ── The pins and the copy of today's check ──────────────────────────────────────────────────

def _app_key(rel):
    import ast
    src = (ROOT / rel).read_text(encoding="utf-8")
    m = re.search(r"^_MANIFEST_PUBLIC_KEY_PEM\s*=\s*(\(.*?\))\s*$", src, re.M | re.S)
    return ast.literal_eval(m.group(1))


def test_the_pinned_ed25519_key_is_the_key_every_app_copy_trusts():
    mod = _load()
    assert {rel: _app_key(rel) for rel in APP_FILES} == {rel: mod.TRUSTED_ED25519_PEM for rel in APP_FILES}


def test_the_ml_dsa_pin_and_the_public_key_file_in_the_repository_agree():
    mod = _load()
    public_file = ROOT / "keys" / "egm_manifest_mldsa87_public.pem"
    if mod.TRUSTED_MLDSA87_PEM_SHA256 is None:
        assert not public_file.exists(), "a public key file in keys/ needs its SHA-256 pinned in the script"
        return
    from cryptography.hazmat.primitives.serialization import load_pem_public_key
    assert hashlib.sha256(public_file.read_bytes()).hexdigest() == mod.TRUSTED_MLDSA87_PEM_SHA256
    assert isinstance(load_pem_public_key(public_file.read_bytes()), mldsa.MLDSA87PublicKey)


def test_the_key_files_are_never_given_other_line_ends_on_checkout():
    """A checkout that converts line ends would change the key file's bytes, and its SHA-256 with them."""
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    r = subprocess.run(["git", "-C", str(ROOT), "check-attr", "text", "--", "keys/egm_manifest_mldsa87_public.pem"],
                       capture_output=True, text=True)
    assert r.stdout.strip() == "keys/egm_manifest_mldsa87_public.pem: text: unset"


def test_the_ml_dsa_key_is_made_so_the_pin_is_set_and_the_key_file_is_there():
    """The test above still allows a script with no pin beside a repository with no key file, as things stood
    before the key was made. The key exists now, so taking both away again must not pass."""
    mod = _load()
    assert re.fullmatch(r"[0-9a-f]{64}", mod.TRUSTED_MLDSA87_PEM_SHA256 or ""), "the ML-DSA-87 pin is not set"
    assert (ROOT / "keys" / "egm_manifest_mldsa87_public.pem").is_file()


def _body_after_docstring(src, name):
    lines = re.search(rf"^def {name}\(.*?(?=^\S)", src, re.S | re.M).group(0).splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == "try:")
    return [line for line in lines[start:] if line.strip()]


def test_the_scripts_copy_of_todays_check_is_word_for_word_the_apps():
    """Word for word app.py and linux/app.py; mac/app.py writes the same imports on fewer lines,
    so there every line but the imports is compared."""
    script = _body_after_docstring(SCRIPT.read_text(encoding="utf-8"), "_old_app_check")
    bodies = {rel: _body_after_docstring((ROOT / rel).read_text(encoding="utf-8"), "_verify_manifest")
              for rel in APP_FILES}
    assert bodies["app.py"] == script
    assert bodies["linux/app.py"] == script

    def without_imports(lines):
        return [line for line in lines if not re.match(r"\s*(import |from )", line)]
    assert without_imports(bodies["mac/app.py"]) == without_imports(script)


# The installed apps keep the check they were released with. When the apps' own check changes, the test above
# changes with it; the two below must not, so the script's copy stays the rule of the apps already installed.
# The SHA-256 is of the copy's lines below its docstring, joined by "\n": _verify_manifest as app.py and
# linux/app.py have it at the tag. Every release that checks feeds (v0.99.12 and later, all three apps) has
# these lines; only the import lines were written on other lines before v1.5.3.2 and in mac/app.py.
RELEASED_CHECK_TAG = "v1.5.6.0"
RELEASED_CHECK_SHA256 = "54b46f50a5eef8d9ef75de39d0a5025ae79a12753836710b114f0d593fb35a83"


def _without_imports(lines):
    return [line for line in lines if not re.match(r"\s*(import |from )", line)]


def test_the_scripts_copy_is_the_check_as_released_whatever_the_apps_check_today():
    script = _body_after_docstring(SCRIPT.read_text(encoding="utf-8"), "_old_app_check")
    assert hashlib.sha256("\n".join(script).encode("utf-8")).hexdigest() == RELEASED_CHECK_SHA256


def test_the_three_apps_at_the_release_tag_hold_the_check_the_script_copies():
    """Where the SHA-256 above comes from: the apps as released, read from the tag and not from this tree."""
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    script = _body_after_docstring(SCRIPT.read_text(encoding="utf-8"), "_old_app_check")
    bodies = {}
    for rel in APP_FILES:
        shown = subprocess.run(["git", "-C", str(ROOT), "show", f"{RELEASED_CHECK_TAG}:{rel}"],
                               capture_output=True, text=True, encoding="utf-8")
        if shown.returncode != 0:
            pytest.skip(f"the {RELEASED_CHECK_TAG} tag is not in this clone")
        bodies[rel] = _body_after_docstring(shown.stdout, "_verify_manifest")
    assert bodies["app.py"] == script
    assert bodies["linux/app.py"] == script
    assert _without_imports(bodies["mac/app.py"]) == _without_imports(script)


def test_the_four_labels_are_distinct_and_name_the_four_published_feeds():
    mod = _load()
    assert set(mod.LABELS) == {"egm-version.json", "egm-portable-version.json", "egmac-update.json",
                               "egmlinux-update.json"}
    assert len(set(mod.LABELS.values())) == 4


def test_the_four_labels_are_exactly_these_bytes():
    """A check of a feed has to use the same bytes as its label. A label changed here alone would sign feeds
    that verify under no label a checker knows, and a signature made under a label is published for good."""
    assert _load().LABELS == {
        "egm-version.json": b"egm-feed:windows",
        "egm-portable-version.json": b"egm-feed:portable",
        "egmac-update.json": b"egm-feed:mac",
        "egmlinux-update.json": b"egm-feed:linux",
    }


# ── Making the ML-DSA-87 key ─────────────────────────────────────────────────────────────────

def _answers(monkeypatch, mod, *answers):
    it = iter(answers)
    monkeypatch.setattr(mod.getpass, "getpass", lambda *a, **k: next(it))


def test_it_makes_a_passphrase_protected_key_pair_that_signs_once_pinned(tmp_path, monkeypatch, capsys,
                                                                       app_module):
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    mod = _load()
    _answers(monkeypatch, mod, "secret phrase", "secret phrase")
    mod.new_mldsa87_key(tmp_path)
    private_file = tmp_path / mod.NEW_PRIVATE_KEY_FILE
    public_file = tmp_path / mod.NEW_PUBLIC_KEY_FILE
    fingerprint = hashlib.sha256(public_file.read_bytes()).hexdigest()
    assert fingerprint in capsys.readouterr().out
    assert b"ENCRYPTED PRIVATE KEY" in private_file.read_bytes()
    with pytest.raises(Exception):
        load_pem_private_key(private_file.read_bytes(), password=b"another phrase")
    key = load_pem_private_key(private_file.read_bytes(), password=b"secret phrase")
    assert isinstance(key, mldsa.MLDSA87PrivateKey)

    ed = Ed25519PrivateKey.generate()                    # end to end with the key just made
    monkeypatch.setattr(mod, "TRUSTED_ED25519_PEM", _pem(ed))
    monkeypatch.setattr(mod, "TRUSTED_MLDSA87_PEM_SHA256", fingerprint)
    feed = tmp_path / "egm-version.json"
    feed.write_text(json.dumps(_feed_content("egm-version.json")), encoding="utf-8")
    _answers(monkeypatch, mod, "pw", "secret phrase")
    mod.sign_manifest(str(feed), str(_save(ed, tmp_path / "ed.pem")), str(private_file))
    signed = json.loads(feed.read_text(encoding="utf-8"))
    assert mod._mldsa_verifies(signed, key.public_key(), b"egm-feed:windows")
    monkeypatch.setattr(app_module, "_MANIFEST_PUBLIC_KEY_PEM", _pem(ed))
    assert app_module._verify_manifest(signed) is True


@pytest.mark.parametrize("existing", ["private", "public"])
def test_it_never_replaces_an_existing_key_file(tmp_path, monkeypatch, existing):
    mod = _load()
    name = mod.NEW_PRIVATE_KEY_FILE if existing == "private" else mod.NEW_PUBLIC_KEY_FILE
    (tmp_path / name).write_bytes(b"keep me")
    _answers(monkeypatch, mod, "secret phrase", "secret phrase")
    with pytest.raises(SystemExit):
        mod.new_mldsa87_key(tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == [name]
    assert (tmp_path / name).read_bytes() == b"keep me"


@pytest.mark.parametrize("first, again", [("secret phrase", "secret phrasE"), ("", "")])
def test_passphrases_that_differ_or_are_empty_make_no_files(tmp_path, monkeypatch, first, again):
    mod = _load()
    _answers(monkeypatch, mod, first, again)
    with pytest.raises(SystemExit):
        mod.new_mldsa87_key(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_without_ml_dsa_no_key_is_made(tmp_path, monkeypatch):
    mod = _load()
    _without_mldsa(monkeypatch)
    _answers(monkeypatch, mod, "secret phrase", "secret phrase")
    with pytest.raises(SystemExit):
        mod.new_mldsa87_key(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_a_key_file_that_fails_to_write_is_removed_too(tmp_path, monkeypatch, capsys):
    """The file exists once open() succeeds, so a write that fails after it must not leave it behind."""
    mod = _load()
    _answers(monkeypatch, mod, "secret phrase", "secret phrase")

    class _DiskFull:
        def __init__(self, f):
            self.f = f

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.f.close()

        def write(self, data):
            raise OSError("no space left on device")
    monkeypatch.setattr(mod, "open", lambda path, mode: _DiskFull(open(path, mode)), raising=False)
    with pytest.raises(SystemExit):
        mod.new_mldsa87_key(tmp_path)
    assert "both files removed" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []


def test_a_key_that_fails_its_check_leaves_no_files(tmp_path, monkeypatch, capsys):
    mod = _load()
    _answers(monkeypatch, mod, "secret phrase", "secret phrase")
    real, calls = mod._public_pem, []

    def second_call_differs(key):          # the saved file, then a different key on reading back
        calls.append(1)
        return real(key) if len(calls) == 1 else real(mldsa.MLDSA87PrivateKey.generate().public_key())
    monkeypatch.setattr(mod, "_public_pem", second_call_differs)
    with pytest.raises(SystemExit):
        mod.new_mldsa87_key(tmp_path)
    assert "not one key pair" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []
