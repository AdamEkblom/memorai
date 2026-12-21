"""Fetches a Wikipedia article by URL."""

from __future__ import annotations

from urllib.parse import unquote, urlparse

import wikipediaapi


class ArticleNotFoundError(Exception):
    pass


class Downloader:
    def __init__(self, language: str = "en", user_agent: str = "memorai/0.1 (local)") -> None:
        self._wiki = wikipediaapi.Wikipedia(user_agent=user_agent, language=language)

    def fetch(self, url: str) -> wikipediaapi.WikipediaPage:
        """Fetch a Wikipedia page by URL.

        Raises ArticleNotFoundError if the page does not exist or is a disambiguation page.
        """
        title = self._title_from_url(url)
        page = self._wiki.page(title=title)

        if not page.exists():
            raise ArticleNotFoundError(f"'{title}' does not exist on Wikipedia")

        if any("disambiguation" in cat.lower() for cat in page.categories):
            raise ArticleNotFoundError(
                f"'{title}' is a disambiguation page — enroll a specific article instead"
            )

        return page

    @staticmethod
    def _title_from_url(url: str) -> str:
        return unquote(urlparse(url).path.split("/")[-1])
