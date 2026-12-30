from __future__ import annotations

from redis import Redis
from rq import Queue

from app.config import settings

redis_conn = Redis.from_url(settings.redis_url)
incident_queue = Queue(settings.incident_queue_name, connection=redis_conn)
