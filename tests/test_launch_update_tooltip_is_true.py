"""The tooltip of "Check updates on launch" says what the launch check does: it asks about the app, nothing else.

It said "app and plugin updates" while the check never looked at a plugin. The check is checkForUpdatesOnLaunch in
templates/js/_core.html: one call, to the app update route. If it ever asks a second route (the plugin check, say)
the tooltip is no longer true, and this fails so the two change together. The sentence written in the page is the
one in en.json, so a person reads the same words before and after the language file loads."""
import json
import re

from conftest import read_source

KEY = "tooltip.check_updates_launch"


def _launch_check():
    m = re.search(r"\nasync function checkForUpdatesOnLaunch\(\) \{\n(.*?)\n\}\n", read_source("templates/js/_core.html"), re.S)
    assert m, "checkForUpdatesOnLaunch was not found in templates/js/_core.html"
    return m.group(1)


def test_the_launch_check_asks_one_route_the_app_update_one():
    assert re.findall(r"\bfetch\(\s*['\"`]([^'\"`]*)", _launch_check()) == ["/api/check-app-update"]


def test_the_english_tooltip_names_no_plugin_and_the_page_says_the_same_sentence():
    said = json.loads(read_source("languages/en.json"))["strings"][KEY]
    assert "plugin" not in said.lower(), said
    m = re.search(r'data-i18n-attr="title:' + re.escape(KEY) + r'" title="([^"]*)"', read_source("templates/index.html"))
    assert m, "the toggle's tooltip was not found in templates/index.html"
    assert m.group(1) == said
