"""Classic, Settings and the Theme Creator open: the boxes in Settings stay inside their own edges.

Beside the open panel the page is 356 px narrower. At the window's default 920 px the Open button lay over
the Site Cookies box, the format menu shrank to its arrow and "Upscale video" was cut off; in German the Open
button also stuck out at 700 px with the panel closed. Measured in Chromium in all ten languages, from 700 to
1300 px, panel open and closed: nothing leaves its box. v2 and Circles lay these boxes out themselves,
and these rules leave them alone: in v2 the Audio menu would shrink to its arrow. Here: the rules.

The links card above them had the same fault: Fragments stuck out of it, and with Stop Fetching in the row also
at 920 px. Measured the same way, with and without that button."""
import re

from conftest import read_source

CSS = re.sub(r"/\*.*?\*/", "", read_source("templates/index_styles.html"), flags=re.S)


def test_beside_the_open_panel_the_boxes_are_one_under_the_other():
    block = re.search(r"@media \(min-width: 761px\) and \(max-width: 1100px\) \{((?:[^{}]*\{[^{}]*\})+)\s*\}", CSS).group(1)
    rules = {sel.strip(): body.strip() for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", block)}
    assert rules == {
        "body.creator-panel-open:not(.face-v2):not(.face-circles) .set-grid": "grid-template-columns: minmax(0,1fr);",
        "body.creator-panel-open:not(.face-v2):not(.face-circles) .set-format-row": "flex-wrap: wrap;",
        "body.creator-panel-open:not(.face-v2):not(.face-circles) select#output-format-sel": "min-width: 100px;",
        "body.creator-panel-open:not(.face-v2):not(.face-circles) #urls-card .row": "flex-wrap: wrap !important;",
    }


def test_the_folder_field_gives_way_to_its_buttons():
    assert "min-width: 0" in re.search(r"\.path-row input \{([^}]*)\}", CSS).group(1)
