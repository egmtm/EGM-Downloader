"""A preview picture's host leaves no cookie in the window's profile.

The window loads previews straight from the site's picture host (img-src keeps https:). Electron kept a
cookie such a host set, also through Clear History and a restart, and sent it back with every later
preview, while SECURITY.md says these requests carry no cookies. Each shell now drops Set-Cookie from
every answer, and clears what an earlier version kept before the page loads. The real hook is run in
Node here. That Electron itself then keeps and sends none was seen in the packaged Linux app."""
import json
import re
import subprocess

import pytest

from conftest import read_source
from test_window_requests_cover_every_window import _balanced_call

MAIN_JS = ("windows/electron/main.js", "mac/electron/main.js", "linux/electron/main.js")
HOOK = "session.defaultSession.webRequest.onHeadersReceived"


def _answers(rel, headers):
    """What the shell's own hook passes on for an answer with these headers."""
    src = read_source(rel)
    assert src.count(HOOK) == 1, "Electron keeps one listener: a second one would replace this"
    script = ("let hook = null;\nconst session = { defaultSession: { webRequest: { onHeadersReceived: (f) => { hook = f; } } } };\n"
              f"{_balanced_call(src, HOOK)};\nconst answers = [];\n"
              f"hook({{ url: 'https://pictures.example/a.jpg', responseHeaders: {json.dumps(headers)} }}, (a) => answers.push(a));\n"
              "console.log(JSON.stringify(answers));")
    r = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=20)
    assert r.returncode == 0, r.stderr[-1500:]
    return json.loads(r.stdout)


@pytest.mark.parametrize("name", ["Set-Cookie", "set-cookie", "SET-COOKIE"])
@pytest.mark.parametrize("rel", MAIN_JS)
def test_no_answer_can_set_a_cookie(rel, name):
    answers = _answers(rel, {name: ["visitor=1; Secure", "again=2"], "Content-Type": ["image/jpeg"]})
    assert len(answers) == 1
    headers = answers[0]["responseHeaders"]
    assert not [h for h in headers if h.lower() == "set-cookie"], headers
    assert headers["Content-Type"] == ["image/jpeg"], "the rest of the answer goes through"
    assert "Content-Security-Policy" in headers


@pytest.mark.parametrize("rel", MAIN_JS)
def test_cookies_kept_by_an_earlier_version_go_before_the_page_loads(rel):
    src = read_source(rel)
    clear = "await mainWindow.webContents.session.clearStorageData({ storages: ['cookies'] });"
    assert src.count(clear) == 1
    assert 0 < src.index("await waitForFlask();") < src.index(clear) < src.index("mainWindow.loadURL(APP_URL);")


@pytest.mark.parametrize("rel", ("app.py", "mac/app.py", "linux/app.py"))
def test_the_app_itself_uses_no_cookie(rel):
    """If it ever does, dropping them all would break it."""
    assert not re.search(r"set_cookie|flask_session|from flask import[^\n]*\bsession\b", read_source(rel))
