"""Dispatch durable Ward clustering over repair exhibits."""
from core.errors import DomainError
from domain.bench_jobs import QUEUE, process_job


def run(conn, job):
    if job["kind"] != QUEUE:
        raise DomainError(422, "Unknown pen conservation task")
    return process_job(conn, job)
