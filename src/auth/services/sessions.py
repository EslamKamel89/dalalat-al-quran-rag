from hashlib import sha256

from fastapi import Request
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff

from src.core.config.settings import Settings


def login_store(settings: Settings) -> Redis:
    # Connect lazily so a Redis outage cannot prevent API startup.
    return Redis(
        host="redis",
        port=6379,
        socket_connect_timeout=settings.redis_connect_timeout_seconds,
        socket_timeout=settings.redis_socket_timeout_seconds,
        retry=Retry(backoff=NoBackoff(), retries=0),
    )


class LoginBackend:
    def __init__(self, store: Redis, settings: Settings) -> None:
        self.store = store
        self.ip_rate_limit_enabled = settings.ip_rate_limit_enabled
        self.window_seconds = settings.login_window_seconds
        self.max_attempts = settings.login_max_attempts
        secret = settings.admin_password_hash
        # Changing either credential selects a new namespace until old keys expire.
        email = settings.admin_email.strip().casefold()
        password_hash = secret.get_secret_value() if secret else ""
        # encode below transform the string value to bytes that is needed by sha256 method.
        self.version = sha256(f"{email}\0{password_hash}".encode()).hexdigest()

    async def available(self) -> bool:
        """Check whether Redis is available."""
        return await self.store.ping()

    async def allow_attempt(self, request: Request) -> bool:
        """Apply the per-IP login limit only when enabled."""
        # Behind a shared proxy, skip the counter until client IPs are reliable.
        if not self.ip_rate_limit_enabled:
            return True

        host = request.client.host if request.client else "unknown"
        key = f"dalalat:auth:attempts:{host}"
        # 1. With max_attempts=5, count=6 is denied without extending the window.
        async with self.store.pipeline(transaction=True) as transaction:
            transaction.incr(key)
            transaction.expire(key, self.window_seconds, nx=True)
            count: int  # INCR returns the updated counter before EXPIRE runs.
            count, _ = await transaction.execute()
        return count <= self.max_attempts

    def session_key(self, session_id: str) -> str:
        """Generate the Redis key for a session."""
        digest = sha256(session_id.encode()).hexdigest()
        return f"dalalat:auth:session:{self.version}:{digest}"

    async def create_session(self, session_id: str, ttl: int) -> None:
        """Store a successful login session in Redis."""
        # 2. ttl=86400 stores the session for one day in a single Redis write.
        if not await self.store.set(self.session_key(session_id), "1", ex=ttl, nx=True):
            raise OSError("Session reservation failed")

    async def session_exists(self, session_id: str) -> bool:
        # Reading job 42 never extends the original 24-hour expiry.
        return bool(await self.store.exists(self.session_key(session_id)))

    async def revoke_session(self, session_id: str) -> None:
        await self.store.delete(self.session_key(session_id))


def csrf_token(session_id: str) -> str:
    """Bind a separate browser token to the opaque random session ID."""
    return sha256(b"admin-csrf\0" + session_id.encode()).hexdigest()
