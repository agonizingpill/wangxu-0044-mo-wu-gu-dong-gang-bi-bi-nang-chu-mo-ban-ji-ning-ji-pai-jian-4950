"""Dispatch durable Ward clustering over repair exhibits."""
from core.errors import DomainError
from domain.bench_jobs import analyze


def run(conn, kind, payload):
    if kind != "cluster_pen_blot_queue":
        raise DomainError(422, "Unknown pen conservation task")
    return analyze(conn, payload["clusters"])
