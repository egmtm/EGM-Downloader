"""Subscriptions takes YouTube channels and playlists only.

The Subscriptions window makes each video's link from its id as a YouTube one, so a channel of another
site was listed and its downloads failed, or fetched whatever YouTube video had that id. /api/subscriptions/add
now refuses another site, on all three backends, by the host itself. The page repeats the rule for channels
saved before (tests/frontend/subs_youtube_only.test.mjs); the last test here keeps the two rules equal.
"""
import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
KEY = "subscriptions.error.youtube_only"

YOUTUBE = [
    "https://www.youtube.com/@channel", "https://youtube.com/channel/UC123", "http://www.youtube.com/c/name/videos",
    "https://m.youtube.com/@channel", "https://music.youtube.com/playlist?list=PL1", "https://WWW.YouTube.com/@Channel",
    "https://www.youtube.com:443/playlist?list=PL1", "https://youtu.be/abc?list=PL1",
    "https://www.youtubekids.com/channel/UC123", "https://youtubekids.com/watch?v=abc&list=PL1",
]
OTHER = [
    "https://vimeo.com/channels/staffpicks", "https://example.com/@channel",
    "https://youtube.com.example.com/@channel", "https://notyoutube.com/@channel", "https://my-youtube.com/@channel",
    "https://notyoutubekids.com/channel/UC123", "https://youtubekids.com.example.com/channel/UC123", "https://youtubekid.com/channel/UC123",
    "https://example.com/youtube.com/@channel", "https://example.com/?u=https://www.youtube.com/@channel",
    "https://example.com/#youtube.com", "https://www.youtube.com@example.com/@channel",
    "https://www.youtube.com\\@example.com/", "https://example.com\\.youtube.com/", "https://example.com\\@www.youtube.com/",
    "https://youtube.co/@channel", "https://youtubeXcom/@channel", "https://xyoutu.be/abc", "https://a.youtu.be/abc",
    "https://[::1", "https://",
]


@pytest.fixture(scope="module", params=["app.py", "linux/app.py", "mac/app.py"])
def backend(request, tmp_path_factory):
    if request.param == "app.py":
        return request.getfixturevalue("app_module")
    home = str(tmp_path_factory.mktemp("home"))
    mp = pytest.MonkeyPatch()
    for var in ("HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME"):
        mp.setenv(var, home)
    try:
        spec = importlib.util.spec_from_file_location("egm_youtube_only_" + request.param.split("/")[0], ROOT / request.param)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        mp.undo()
    return mod


@pytest.fixture
def add(backend, tmp_path, monkeypatch):
    monkeypatch.setattr(backend, "SUBS_FILE", tmp_path / "egm_subscriptions.json")
    monkeypatch.setattr(backend, "_subs_cache", None)
    client = backend.app.test_client()
    return lambda url: client.post("/api/subscriptions/add", json={"url": url}, headers={"X-EGM-Token": backend._API_TOKEN})


def test_youtube_links_are_added(backend, add):
    for url in YOUTUBE:
        r = add(url)
        assert r.status_code == 200, (url, r.get_json())
    assert [s["url"] for s in backend._load_subscriptions()] == YOUTUBE


@pytest.mark.parametrize("url", OTHER)
def test_another_site_is_refused_with_the_message_and_nothing_is_saved(backend, add, url):
    r = add(url)
    assert r.status_code == 400
    en = json.loads((ROOT / "languages/en.json").read_text(encoding="utf-8"))["strings"]
    assert r.get_json() == {"error": en[KEY], "error_key": KEY}
    assert backend._load_subscriptions() == []


def test_the_page_and_the_backend_use_the_same_host_rule(backend):
    page = (ROOT / "templates/subscriptions.html").read_text(encoding="utf-8")
    rule = re.search(r"return /\^\(\?:(.+)\)\$/\.test\(new URL\(url\)\.hostname\)", page).group(1)
    assert rule == backend._YOUTUBE_HOST_RE.pattern
