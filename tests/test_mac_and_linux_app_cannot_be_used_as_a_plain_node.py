"""The Mac and Linux builds set the same four Electron fuses as the Windows installer.

With Electron's defaults, ELECTRON_RUN_AS_NODE=1, NODE_OPTIONS or --inspect run any script under the app's
name; the app uses none of them. On the Mac the system ties the app's permissions to that name, and
electron-builder sets the fuses before it signs. On Linux build/after-pack.js sets them itself: it puts the
wrapper in the executable's place, where electron-builder would look for them afterwards.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import read_source

ROOT = Path(__file__).resolve().parent.parent
AFTER_PACK = ROOT / "linux" / "electron" / "build" / "after-pack.js"
WANTED = {"runAsNode": False, "enableNodeOptionsEnvironmentVariable": False,
          "enableNodeCliInspectArguments": False, "onlyLoadAppFromAsar": True}


def _build(shell):
    return json.loads(read_source(f"{shell}/electron/package.json"))["build"]


def test_the_mac_app_has_the_four_fuses():
    assert _build("mac")["electronFuses"] == WANTED


def test_the_three_shells_agree():
    windows = json.loads(read_source("windows/installer/builder-config.json"))["electronFuses"]
    assert windows == WANTED


def test_linux_leaves_them_to_the_hook():
    """Set in package.json as well, they stop the Linux build: electron-builder finds the wrapper."""
    build = _build("linux")
    assert "electronFuses" not in build
    assert build["afterPack"] == "build/after-pack.js"
    lock = json.loads(read_source("linux/electron/package-lock.json"))["packages"]
    assert "node_modules/@electron/fuses" in lock, "after-pack.js requires it"


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_the_hook_sets_them_in_the_real_binary_before_it_becomes_the_wrapper(tmp_path):
    """The real hook, with a stand-in for @electron/fuses that writes down the file it was given."""
    shutil.copy(AFTER_PACK, tmp_path / "after-pack.js")
    fuses = tmp_path / "node_modules" / "@electron" / "fuses"
    fuses.mkdir(parents=True)
    (fuses / "index.js").write_text("""
const fs = require('fs');
exports.FuseVersion = { V1: '1' };
exports.FuseV1Options = { RunAsNode: 'runAsNode', EnableNodeOptionsEnvironmentVariable: 'enableNodeOptionsEnvironmentVariable',
  EnableNodeCliInspectArguments: 'enableNodeCliInspectArguments', OnlyLoadAppFromAsar: 'onlyLoadAppFromAsar' };
exports.flipFuses = async (file, config) => {
  await new Promise((done) => setTimeout(done, 50));
  fs.writeFileSync(process.env.SEEN, JSON.stringify({ content: fs.readFileSync(file, 'utf8'), config }));
};
""")
    out = tmp_path / "linux-unpacked"
    out.mkdir()
    (out / "egm-downloader").write_text("the real binary")
    seen = tmp_path / "seen.json"
    script = ("require(process.argv[1]).default({ electronPlatformName: 'linux', appOutDir: process.argv[2], "
              "packager: { executableName: 'egm-downloader' } }).catch((e) => { console.error(e); process.exit(1); });")
    r = subprocess.run(["node", "-e", script, str(tmp_path / "after-pack.js"), str(out)], capture_output=True,
                       text=True, timeout=30, env={"PATH": str(Path(shutil.which("node")).parent), "SEEN": str(seen)})
    assert r.returncode == 0, r.stderr
    got = json.loads(seen.read_text())
    assert got["content"] == "the real binary"
    assert got["config"].pop("version") == "1"
    assert got["config"] == WANTED
    assert (out / "egm-downloader-bin").read_text() == "the real binary"
    assert (out / "egm-downloader").read_text().startswith("#!/bin/sh")


def test_no_shell_needs_what_the_fuses_turn_off():
    for shell in ("mac", "linux"):
        for name in ("main.js", "preload.js"):
            source = read_source(f"{shell}/electron/{name}")
            for used in ("ELECTRON_RUN_AS_NODE", "NODE_OPTIONS", "--inspect", "utilityProcess", ".fork("):
                assert used not in source, f"{shell}/electron/{name}: {used}"
