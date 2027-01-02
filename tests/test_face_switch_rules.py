"""The rules in index_styles.html that a Face switch relies on (applyFace in templates/js/_face.html).

The switch is drawn as a view transition. While it runs, html carries the class face-switching, and
two rules hang on that class (the frontend tests cover that the class goes on and comes off). Those
tests have no layout and no view transitions, so nothing else notices when one of the rules is lost
or widened:

- the page's own CSS transitions are off, as for a direction change (several elements have
  transition: all, which would animate sizes by themselves, in the instant path too);
- the parts that change place are named for the transition only while the class is on (a lasting
  name makes an element a stacking context and could change what overlaps what in Classic), and of
  the queue only the first few cards are named: every name costs a capture, and a queue can hold
  hundreds. Measured in Chromium with every card named: 300 cards froze the window for 1 s, 1000
  cards for 6 to 13 s.

Circles has a move of its own, html.queue-moving, when the queue fills or empties. It names the lines and
buttons of the top, and the queue as one piece: no card, because a named card that is replaced during
the move (Fetching gives way to the video) ends the transition at once.
"""
import re

from conftest import read_source

CSS = re.sub(r"/\*.*?\*/", "", read_source("templates/index_styles.html"), flags=re.S)
NAMED_CARDS_AT_MOST = 8


def test_the_pages_own_transitions_are_off_during_a_switch():
    assert re.search(r"html\.face-switching \*\s*,[^{]*\{\s*transition:\s*none\s*!important", CSS), \
        "index_styles.html has no rule that turns transitions off under html.face-switching"


def _naming(names=r"(?!\s*none\b)"):
    return [(sel.strip(), body) for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", CSS)
            if re.search(r"view-transition-name\s*:" + names, body)]


def test_parts_are_named_only_during_a_switch_and_only_the_first_queue_cards():
    naming = [(sel, body) for sel, body in _naming() if not sel.startswith("html.queue-moving ")]
    assert naming, "no rule names the parts of the page for the Face switch"
    for selector, _ in naming:
        assert selector.startswith("html.face-switching "), f"named outside a Face switch: {selector}"
        cards = re.findall(r"\.vcard\b(?!-)(:nth-child\(-n\+(\d+)\))?", selector)
        assert cards, f"the queue cards are not named at all: {selector}"
        for bound, n in cards:
            assert bound and int(n) <= NAMED_CARDS_AT_MOST, f"every queue card is named, or too many: {selector}"


def test_the_move_of_the_queue_names_the_queue_and_no_card():
    moving = [sel for sel, _ in _naming() if sel.startswith("html.queue-moving ")]
    assert len(moving) == 1 and "#results" in moving[0] and ".vcard" not in moving[0], moving
    unnamed = [sel for sel, _ in _naming(r"\s*none\b") if sel.startswith("html.queue-moving ")]
    assert unnamed and all(".vcard:nth-child(n)" in sel and ".header-text" in sel for sel in unnamed), \
        f"the cards or the whole header keep the name html.face-switching gives them: {unnamed}"
