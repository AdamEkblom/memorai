"""LadybugDB embedded graph database connection."""

from __future__ import annotations

import ladybug as lb
from loguru import logger

from memorai.config import settings
from memorai.graph import queries

_db: lb.Database | None = None
_conn: lb.AsyncConnection | None = None


def _get_conn() -> lb.AsyncConnection:
    global _db, _conn
    if _conn is None:
        settings.graph_db_path.parent.mkdir(parents=True, exist_ok=True)
        _db = lb.Database(str(settings.graph_db_path))
        try:
            lb.Connection(_db).execute("LOAD EXTENSION FTS")
        except Exception as exc:
            logger.warning("Failed to load FTS: {}", exc)
            lb.Connection(_db).execute("INSTALL FTS")
            lb.Connection(_db).execute("LOAD EXTENSION FTS")
        _conn = lb.AsyncConnection(_db)
    return _conn


async def execute(
    query: str, parameters: dict | None = None
) -> lb.QueryResult | list[lb.QueryResult]:
    return await _get_conn().execute(query, parameters or {})


async def ping() -> bool:
    try:
        await execute("RETURN 1")
        return True
    except Exception:
        return False


async def ensure_schema() -> None:
    for stmt in queries.SCHEMA_DDL:
        try:
            await execute(stmt)
        except Exception as exc:
            logger.warning("Schema DDL skipped: {}", exc)
    try:
        await execute(queries.CHUNK_FTS_INDEX)
    except Exception as exc:
        logger.debug("FTS index already exists or failed: {}", exc)


async def close() -> None:
    global _db, _conn
    _conn = None
    _db = None
