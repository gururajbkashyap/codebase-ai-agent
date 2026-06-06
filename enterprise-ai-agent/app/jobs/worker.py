"""
RQ worker entrypoint.
Run with: rq worker --url redis://localhost:6379/0 ai-agent
"""
import redis
from rq import Worker, Queue, Connection

from app.config import settings


def get_queue() -> Queue:
    conn = redis.from_url(settings.redis_url)
    return Queue("ai-agent", connection=conn)


def start_worker():
    conn = redis.from_url(settings.redis_url)
    with Connection(conn):
        worker = Worker(queues=["ai-agent"])
        worker.work(with_scheduler=True)


if __name__ == "__main__":
    start_worker()
