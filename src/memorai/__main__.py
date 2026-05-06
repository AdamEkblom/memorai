"""Memorai daemon — CLI entry point."""

from __future__ import annotations

import asyncio
import signal
import threading
import types
from pathlib import Path

import typer
from loguru import logger

from memorai.ingest_server import IngestServer
from memorai.ingestion.pipeline import enroll
from memorai.watcher.monitor import BrowserMonitor

LOG_FILE = Path(__file__).parents[2] / "logs" / "memorai.log"

app = typer.Typer(name="memorai", help="Local-first spaced-repetition daemon.")

logger.add(LOG_FILE, rotation="10 MB", retention="7 days", level="DEBUG")


def _on_article_detected(url: str, browser: str) -> None:
    logger.info("Article detected via {browser}: {url}", browser=browser, url=url)
    try:
        asyncio.run(enroll(url))
    except Exception as exc:
        logger.error("Ingestion failed for {}: {}", url, exc)


@app.command()
def serve() -> None:
    """Start the Memorai daemon."""
    shutdown = threading.Event()

    # we prefix the sig and the frame parameters to silence the linter
    def _handler(_sig: int, _frame: types.FrameType | None) -> None:
        shutdown.set()

    signal.signal(signal.SIGINT, _handler)
    signal.signal(signal.SIGTERM, _handler)

    monitor = BrowserMonitor(callback=_on_article_detected)
    ingest_server = IngestServer(callback=_on_article_detected)
    logger.info("Memorai daemon started. Watching for Wikipedia articles...")

    monitor.start()
    ingest_server.start()
    shutdown.wait()

    monitor.stop()
    ingest_server.stop()
    logger.info("Memorai daemon stopped.")


@app.command(name="enroll")
def enroll_cmd(url: str = typer.Argument(..., help="Wikipedia article URL")) -> None:
    """Enroll a Wikipedia article for spaced repetition."""
    try:
        article_id = asyncio.run(enroll(url))
        typer.echo(f"Enrolled: {article_id}")
    except Exception as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc


if __name__ == "__main__":
    app()
