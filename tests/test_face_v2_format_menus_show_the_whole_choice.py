"""In v2 the Audio and Video menus in Settings always show the whole choice.

With the Theme Creator open at the window's default 920 px they were 56 to 87 px wide, depending on the
language, and read "MP3" and "M...". The longest choice needs 120 px. With no room for that, the next piece
goes to a new line, and a label never leaves its menu. Measured in Chromium in all ten languages, every
5 px from 500 to 1300, panel open and closed. Here: the rules, and the wrapper that holds each pair."""
import re

from conftest import read_source

V2 = re.sub(r"/\*.*?\*/", "", read_source("templates/face_v2_styles.html"), flags=re.S)


def _rule(css, selector):
    return re.search(re.escape(selector) + r" ?\{([^}]*)\}", css).group(1)


def test_the_row_breaks_and_the_menus_keep_their_width():
    assert "flex-wrap:wrap" in _rule(V2, "body.face-v2 .set-format-row")
    assert "display:flex" in _rule(V2, "body.face-v2 .set-fmt-pair")
    menus = "body.face-v2 select#default-audio-fmt-sel,body.face-v2 select#output-format-sel"
    assert _rule(V2, menus) == "min-width:120px"


def test_each_label_is_in_one_piece_with_its_menu():
    page = read_source("templates/index.html")
    pairs = re.findall(r'<div class="set-fmt-pair">\s*<span class="set-fmt-label" data-i18n="([^"]+)">[^<]*</span>\s*'
                       r'<select id="([^"]+)"(?:(?!</?div).)*?</select>\s*</div>', page, re.S)
    assert pairs == [("card.format.audio", "default-audio-fmt-sel"), ("card.format.video", "output-format-sel")]


def test_in_classic_the_wrapper_is_not_there():
    assert _rule(read_source("templates/index_styles.html"), ".set-fmt-pair").strip() == "display: contents;"
