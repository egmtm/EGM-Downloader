"""logs/security.log stays after Clear History, so its lines about a preview picture name no host.

The three refusals of _fetch_thumbnail and its redirects are driven in each backend, with the lookup of
the host replaced: no network."""
import importlib.util
import types
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from conftest import ROOT

HOST = "pictures.site.example"
UA = "Mozilla/5.0"


@pytest.fixture(params=("app.py", "mac/app.py", "linux/app.py"))
def backend(request, tmp_path_factory, monkeypatch):
    if request.param == "app.py":
        mod = request.getfixturevalue("app_module")
    else:
        home = str(tmp_path_factory.mktemp("home"))
        for var in ("HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME"):
            monkeypatch.setenv(var, home)
        spec = importlib.util.spec_from_file_location("egm_log_host_" + request.param.split("/")[0], Path(ROOT) / request.param)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    lines = []
    monkeypatch.setattr(mod, "_sec_event", lines.append)
    return mod, lines


def _one_line(lines, words):
    assert len(lines) == 1 and words in lines[0], lines
    assert "example" not in lines[0] and "secret" not in lines[0], lines[0]


def test_a_host_that_is_not_found(backend, monkeypatch):
    mod, lines = backend
    monkeypatch.setattr(mod, "_is_internal_host", lambda host: True)
    assert mod._fetch_thumbnail(f"https://{HOST}/secret.jpg", UA) == b""
    _one_line(lines, "internal/unresolvable host")


def test_a_redirect_before_it_is_followed(backend):
    mod, lines = backend
    with pytest.raises(urllib.error.HTTPError):
        mod._ThumbRedirects().redirect_request(urllib.request.Request(f"https://{HOST}/"), None, 302, "Found", {}, f"http://{HOST}/secret.jpg")
    _one_line(lines, "not HTTPS or internal host")


def test_the_host_the_answer_came_from(backend, monkeypatch):
    mod, lines = backend
    monkeypatch.setattr(mod, "_is_internal_host", lambda host: host == "inside." + HOST)
    answer = types.SimpleNamespace(url=f"https://inside.{HOST}/secret.jpg", close=lambda: None, read=lambda *a: b"")
    monkeypatch.setattr(mod.urllib.request, "build_opener", lambda *a: types.SimpleNamespace(open=lambda *a, **k: answer))
    assert mod._fetch_thumbnail(f"https://{HOST}/secret.jpg", UA) == b""
    _one_line(lines, "Thumbnail redirect rejected")
