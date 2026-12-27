"""What a page in a normal browser can do with the running app.

The backend listens on 127.0.0.1:8899, and a browser on the same computer can reach it. No page may show
the app in a frame of its own: every answer says X-Frame-Options: DENY. Seen in Chrome 158 and Firefox
162 on Linux: without it a page on the same computer shows the whole app, and a website does after the
browser's question was allowed.

/api/show-window (Windows) takes no token, since the launcher has none. It takes JSON only, which a page
of another site cannot send: a form has three types to choose from, none of them JSON, and for a script
the browser first asks the app (OPTIONS), which never agrees."""
import importlib.util
from pathlib import Path

import pytest

from conftest import ROOT

APP_FILES = ("app.py", "mac/app.py", "linux/app.py")
PAGES = ("/", "/history-page", "/subscriptions-page", "/console-page", "/themes-page")


def _load(path, tmp_path_factory):
    home = str(tmp_path_factory.mktemp("home"))
    mp = pytest.MonkeyPatch()
    for var in ("HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME"):
        mp.setenv(var, home)
    try:
        spec = importlib.util.spec_from_file_location("egm_other_pages_" + path.split("/")[0], Path(ROOT) / path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        mp.undo()
    mod.app.template_folder = str(Path(ROOT) / "templates")   # the packaged Mac and Linux apps carry the root templates
    return mod


@pytest.fixture(scope="module", params=APP_FILES)
def backend_module(request, tmp_path_factory):
    if request.param == "app.py":
        return request.getfixturevalue("app_module")
    return _load(request.param, tmp_path_factory)


@pytest.mark.parametrize("path", PAGES)
def test_no_page_can_be_framed(backend_module, path):
    r = backend_module.app.test_client().get(path)
    assert r.status_code == 200, path
    assert r.headers.getlist("X-Frame-Options") == ["DENY"], path


def test_answers_and_errors_say_it_too(backend_module):
    c = backend_module.app.test_client()
    for r in (c.get("/api/logs", headers={"X-EGM-Token": backend_module._API_TOKEN}), c.get("/api/logs"), c.get("/no-such-page")):
        assert r.headers.getlist("X-Frame-Options") == ["DENY"], r.status_code


def _window_asked_for(mod):
    asked = mod._show_window_flag.is_set()
    mod._show_window_flag.clear()
    return asked


@pytest.mark.parametrize("kind", ["application/x-www-form-urlencoded", "multipart/form-data; boundary=x", "text/plain",
                                  "text/plain;application/json", None])
def test_a_web_page_cannot_bring_the_window_to_the_front(app_module, kind):
    app_module._show_window_flag.clear()
    r = app_module.app.test_client().post("/api/show-window", data=b"{}", content_type=kind)
    assert r.status_code == 415, kind
    assert not _window_asked_for(app_module), kind


def test_a_browser_that_asks_first_is_not_told_yes(app_module):
    """A script of another page that sends JSON: the browser's OPTIONS gets no leave."""
    r = app_module.app.test_client().open("/api/show-window", method="OPTIONS", headers={
        "Origin": "https://site.example", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"})
    assert not [h for h in r.headers.keys() if h.lower().startswith("access-control-allow")]
    assert not _window_asked_for(app_module)


def test_the_launchers_own_request_still_does(app_module, monkeypatch):
    """The request windows/launch.py really makes, handed to the backend as it is."""
    spec = importlib.util.spec_from_file_location("egm_launch_show_window", Path(ROOT) / "windows" / "launch.py")
    launch = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launch)
    app_module._show_window_flag.clear()

    class Answer:
        def __init__(self, status):
            self.status = status

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def urlopen(req, timeout=None):
        assert req.full_url == "http://127.0.0.1:8899/api/show-window"
        r = app_module.app.test_client().open("/api/show-window", method=req.get_method(), data=req.data, headers=dict(req.header_items()))
        return Answer(r.status_code)

    monkeypatch.setattr(launch.socket, "create_connection", lambda *a, **k: type("C", (), {"close": lambda self: None})())
    monkeypatch.setattr(launch.urllib.request, "urlopen", urlopen)
    assert launch._signal_running_instance() is True
    assert _window_asked_for(app_module)


def test_the_app_frames_nothing_itself():
    """If a window ever shows one of the app's pages in a frame, DENY would empty it."""
    for p in sorted(Path(ROOT, "templates").rglob("*.html")):
        assert "<iframe" not in p.read_text(encoding="utf-8").lower(), p.name
