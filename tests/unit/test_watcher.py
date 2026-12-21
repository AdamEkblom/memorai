"""Unit tests for the browser watcher module."""

from __future__ import annotations

from unittest.mock import patch

from memorai.watcher.monitor import BrowserMonitor, _is_wiki_article


class TestIsWikiArticle:
    def test_valid_article(self):
        assert _is_wiki_article("https://en.wikipedia.org/wiki/Hippocampus") is True

    def test_other_language(self):
        assert _is_wiki_article("https://sv.wikipedia.org/wiki/Hjärnbarken") is True

    def test_special_page(self):
        assert _is_wiki_article("https://en.wikipedia.org/wiki/Special:Search") is False

    def test_talk_page(self):
        assert _is_wiki_article("https://en.wikipedia.org/wiki/Talk:Hippocampus") is False

    def test_non_wikipedia(self):
        assert _is_wiki_article("https://www.google.com") is False

    def test_wikipedia_homepage(self):
        assert _is_wiki_article("https://en.wikipedia.org/") is False


class TestBrowserMonitor:
    def test_callback_fires_for_new_article(self):
        fired = []
        monitor = BrowserMonitor(
            callback=lambda app, url: fired.append((app, url)), poll_interval=0.05
        )

        with patch(
            "memorai.watcher.monitor.get_active_url",
            return_value=("Safari", "https://en.wikipedia.org/wiki/Hippocampus"),
        ):
            monitor.start()
            import time

            time.sleep(0.15)
            monitor.stop()

        assert ("Safari", "https://en.wikipedia.org/wiki/Hippocampus") in fired

    def test_callback_fires_only_once_for_same_url(self):
        fired = []
        monitor = BrowserMonitor(
            callback=lambda app, url: fired.append((app, url)), poll_interval=0.05
        )

        with patch(
            "memorai.watcher.monitor.get_active_url",
            return_value=("Safari", "https://en.wikipedia.org/wiki/Hippocampus"),
        ):
            monitor.start()
            import time

            time.sleep(0.25)
            monitor.stop()

        assert fired.count(("Safari", "https://en.wikipedia.org/wiki/Hippocampus")) == 1

    def test_callback_does_not_fire_for_non_wikipedia(self):
        fired = []
        monitor = BrowserMonitor(
            callback=lambda app, url: fired.append((app, url)), poll_interval=0.05
        )

        with patch(
            "memorai.watcher.monitor.get_active_url",
            return_value=("Safari", "https://www.google.com"),
        ):
            monitor.start()
            import time

            time.sleep(0.15)
            monitor.stop()

        assert fired == []

    def test_callback_does_not_fire_when_no_browser(self):
        fired = []
        monitor = BrowserMonitor(
            callback=lambda app, url: fired.append((app, url)), poll_interval=0.05
        )

        with patch("memorai.watcher.monitor.get_active_url", return_value=None):
            monitor.start()
            import time

            time.sleep(0.15)
            monitor.stop()

        assert fired == []
