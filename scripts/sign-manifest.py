#!/usr/bin/env python3
"""Sign an EGM update feed with both keys: ML-DSA-87 first, Ed25519 last.

Run it in the signing folder, one command per feed (the two key files sit next to it):
    python3 sign-manifest.py egm-version.json          egm_manifest_private.pem egm_manifest_mldsa87_private.pem
    python3 sign-manifest.py egm-portable-version.json egm_manifest_private.pem egm_manifest_mldsa87_private.pem
    python3 sign-manifest.py egmac-update.json         egm_manifest_private.pem egm_manifest_mldsa87_private.pem
    python3 sign-manifest.py egmlinux-update.json      egm_manifest_private.pem egm_manifest_mldsa87_private.pem

Make the ML-DSA-87 key once, in the signing folder:
    python3 sign-manifest.py --new-mldsa87-key

Signing a feed, in order. Nothing is written unless every check passes, so a feed with one
signature, or a wrong one, never leaves the signing folder:
  1. Reads the feed and drops an old `signature` and `signature_mldsa87` from an earlier run.
     Any other field whose name starts with "signature" stops it: the ML-DSA-87 signature
     does not cover such fields. So does a `zip`, or a `_checksums.file`, that is not the
     feed's own archive (EGMd.zip, EGMd-portable.zip, EGMdM.zip or EGMdL.zip, by file name).
  2. Loads the Ed25519 key and checks it is the one every installed app trusts (pinned below,
     equal to the key in app.py, mac/app.py and linux/app.py). Loads the ML-DSA-87 key and
     checks its public key against the pinned SHA-256.
  3. ML-DSA-87 signs the canonical payload (keys sorted, compact JSON, UTF-8) of the feed
     without every field whose name starts with "signature", with the feed's label as its
     context (egm-feed:windows, :portable, :mac or :linux, taken from the file name). The
     signature goes into `signature_mldsa87`.
  4. Ed25519 signs the canonical payload of the feed without `signature` only, so it covers
     `signature_mldsa87` too. That is today's rule, which installed apps check; it has to come
     last. The signature goes into `signature`.
  5. Checks the feed as it will be written, read back: ML-DSA-87 verifies under the feed's
     label and fails under every other label and with none; today's app check, word for word,
     accepts it; the only fields starting with "signature" are the two above.
  6. Writes the feed.

It reads no other file of the repository, so it runs on its own in the signing folder. Tests in
the repository hold the pins equal to the apps' key and to keys/egm_manifest_mldsa87_public.pem.
ML-DSA-87 needs cryptography 48.0.0 or newer with its own OpenSSL 3.5 or newer; without it the
script stops and writes nothing.

Passphrases are always asked interactively, never read from arguments or the environment, to
keep them out of shell history and the process list.

It prints its own SHA-256 first, to compare with the one sent with the script.
"""
import base64
import getpass
import hashlib
import json
import sys
from pathlib import Path

SIG_ED = "signature"
SIG_ML = "signature_mldsa87"

# One label per feed, used as the ML-DSA-87 context, so a feed's signature is refused for any
# other feed. Taken from the file name, which is the name the feed is published under.
LABELS = {
    "egm-version.json": b"egm-feed:windows",
    "egm-portable-version.json": b"egm-feed:portable",
    "egmac-update.json": b"egm-feed:mac",
    "egmlinux-update.json": b"egm-feed:linux",
}

# The archive each feed points at, in `zip` and in `_checksums.file` when present, so a feed is
# never signed under a file name that is not its own.
ARCHIVES = {
    "egm-version.json": "EGMd.zip",
    "egm-portable-version.json": "EGMd-portable.zip",
    "egmac-update.json": "EGMdM.zip",
    "egmlinux-update.json": "EGMdL.zip",
}

# The public key every installed app checks feeds with: the same bytes as
# _MANIFEST_PUBLIC_KEY_PEM in app.py, mac/app.py and linux/app.py (a repository test holds them
# equal).
TRUSTED_ED25519_PEM = (
    b"-----BEGIN PUBLIC KEY-----\n"
    b"MCowBQYDK2VwAyEAFiI0KygA+dzE3dAFiL2jYFg5XDtkLHpY5WAX0GgC+xM=\n"
    b"-----END PUBLIC KEY-----\n"
)

# SHA-256 of the ML-DSA-87 public key file, keys/egm_manifest_mldsa87_public.pem in the
# repository (a repository test holds them equal). Signing refuses while it is None.
TRUSTED_MLDSA87_PEM_SHA256 = "b8403d0de30e6be5b267a0331b8e0b85a125b4cd747b7ccf6b75641186af6a8f"

NEW_PRIVATE_KEY_FILE = "egm_manifest_mldsa87_private.pem"
NEW_PUBLIC_KEY_FILE = "egm_manifest_mldsa87_public.pem"


def _stop(message: str) -> None:
    print(f"Error: {message}")
    sys.exit(1)


def _mldsa():
    """The ML-DSA module, or a stop: without it there is no second signature."""
    try:
        from cryptography.hazmat.primitives.asymmetric import mldsa
        mldsa.MLDSA87PrivateKey.generate()      # the module alone is not enough: ML-DSA-87 must work
    except Exception:
        _stop("this Python's cryptography has no ML-DSA-87 (it needs 48.0.0 or newer with its own "
              "OpenSSL 3.5 or newer); nothing written")
    return mldsa


def _canonical(data: dict, leave_out) -> bytes:
    kept = {k: v for k, v in data.items() if not leave_out(k)}
    return json.dumps(kept, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _mldsa_payload(data: dict) -> bytes:
    """What ML-DSA-87 covers: the feed without every field whose name starts with "signature"."""
    return _canonical(data, lambda k: k.startswith("signature"))


def _ed25519_payload(data: dict) -> bytes:
    """What Ed25519 covers: the feed without `signature` only (today's rule)."""
    return _canonical(data, lambda k: k == SIG_ED)


def _public_pem(key) -> bytes:
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    return key.public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)


def _mldsa_verifies(data: dict, public_key, label: bytes) -> bool:
    try:
        public_key.verify(base64.b64decode(data[SIG_ML], validate=True), _mldsa_payload(data), label)
        return True
    except Exception:
        return False


def _old_app_check(data: dict, _MANIFEST_PUBLIC_KEY_PEM: bytes) -> bool:
    """Today's _verify_manifest from app.py, word for word below the docstring (a repository test
    compares the two); the key comes in as an argument."""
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


def _load_private_key(path: Path, kind):
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    passphrase = getpass.getpass(f"Passphrase for {path.name}: ").encode()
    try:
        key = load_pem_private_key(path.read_bytes(), password=passphrase)
    except Exception as e:
        _stop(f"could not load {path.name}: {e}; nothing written")
    if not isinstance(key, kind):
        _stop(f"{path.name} is not a {kind.__name__}; nothing written")
    return key


def sign_manifest(json_path: str, ed25519_key_path: str, mldsa87_key_path: str) -> None:
    feed = Path(json_path)
    ed_path = Path(ed25519_key_path)
    ml_path = Path(mldsa87_key_path)
    label = LABELS.get(feed.name)
    if label is None:
        _stop(f"{feed.name} is not one of the four feeds ({', '.join(LABELS)}); nothing written")
    for p in (feed, ed_path, ml_path):
        if not p.is_file():
            _stop(f"not found: {p}")
    if not TRUSTED_MLDSA87_PEM_SHA256:
        _stop("the ML-DSA-87 public key is not pinned in this script yet; nothing written")
    mldsa = _mldsa()
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    data = json.loads(feed.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        _stop(f"{feed.name} is not a JSON object; nothing written")
    data.pop(SIG_ED, None)
    data.pop(SIG_ML, None)
    stray = sorted(k for k in data if k.startswith("signature"))
    if stray:
        _stop(f"{feed.name} has fields the ML-DSA-87 signature would not cover: {stray}; "
              "nothing written")
    archive = ARCHIVES[feed.name]
    named = {"zip": data.get("zip")}
    if isinstance(data.get("_checksums"), dict) and "file" in data["_checksums"]:
        named["_checksums.file"] = data["_checksums"]["file"]
    wrong = {k: v for k, v in named.items() if v != archive}
    if wrong:
        _stop(f"{feed.name} must point at {archive}, but has {wrong}; nothing written")
    content = dict(data)

    ed_key = _load_private_key(ed_path, Ed25519PrivateKey)
    if _public_pem(ed_key.public_key()) != TRUSTED_ED25519_PEM:
        _stop(f"{ed_path.name} is not the key the apps trust; nothing written to {feed.name}")
    ml_key = _load_private_key(ml_path, mldsa.MLDSA87PrivateKey)
    ml_public = ml_key.public_key()
    if hashlib.sha256(_public_pem(ml_public)).hexdigest() != TRUSTED_MLDSA87_PEM_SHA256:
        _stop(f"{ml_path.name} is not the pinned ML-DSA-87 key; nothing written to {feed.name}")

    try:
        data[SIG_ML] = base64.b64encode(ml_key.sign(_mldsa_payload(data), label)).decode("ascii")
        data[SIG_ED] = base64.b64encode(ed_key.sign(_ed25519_payload(data))).decode("ascii")
    except Exception as e:
        _stop(f"signing failed: {e}; nothing written")
    text = json.dumps(data, indent=2) + "\n"

    written = json.loads(text)
    other_labels = [v for v in LABELS.values() if v != label] + [b""]
    problems = []
    if sorted(k for k in written if k.startswith("signature")) != sorted((SIG_ED, SIG_ML)):
        problems.append("the signature fields are not exactly signature and signature_mldsa87")
    if {k: v for k, v in written.items() if k not in (SIG_ED, SIG_ML)} != content:
        problems.append("the feed's content changed while signing")
    if not _mldsa_verifies(written, ml_public, label):
        problems.append(f"ML-DSA-87 does not verify under {label.decode()}")
    if any(_mldsa_verifies(written, ml_public, other) for other in other_labels):
        problems.append("ML-DSA-87 also verifies under another label")
    if not _old_app_check(written, TRUSTED_ED25519_PEM):
        problems.append("the installed apps' check refuses it")
    if problems:
        _stop(f"{'; '.join(problems)}; nothing written to {feed.name}")

    feed.write_text(text, encoding="utf-8")
    print(f"  ✓ Signed: {feed.name} (ML-DSA-87 with {label.decode()}, then Ed25519)")


def new_mldsa87_key(folder: Path) -> None:
    """Make the ML-DSA-87 key pair once: the private key as a passphrase protected PEM (PKCS8),
    the public key as PEM. Writes nothing over an existing file, and reports success only after
    the saved files load back and sign and verify."""
    mldsa = _mldsa()
    from cryptography.hazmat.primitives.serialization import (
        BestAvailableEncryption,
        Encoding,
        PrivateFormat,
        load_pem_private_key,
        load_pem_public_key,
    )
    private_file = folder / NEW_PRIVATE_KEY_FILE
    public_file = folder / NEW_PUBLIC_KEY_FILE
    for p in (private_file, public_file):
        if p.exists():
            _stop(f"{p.name} already exists; nothing written (this never replaces a key)")
    first = getpass.getpass("New passphrase for the ML-DSA-87 key: ")
    again = getpass.getpass("The same passphrase again: ")
    if first != again:
        _stop("the two passphrases differ; nothing written")
    if not first:
        _stop("an empty passphrase is not allowed; nothing written")
    passphrase = first.encode()

    key = mldsa.MLDSA87PrivateKey.generate()
    private_pem = key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8,
                                    BestAvailableEncryption(passphrase))
    public_pem = _public_pem(key.public_key())
    made = []
    try:
        for path, content in ((private_file, private_pem), (public_file, public_pem)):
            with open(path, "xb") as f:
                made.append(path)               # made now, so a failed write below removes it too
                f.write(content)
        loaded = load_pem_private_key(private_file.read_bytes(), password=passphrase)
        if not isinstance(loaded, mldsa.MLDSA87PrivateKey):
            raise ValueError("the saved private key is not ML-DSA-87")
        if _public_pem(loaded.public_key()) != public_file.read_bytes():
            raise ValueError("the saved files are not one key pair")
        message, context = b"egm-feed self test", b"egm-feed:selftest"
        load_pem_public_key(public_file.read_bytes()).verify(loaded.sign(message, context),
                                                             message, context)
        try:
            load_pem_private_key(private_file.read_bytes(), password=passphrase + b"x")
        except Exception:
            pass
        else:
            raise ValueError("the saved private key loads with a wrong passphrase")
    except Exception as e:
        for path in made:
            path.unlink(missing_ok=True)
        _stop(f"the new key failed its check ({e}); both files removed")

    print(f"  ✓ Made {private_file.name} and {public_file.name}")
    print(f"    SHA-256 of {public_file.name}: {hashlib.sha256(public_pem).hexdigest()}")
    print(f"    Back up {private_file.name} where the Ed25519 key is backed up.")
    print(f"    Send {public_file.name} (public) for the repository; never the private file.")


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")   # a console that cannot show ✓ must not fail a good run
    # Compare this with the SHA-256 sent with the script. It is a check against running an old
    # copy, not proof against tampering: a changed script can print any hash.
    print(f"sign-manifest.py SHA-256: {hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}")
    args = sys.argv[1:]
    if args == ["--new-mldsa87-key"]:
        new_mldsa87_key(Path.cwd())
    elif len(args) == 3 and not any(a.startswith("-") for a in args):
        sign_manifest(*args)
    else:
        print("Usage: python3 sign-manifest.py <feed>.json <ed25519 key>.pem <ml-dsa-87 key>.pem")
        print("       python3 sign-manifest.py --new-mldsa87-key")
        sys.exit(1)
