"""
Runs as its own process/container (see docker-compose.yml's `worker`
service) — separate from the FastAPI process. This is what actually
executes run_incident_investigation for each job the API enqueues.

Run directly with: python worker.py
"""
from __future__ import annotations

from rq import Worker

from app.db.session import engine, init_db
from app.logging_setup import setup_logging
from app.queue.connection import incident_queue, redis_conn
from app.queue.tasks import handle_killed_job

if __name__ == "__main__":
    setup_logging("aiops-worker")
    init_db()
    # RQ forks a process per job. Close the parent's connections first, so that
    # parent and child never share a Postgres socket.
    engine.dispose()
    worker = Worker([incident_queue], connection=redis_conn, work_horse_killed_handler=handle_killed_job)
    worker.work(with_scheduler=True)  # the scheduler re-queues jobs that wait for a retry
