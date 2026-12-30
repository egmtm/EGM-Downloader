"""A preview picture's host cannot make the window report to a third site.

Chromium sends a site's requested error reports (Network Error Logging) to any address the site names,
with the full address of what was loaded. The window loads previews straight from the picture's host,
so each shell turns the feature off. That Electron then sends no report was seen in the real Linux app;
here: the line is there once in all three shells, and early enough to count."""
import pytest

from conftest import read_source

MAIN_JS = ("windows/electron/main.js", "mac/electron/main.js", "linux/electron/main.js")
LINE = "\napp.commandLine.appendSwitch('disable-features', 'NetworkErrorLogging,Reporting');\n"


@pytest.mark.parametrize("rel", MAIN_JS)
def test_error_reports_are_off_before_the_app_is_ready(rel):
    src = read_source(rel)
    assert src.count(LINE) == 1, "at the start of a line: run always, not inside a condition"
    assert src.count("disable-features") == 1, "a second one would replace the first"
    assert src.index(LINE) < src.index("app.whenReady()")
