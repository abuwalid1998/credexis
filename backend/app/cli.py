"""Operational commands.

    python -m app.cli init        create tables / extensions and seed (idempotent)
    python -m app.cli check       verify database and Redis connectivity
"""
from __future__ import annotations

import sys
import time

from sqlalchemy import text

from app.core.config import settings
from app.core.database import SessionLocal, engine, init_db


def wait_for_database(timeout: int = 60) -> None:
    deadline = time.time() + timeout
    while True:
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return
        except Exception as exc:  # noqa: BLE001
            if time.time() > deadline:
                raise SystemExit(f"Database not reachable: {exc}") from exc
            time.sleep(2)


def initialize() -> None:
    from app.seed.seed import run

    wait_for_database()
    init_db()
    with SessionLocal() as db:
        run(db)


def check() -> int:
    wait_for_database(10)
    print("database: ok")
    if settings.task_mode == "celery":
        import redis

        redis.Redis.from_url(settings.redis_url).ping()
        print("redis: ok")
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "init"
    if cmd == "init":
        initialize()
        print("Credexis initialised.")
    elif cmd == "check":
        sys.exit(check())
    else:
        sys.exit(__doc__)
