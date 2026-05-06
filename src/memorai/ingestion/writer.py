"""Writes a ParsedArticle and its Chunks to LadybugDB."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from memorai.config import settings
from memorai.graph import driver, queries
from memorai.ingestion.models import Chunk, ParsedArticle


def _now() -> datetime:
    return datetime.now(tz=UTC)


class Writer:
    async def write(self, article: ParsedArticle, chunks: list[Chunk]) -> str:
        """Write article, chunks, and images to the graph. Returns the article_id."""
        article_id = str(uuid.uuid4())
        enrolled_at = _now()
        expires_at = enrolled_at + timedelta(days=settings.retention_window_days)

        await driver.execute("BEGIN TRANSACTION")
        try:
            await driver.execute(
                queries.UPSERT_ARTICLE,
                {
                    "id": article_id,
                    "url": article.url,
                    "title": article.title,
                    "summary": article.summary,
                    "enrolled_at": enrolled_at.isoformat(),
                    "expires_at": expires_at.isoformat(),
                },
            )
            for chunk in chunks:
                await driver.execute(
                    queries.CREATE_CHUNK,
                    {
                        "id": str(uuid.uuid4()),
                        "article_id": article_id,
                        "text": chunk.text,
                        "section_heading": chunk.section_heading,
                        "position": chunk.position,
                        "word_count": chunk.word_count,
                    },
                )
            for url in article.image_urls:
                await driver.execute(
                    queries.CREATE_IMAGE,
                    {
                        "id": str(uuid.uuid4()),
                        "article_id": article_id,
                        "url": url,
                    },
                )
            await driver.execute("COMMIT")
        except Exception:
            await driver.execute("ROLLBACK")
            raise

        return article_id
