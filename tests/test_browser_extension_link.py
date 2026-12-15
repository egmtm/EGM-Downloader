"""The browser extension's links (egmdownloader://, 1.6): what registers the link type and what keeps it
narrow. The link handling itself lives in each main.js ("Browser extension links") and is run in
tests/frontend/browser_link.test.mjs; these tests hold the parts around it in place."""
import json
import re
from pathlib import Path

import pytest

from conftest import PLATFORM_APP_FILES, ROOT, read_source

ROOT = Path(ROOT)
MAIN_JS = ("windows/electron/main.js", "mac/electron/main.js", "linux/electron/main.js")
PRELOADS = ("windows/electron/preload.js", "mac/electron/preload.js", "linux/electron/preload.js")
KEY = "Software\\Classes\\egmdownloader"


def _nsis_section(name):
    nsi = read_source("windows/setup.nsi")
    m = re.search(r'^Section "' + re.escape(name) + r'"[^\n]*\n(.*?)^SectionEnd', nsi, re.S | re.M)
    assert m, name
    return m.group(1)


def test_the_installer_registers_the_link_type_for_this_user_with_the_link_after_two_dashes():
    sec = _nsis_section("Install")
    assert f'WriteRegStr HKCU "{KEY}" "" "URL:EGM Downloader"' in sec
    assert f'WriteRegStr HKCU "{KEY}" "URL Protocol" ""' in sec
    assert f'WriteRegStr HKCU "{KEY}\\DefaultIcon" "" "$INSTDIR\\resources\\app\\static\\icon.ico"' in sec
    assert f'WriteRegStr HKCU "{KEY}\\shell\\open\\command" "" \'"$INSTDIR\\EGM Downloader.exe" -- "%1"\'' in sec
    # HKCU only: nothing for all users, and nowhere else
    assert "HKLM" not in "\n".join(l for l in read_source("windows/setup.nsi").splitlines() if "egmdownloader" in l)


def test_the_uninstaller_removes_the_whole_key():
    assert f'DeleteRegKey HKCU "{KEY}"' in _nsis_section("Uninstall")


def test_the_mac_app_declares_the_link_type_and_nothing_else_does():
    build = json.loads((ROOT / "mac" / "electron" / "package.json").read_text(encoding="utf-8"))["build"]
    assert build["mac"]["protocols"] == [{"name": "EGM Downloader", "schemes": ["egmdownloader"]}]
    assert "protocols" not in build
    win = json.loads((ROOT / "windows" / "installer" / "builder-config.json").read_text(encoding="utf-8"))
    assert "egmdownloader" not in json.dumps(win), "the Windows registration is the installer's, not electron-builder's"


@pytest.mark.parametrize("rel", MAIN_JS)
def test_the_app_never_makes_itself_the_handler(rel):
    """Only the installer, the .deb, the .rpm and the Mac Info.plist register the link type, so the
    portable and the AppImage never do, and a run from source never takes it over."""
    assert "setAsDefaultProtocolClient" not in read_source(rel)


@pytest.mark.parametrize("rel", MAIN_JS)
def test_the_code_lives_in_its_own_file_and_two_gated_handlers_only(rel):
    src = read_source(rel)
    assert "const LINK_CODE_FILE    = 'browser-link-code';" in src
    assert "app.getPath('userData')" in src[src.index("function linkCodePath()"):][:120]
    assert re.findall(r"ipcMain\.(?:handle|on)\('link-[a-z-]+'", src) == [
        "ipcMain.handle('link-code-get'", "ipcMain.handle('link-code-new'"]
    for ch in ("link-code-get", "link-code-new"):
        body = src[src.index(f"ipcMain.handle('{ch}'"):][:160]
        assert "if (!isTrustedSender(event)" in body, ch


@pytest.mark.parametrize("rel", PRELOADS)
def test_the_preload_exposes_the_five_link_calls_and_no_way_to_set_a_code(rel):
    src = read_source(rel)
    for name in ("onLinkArrived", "onLinkNotice", "onLinkAddedInBackground", "linkCodeGet", "linkCodeNew"):
        assert re.search(rf"\b{name}:", src), name
    assert "invoke('link-code-get')" in src and "invoke('link-code-new')" in src
    assert not re.search(r"invoke\('link-code-(?!get'|new')", src)


def test_the_code_never_goes_into_the_settings_or_the_page_storage():
    """Export takes /api/settings and the egm- and egm_ localStorage keys, so the code is kept out of
    both: the page only shows it, in a password field, and never stores it."""
    js = read_source("templates/js/_settings.html")
    dialog = js[js.index("// ── Advanced > Browser extension"):]
    dialog = dialog[:dialog.index("})();") + 5]
    assert "localStorage" not in dialog and "sessionStorage" not in dialog and "fetch(" not in dialog
    for rel in PLATFORM_APP_FILES:
        src = read_source(rel)
        assert "link-code" not in src and "browser-link-code" not in src and "egmdownloader://" not in src, rel


@pytest.mark.parametrize("rel", PLATFORM_APP_FILES)
def test_no_new_route_and_the_token_exemption_is_unchanged(rel):
    """Links go from the shell to the page over IPC. The backend gets no route for them, and the one
    route without the token stays the launcher's."""
    src = read_source(rel)
    assert '_TOKEN_EXEMPT        = {"/api/show-window"}' in src
    routes = re.findall(r'@app\.route\("([^"]+)"', src)
    assert not [r for r in routes if re.search(r"link|extension|pair", r)], routes


def _shipped_lists():
    """Every place that says what goes into a package."""
    texts = {}
    for rel in ("windows/installer/builder-config.json", "windows/installer/build-folder.sh",
                "windows/installer/stage_package.py", "windows/installer/folder_manifest.py",
                "windows/BUILD.sh", "mac/BUILD.sh", "linux/BUILD.sh",
                "mac/electron/package.json", "linux/electron/package.json", "windows/electron/package.json"):
        p = ROOT / rel
        if p.is_file():
            texts[rel] = p.read_text(encoding="utf-8")
    return texts


def test_packaging_never_takes_the_extension_folder():
    """The extension has its own folder (browser-extension/) and its own version, and goes to the
    browser stores, never into the app."""
    texts = _shipped_lists()
    assert len(texts) >= 8, sorted(texts)
    for rel, text in texts.items():
        assert "browser-extension" not in text and "browser_extension" not in text, rel


@pytest.mark.parametrize("rel", MAIN_JS)
def test_a_second_start_with_a_link_does_not_also_run_the_normal_restore(rel):
    src = read_source(rel)
    i = src.index("app.on('second-instance', (_event, argv) => {")
    assert "if (linkFromArgs(argv) !== 'none') return;" in src[i:i + 220]


@pytest.mark.parametrize("rel", MAIN_JS)
def test_no_restart_carries_a_link(rel):
    """app.relaunch reuses the current command line unless it is given args, and a start by a link
    would then be one again. Every relaunch passes the arguments through the filter that drops links."""
    src = read_source(rel)
    for call in re.findall(r"app\.relaunch\([^)]*\)", src):
        assert "args: linkFreeArgs(process.argv)" in call, call


@pytest.mark.parametrize("rel", MAIN_JS)
def test_the_shells_build_no_link_with_the_code_in_it(rel):
    """Since v=2 the code only keys the signature; nothing in the shells writes a code= parameter."""
    assert "code=" not in read_source(rel)


def test_only_windows_and_linux_quit_on_a_failing_link_at_a_cold_start():
    assert "\nconst LINK_COLD_QUIT = true;\n" in read_source("windows/electron/main.js")
    assert "\nconst LINK_COLD_QUIT = true;\n" in read_source("linux/electron/main.js")
    assert "\nconst LINK_COLD_QUIT = false;\n" in read_source("mac/electron/main.js")
    for rel in MAIN_JS:
        src = read_source(rel)
        i = src.index("if (linkFromArgs(process.argv) === 'refused' && LINK_COLD_QUIT && !LINK_UNSUPPORTED) {")
        assert src[i:i + 200].split("{", 1)[1].split("}", 1)[0].split() == [
            "app.releaseSingleInstanceLock();", "app.quit();", "process.exit(0);"], rel
