"""Circles: what the Tab key reaches is not left behind the dock.

The dock floats over the bottom of the window. The browser scrolls a focused button only just into the
window, which is behind the dock, so the page tells it to stop above it. Seen in Chromium, 700x560 with
six videos: every stop of the Tab key is clear of the dock; here: the rule, and that it is high enough."""
import re

from conftest import read_source

ICON, LABEL = 20, 15   # px: the icon, and one line of the label under it


def _px(pattern, source):
    found = re.findall(pattern, source)
    assert len(found) == 1, (pattern, found)
    return int(found[0])


def test_the_page_scrolls_a_focused_button_clear_of_the_dock():
    page = re.sub(r"/\*.*?\*/", "", read_source("templates/index_styles.html"), flags=re.S)
    circles = read_source("templates/face_circles_styles.html")
    room = _px(r"html:has\(> \.face-circles\) \{ scroll-padding-bottom: (\d+)px; \}", page)
    edge = _px(r"body\.face-circles \.header-nav\{position:fixed!important;bottom:(\d+)px", circles)
    frame = 2 * _px(r"body\.face-circles #nav-buttons\{[^}]*padding:(\d+)px;", circles) + 2
    button = sum(map(int, re.search(r"body\.face-circles \.nav-btn\{[^}]*gap:(\d+)px;[^}]*padding:(\d+)px 12px (\d+)px", circles).groups())) + ICON + LABEL
    assert room >= edge + frame + button
