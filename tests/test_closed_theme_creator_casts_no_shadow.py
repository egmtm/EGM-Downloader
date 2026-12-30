"""The closed Theme Creator panel casts no shadow into the window.

Closed, the panel waits right outside the window, on the right, or on the left in Arabic. A shadow it
kept there reached 44 px back in, a dark band along the edge that light themes showed clearly. So only
the open panel has one, on the side that faces the page. Seen in Chromium, both directions: the window
with the panel closed equals the window without the panel; here: the rules."""
import re

from conftest import read_source


def _rules():
    css = re.sub(r"/\*.*?\*/", "", read_source("templates/index_styles.html"), flags=re.S)
    return [(sel.strip(), body) for sels, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)
            for sel in sels.split(",") if sel.strip().endswith("#creator-panel")]


def test_only_the_open_panel_has_a_shadow_on_the_side_of_the_page():
    shadows = {sel: re.search(r"box-shadow:\s*([^;]+)", body).group(1).strip()
               for sel, body in _rules() if "box-shadow:" in body}
    assert shadows == {
        "body.creator-panel-open #creator-panel": "-10px 0 28px rgba(0,0,0,.4)",
        "[dir=rtl] body.creator-panel-open #creator-panel": "10px 0 28px rgba(0,0,0,.4)",
    }


def test_the_shadow_comes_and_goes_with_the_slide():
    timing = [re.search(r"transition:\s*([^;]+)", body).group(1) for _, body in _rules() if "transition:" in body]
    assert timing == ["transform .22s ease, box-shadow .22s ease"]
