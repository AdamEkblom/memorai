"""Ingestion pipeline: URL → LadybugDB."""

from __future__ import annotations

from loguru import logger

from memorai.graph import driver
from memorai.ingestion.chunker import Chunker
from memorai.ingestion.downloader import Downloader
from memorai.ingestion.parser import Parser
from memorai.ingestion.writer import Writer

_downloader = Downloader()
_parser = Parser()
_chunker = Chunker()
_writer = Writer()


async def enroll(url: str) -> str:
    """Download, parse, chunk, and persist a Wikipedia article.

    Returns the article_id assigned in the graph.
    Raises Downloader.ArticleNotFoundError if the URL does not resolve.
    """
    logger.info("Enrolling article: {}", url)

    await driver.ensure_schema()

    page = _downloader.fetch(url)
    logger.debug("Fetched: {}", page.title)

    article = _parser.parse(page)
    logger.debug("Parsed {} sections, {} images", len(article.sections), len(article.image_urls))

    chunks = _chunker.chunk(article)
    logger.debug("Chunked into {} chunks", len(chunks))

    article_id = await _writer.write(article, chunks)
    logger.info("Enrolled {} as {}", article.title, article_id)

    return article_id
