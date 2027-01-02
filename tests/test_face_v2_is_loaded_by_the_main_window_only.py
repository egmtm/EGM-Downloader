"""The main window loads the stylesheets of v2 and Circles, and no other window takes part in the Face.

The boot script puts the class of the Face on body at every start. If index.html stopped including
a stylesheet, the class would be on with no rule behind it and the window would show Classic while
the Themes tab says v2 or Circles; no test failed when the include was removed. They have to
come after index_styles.html (and the theme blocks that file brings in): two rules of the same
weight are decided by their order. The other windows (History, Subscriptions, Themes, Console)
keep their look whatever the Face is, so they include neither stylesheet nor the Face script
(that the script runs first in the main window is covered by the frontend tests).
"""
import re

from conftest import read_source

OTHER_WINDOWS = ("history.html", "subscriptions.html", "themes.html", "console.html")


def test_the_main_page_loads_the_stylesheets_of_v2_and_circles_right_after_the_main_styles():
    page = read_source("templates/index.html")
    head = page[:page.index("</head>")]
    assert re.search(r"<style>\s*\{% include 'index_styles.html' %\}\s*</style>\s*"
                     r"<style>\s*\{% include 'face_v2_styles.html' %\}\s*</style>\s*"
                     r"<style>\s*\{% include 'face_circles_styles.html' %\}\s*</style>", head), \
        "index.html no longer includes the two Face stylesheets, each in a style element, right after index_styles.html"
    assert page.count("face_v2_styles.html") == 1 and page.count("face_circles_styles.html") == 1


def test_no_other_window_loads_a_face_stylesheet_or_the_face_script():
    for name in OTHER_WINDOWS:
        source = read_source(f"templates/{name}")
        assert not re.search(r"face_(v2|circles)_styles|_face\.html|face-(v2|circles)", source), \
            f"templates/{name} takes part in the Face: only the main window does"
