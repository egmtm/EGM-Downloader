"""The Mac disk image background: six colour pairs in mac/dmg-backgrounds/, one picked by the build
number (build mod 6) in mac/BUILD.sh and passed to electron-builder, which takes the @2x file next to
it for Retina screens. Kept out of static/, which the Mac and Linux apps copy in whole."""
import json
import re
import shutil
import struct
import subprocess
import zlib
from pathlib import Path

import pytest

from conftest import ROOT, read_source

ROOT = Path(ROOT)
FOLDER = ROOT / "mac" / "dmg-backgrounds"
NAME = re.compile(r"^dmg-background-([0-5])-([a-z]+)(@2x)?\.png$")


def _png(path):
    b = path.read_bytes()
    assert b[:8] == b"\x89PNG\r\n\x1a\n", path.name
    i, chunks = 8, []
    while i < len(b):
        n, = struct.unpack(">I", b[i:i + 4])
        kind, data = b[i + 4:i + 8], b[i + 8:i + 8 + n]
        assert struct.unpack(">I", b[i + 8 + n:i + 12 + n])[0] == zlib.crc32(kind + data) & 0xFFFFFFFF, path.name
        chunks.append(kind.decode())
        i += 12 + n
    width, height, depth, colour = struct.unpack(">IIBB", b[16:26])
    return width, height, depth, colour, list(dict.fromkeys(chunks))


def _pick_block():
    sh = read_source("mac/BUILD.sh")
    m = re.search(r"^DMG_BG_INDEX=.*?^DMG_BG_NAME=[^\n]*\n", sh, re.S | re.M)
    assert m, "the background pick in mac/BUILD.sh"
    return m.group(0)


def _pick(mac_dir, build):
    script = f'MAC_DIR="{mac_dir}"\nBUILD_NUM={build}\n' + _pick_block() + 'echo "$DMG_BG_NAME"\n'
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True)


def test_six_pairs_one_per_index_at_the_window_size_with_nothing_but_the_picture():
    files = sorted(p.name for p in FOLDER.iterdir())
    assert all(NAME.match(f) for f in files), files
    plain = [f for f in files if "@2x" not in f]
    assert sorted(NAME.match(f).group(1) for f in plain) == list("012345")
    for f in plain:
        assert f.replace(".png", "@2x.png") in files
        assert _png(FOLDER / f) == (540, 380, 8, 2, ["IHDR", "IDAT", "IEND"])
        assert _png(FOLDER / f.replace(".png", "@2x.png")) == (1080, 760, 8, 2, ["IHDR", "IDAT", "IEND"])
    assert len(files) == 12


def test_no_background_in_static_which_the_mac_and_linux_apps_copy_in_whole():
    assert not list((ROOT / "static").glob("dmg-background*"))


def test_the_window_matches_the_pictures_and_the_default_points_at_a_pair():
    dmg = json.loads(read_source("mac/electron/package.json"))["build"]["dmg"]
    assert dmg["window"] == {"width": 540, "height": 380}
    assert (ROOT / "mac" / "electron" / dmg["background"]).resolve().parent == FOLDER.resolve()
    assert (ROOT / "mac" / "electron" / dmg["background"]).is_file()


def test_the_build_passes_the_picked_background_to_electron_builder():
    sh = read_source("mac/BUILD.sh")
    assert 'npm run build --quiet -- -c.dmg.background="../dmg-backgrounds/$DMG_BG_NAME"' in sh
    assert sh.index("DMG_BG_NAME=") < sh.index("npm run build")


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize("build", range(180, 192))
def test_the_build_number_mod_6_picks_its_pair(build):
    r = _pick(ROOT / "mac", build)
    assert r.returncode == 0, r.stdout + r.stderr
    name = r.stdout.strip().splitlines()[-1]
    assert NAME.match(name).group(1) == str(build % 6) and "@2x" not in name


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_a_missing_retina_file_stops_the_build(tmp_path):
    folder = tmp_path / "dmg-backgrounds"
    folder.mkdir()
    shutil.copy(FOLDER / "dmg-background-3-forest.png", folder)
    r = _pick(tmp_path, 183)
    assert r.returncode == 1 and "needs exactly one dmg-background-3-*.png with its @2x file" in r.stdout


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_a_second_picture_for_the_same_index_stops_the_build(tmp_path):
    """One whole pair for the index is picked; a second pair for that index stops the build, so it never
    depends on which of the two the shell lists last."""
    folder = tmp_path / "dmg-backgrounds"
    folder.mkdir()
    for suffix in (".png", "@2x.png"):
        shutil.copy(FOLDER / f"dmg-background-3-forest{suffix}", folder)
    r = _pick(tmp_path, 183)
    assert r.returncode == 0 and r.stdout.strip().splitlines()[-1] == "dmg-background-3-forest.png", r.stdout + r.stderr
    for suffix in (".png", "@2x.png"):
        shutil.copy(FOLDER / f"dmg-background-3-forest{suffix}", folder / f"dmg-background-3-moss{suffix}")
    r = _pick(tmp_path, 183)
    assert r.returncode == 1 and "needs exactly one dmg-background-3-*.png with its @2x file" in r.stdout
