"""Clear History also empties the window's cache.

The cache keeps the addresses of the preview pictures and the answer of /api/history, on disk until the
next start. Each shell listens for the app's own answer to Clear History (any window can ask for it)
and clears the cache then. The real listener is run in Node here. What is left on disk was looked at in
the packaged Linux app.

Each start makes the same call, before the page loads: the names of the hosts the window has connected
to are in the profile too, and clearCache leaves them."""
import json
import subprocess

import pytest

from conftest import read_source
from test_window_requests_cover_every_window import _balanced_call

MAIN_JS = ("windows/electron/main.js", "mac/electron/main.js", "linux/electron/main.js")
HOOK = "session.defaultSession.webRequest.onResponseStarted"
APP = "http://127.0.0.1:8899"


@pytest.mark.parametrize("rel", MAIN_JS)
def test_the_cache_goes_when_the_history_was_cleared_and_only_then(rel):
    src = read_source(rel)
    assert src.count(HOOK) == 1, "Electron keeps one listener: a second one would replace this"
    script = (f"const APP_URL = {json.dumps(APP)};\nconst cleared = [];\nlet filter = null, hook = null;\n"
              "const session = { defaultSession: {\n"
              "  webRequest: { onResponseStarted: (a, b) => { filter = a; hook = b; } },\n"
              "  clearData: (o) => { cleared.push(o); return Promise.reject(new Error('busy')); } } };\n"
              f"{_balanced_call(src, HOOK)};\nconst counts = [];\n"
              "for (const statusCode of [403, 500, 200]) { hook({ url: filter.urls[0], statusCode }); counts.push(cleared.length); }\n"
              "console.log(JSON.stringify({ filter, counts, cleared }));")
    r = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=20)
    assert r.returncode == 0, r.stderr[-1500:]       # a clearing that fails is not an unhandled rejection
    assert json.loads(r.stdout) == {"filter": {"urls": [APP + "/api/history/clear"]}, "counts": [0, 0, 1],
                                    "cleared": [{"dataTypes": ["cache"]}]}


@pytest.mark.parametrize("rel", ("app.py", "mac/app.py", "linux/app.py"))
def test_the_address_is_the_one_clear_history_uses(rel):
    assert '@app.route("/api/history/clear", methods=["POST"])' in read_source(rel)


@pytest.mark.parametrize("rel", MAIN_JS)
def test_each_start_forgets_the_hosts_the_window_connected_to(rel):
    src = read_source(rel)
    call = "try { await mainWindow.webContents.session.clearData({ dataTypes: ['cache'] }); } catch {}"
    assert src.count(call) == 1
    assert f"\n    {call}\n" in src, "a line of its own, not in a comment"
    assert 0 < src.index("await waitForFlask();") < src.index(call) < src.index("mainWindow.loadURL(APP_URL);")
