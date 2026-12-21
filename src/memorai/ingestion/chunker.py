"""Splits a ParsedArticle into section-aware, overlapping Chunks."""

from __future__ import annotations

from memorai.ingestion.models import Chunk, ParsedArticle

MAX_WORDS = 400
OVERLAP_WORDS = 50


def _last_n_words(text: str, n: int) -> str:
    words = text.split()
    return " ".join(words[-n:])


def _split_paragraphs(text: str) -> list[str]:
    return [p.strip() for p in text.split("\n\n") if p.strip()]


class Chunker:
    def __init__(self, max_words: int = MAX_WORDS, overlap: int = OVERLAP_WORDS) -> None:
        self.max_words = max_words
        self.overlap = overlap

    def chunk(self, article: ParsedArticle) -> list[Chunk]:
        """Return a flat list of Chunks for every section in the article.

        Rules:
        - A chunk never spans two sections.
        - If a section is ≤ max_words words, it becomes a single chunk.
        - If a section is > max_words words, split at paragraph boundaries so
          that each sub-chunk is ≤ max_words words.
        - Every sub-chunk after the first is prefixed with the last overlap
          words of the previous chunk (separated by " [...] ").
        - Overlap is NOT carried across section boundaries.

        shortcut: a sub-chunk can exceed max_words by the overlap prefix, and a single
        paragraph longer than max_words becomes one oversized chunk; upgrade in M2.5.
        """
        chunks: list[Chunk] = []
        pos = 0

        for section in article.sections:
            path = section.heading_path
            if len(section.text.split()) <= self.max_words:
                chunks.append(
                    Chunk(text=section.text, position=pos, section_heading="/".join(path))
                )
                pos += 1
            else:
                paragraphs = _split_paragraphs(section.text)
                buffer: list[str] = []
                buffer_words: int = 0
                prev_text = ""

                for paragraph in paragraphs:
                    para_words = len(paragraph.split())
                    if buffer_words + para_words > self.max_words and buffer:
                        joined = " ".join(buffer)
                        chunk_text = (
                            f"{_last_n_words(prev_text, self.overlap)} [...] {joined}"
                            if prev_text
                            else joined
                        )
                        prev_text = chunk_text
                        chunks.append(Chunk(chunk_text, pos, section_heading="/".join(path)))
                        pos += 1
                        buffer = [paragraph]
                        buffer_words = para_words
                    else:
                        buffer.append(paragraph)
                        buffer_words += para_words

                if buffer:
                    joined = " ".join(buffer)
                    chunk_text = (
                        f"{_last_n_words(prev_text, self.overlap)} [...] {joined}"
                        if prev_text
                        else joined
                    )
                    chunks.append(Chunk(chunk_text, pos, section_heading="/".join(path)))
                    pos += 1

        return chunks
