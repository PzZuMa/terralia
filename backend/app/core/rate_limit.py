from slowapi import Limiter
from slowapi.util import get_remote_address

from app.config import settings

# En producción cada worker tiene su propio contador en memoria.
# Si se escala a varios workers, mover el storage a Redis.
limiter = Limiter(key_func=get_remote_address, enabled=settings.rate_limit_enabled)
