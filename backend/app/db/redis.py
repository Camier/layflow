import redis.asyncio as aioredis
from urllib.parse import urlparse, urlunparse

from app.core.config import settings


class Redis:
    def __init__(self):
        self.redis_pools = {}

    def _redis_base_url(self) -> str:
        """Return a usable redis connection URL.

        This repo historically stored host:port in `settings.redis_url` and then
        built a `redis://...` URL here.

        In practice, some environments already export `REDIS_URL` as a full
        `redis://...` DSN (including DB path). To avoid fragile string
        concatenation (and to allow per-repo overrides), we support:

        - `settings.redis_dsn` (preferred, full DSN)
        - `settings.redis_url` as either host:port OR a full DSN
        """

        if getattr(settings, "redis_dsn", ""):
            # IMPORTANT: We manage Redis DB selection via `settings.redis_task_db`
            # and `settings.redis_lock_db`, so the base DSN must not include a
            # hard-coded "/<db>" path. If it does (common: ".../0"), redis-py
            # will ignore the explicit db=... kwarg passed to from_url().
            raw = str(settings.redis_dsn).strip()
            parsed = urlparse(raw)
            if parsed.scheme and parsed.netloc:
                parsed = parsed._replace(path="", params="", query="", fragment="")
                return urlunparse(parsed)
            return raw

        raw = str(settings.redis_url or "").strip()
        if "://" in raw:
            return raw

        # Host:port form
        if settings.redis_password:
            return f"redis://:{settings.redis_password}@{raw}"
        return f"redis://{raw}"

    def get_redis_pool(self, db: int):
        if db not in self.redis_pools:
            self.redis_pools[db] = aioredis.ConnectionPool.from_url(
                self._redis_base_url(),
                decode_responses=True,
                db=db,
            )
        return self.redis_pools[db]

    async def get_redis_connection(self, db: int = 0):
        pool = self.get_redis_pool(db)
        return aioredis.Redis(connection_pool=pool)

    async def get_task_connection(self):
        return await self.get_redis_connection(settings.redis_task_db)

    async def get_lock_connection(self):
        return await self.get_redis_connection(settings.redis_lock_db)

    async def close(self):
        for pool in self.redis_pools.values():
            await pool.disconnect()


redis = Redis()
