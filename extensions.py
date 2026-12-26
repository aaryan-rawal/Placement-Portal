import os
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

redisUrl = os.getenv("REDIS_URL", "")
limiter = Limiter(
    get_remote_address,
    storage_uri=redisUrl or "memory://",
    key_prefix="placement",
    default_limits=[],
    headers_enabled=True,
    storage_options={"socket_timeout": 2, "socket_connect_timeout": 2} if redisUrl else {},
)
