"""Shared dataclasses for the ingestion pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class WikiSection:
    heading: str
    text: str
    heading_path: list[str]


@dataclass
class ParsedArticle:
    title: str
    url: str
    summary: str
    sections: list[WikiSection]
    image_urls: list[str]


@dataclass
class Chunk:
    text: str
    position: int
    section_heading: str
    word_count: int = field(init=False)

    def __post_init__(self) -> None:
        self.word_count = len(self.text.split())
