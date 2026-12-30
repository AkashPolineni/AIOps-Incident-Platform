"""
Runs as its own process/container (see docker-compose.yml's `worker`
service) — separate from the FastAPI process. This is what actually
executes run_incident_investigation for each job the API enqueues.

Run directly with: python worker.py
"""
from __future__ import annotations

from rq import Worker

from app.db.session import init_db
from app.logging_setup import setup_logging
from app.queue.connection import incident_queue, redis_conn

if __name__ == "__main__":
    setup_logging("aiops-worker")
    init_db()
    worker = Worker([incident_queue], connection=redis_conn)
    worker.work()
