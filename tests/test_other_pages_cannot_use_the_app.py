"""What a page in a normal browser can do with the running app.

The backend listens on 127.0.0.1:8899, and a browser on the same computer can reach it. No page may show
the app in a frame of its own: every answer says X-Frame-Options: DENY. Seen in Chrome 158 and Firefox
162 on Linux: without it a page on the same computer shows the whole app, and a website does after the
browser's question was allowed."""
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


def test_the_app_frames_nothing_itself():
    """If a window ever shows one of the app's pages in a frame, DENY would empty it."""
    for p in sorted(Path(ROOT, "templates").rglob("*.html")):
        assert "<iframe" not in p.read_text(encoding="utf-8").lower(), p.name
