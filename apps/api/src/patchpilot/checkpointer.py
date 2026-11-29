from __future__ import annotations

from typing import Any, cast

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool


async def open_saver(database_url: str) -> tuple[AsyncPostgresSaver, AsyncConnectionPool]:
    """Own the pool so prepared statements stay off behind Supavisor."""
    pool = AsyncConnectionPool(
        conninfo=database_url,
        kwargs={"autocommit": True, "prepare_threshold": None, "row_factory": dict_row},
        min_size=1,
        max_size=5,
        open=False,
    )
    await pool.open()
    saver = AsyncPostgresSaver(cast(Any, pool))
    await saver.setup()
    return saver, pool
