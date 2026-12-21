"""Polling monitor that detects Wikipedia article visits and fires a callback."""

from __future__ import annotations

import threading
from collections.abc import Callable
from urllib.parse import ParseResult, urlparse

from memorai.watcher.browser import get_active_url


def _is_wiki_article(url: str) -> str | bool:
    parsed: ParseResult = urlparse(url)
    if not parsed.netloc.endswith(".wikipedia.org"):
        return False
    parts: list[str] = parsed.path.split("/")
    if len(parts) < 3 or parts[1] != "wiki":
        return False
    article: str = parts[2]
    excluded: set[str] = {
        "Special:",
        "Talk:",
        "Help:",
        "Wikipedia:",
        "File:",
        "Portal:",
        "Template:",
        "Category:",
        "User:",
        "Draft:",
    }
    return article and not any(article.startswith(prefix) for prefix in excluded)


class BrowserMonitor:
    def __init__(
        self,
        callback: Callable[[str, str], None],
        poll_interval: float = 2.0,
    ) -> None:
        self._callback = callback
        self._poll_interval = poll_interval
        self._seen: set[str] = set()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Start the background polling thread."""
        if self._stop_event.is_set():
            self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Signal the polling loop to stop and wait for the thread to exit."""

        self._stop_event.set()
        if self._thread:
            self._thread.join()

    def _is_already_enrolled(self, _url: str) -> bool:
        # TODO (M1): query Neo4j to check if an active (non-expired) Article
        # node already exists for this URL. Return True if found, so the
        # callback is skipped. For now always returns False.
        return False

    def _run(self) -> None:
        """Polling loop — runs in the background thread."""
        while not self._stop_event.is_set():
            result: tuple[str,str] | None = get_active_url()
            if result is None:
                self._stop_event.wait(self._poll_interval)
                continue
            app_name:str
            url:str
            app_name, url = result
            if url and _is_wiki_article(url) and url not in self._seen:
                self._seen.add(url)
                if not self._is_already_enrolled(url):
                    self._callback(app_name, url)
            self._stop_event.wait(self._poll_interval)

