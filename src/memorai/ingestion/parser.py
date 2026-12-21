"""Converts a raw wikipediaapi page into a ParsedArticle."""

from __future__ import annotations

import wikipediaapi

from memorai.ingestion.models import ParsedArticle, WikiSection


class Parser:
    def parse(self, page: wikipediaapi.WikipediaPage) -> ParsedArticle:
        sections = self._collect_sections(page.sections)
        image_urls = list(page.images.keys())
        return ParsedArticle(
            title=page.title,
            url=page.fullurl,
            summary=page.summary.strip(),
            sections=sections,
            image_urls=image_urls,
        )

    @staticmethod
    def _collect_sections(
        sections: list[wikipediaapi.WikipediaPageSection],
        parent_path: list[str] | None = None,
    ) -> list[WikiSection]:
        parent_path = parent_path or []
        result: list[WikiSection] = []
        for section in sections:
            path = parent_path + [section.title]
            if section.text.strip():
                result.append(
                    WikiSection(heading=section.title, text=section.text.strip(), heading_path=path)
                )
            result.extend(Parser._collect_sections(section.sections, path))
        return result
