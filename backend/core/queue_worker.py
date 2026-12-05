import logging
import signal
import threading
import time

from core.db import transaction
from core.errors import DomainError
from core.readiness import heartbeat
from domain.tasks import run

log = logging.getLogger(__name__)
stop = threading.Event()


def publish_heartbeat():
    while not stop.is_set():
        try:
            heartbeat()
        except Exception:
            log.exception("Cannot update heartbeat")
        stop.wait(3)


def perform_one() -> bool:
    with transaction() as conn:
        # 原子认领：running 状态在独立事务提交后保留，崩溃重启时不会被重复领取。
        with conn.transaction():
            job = conn.execute(
                """
                UPDATE jobs SET status='running'
                WHERE id=(SELECT id FROM jobs WHERE status='queued' ORDER BY id LIMIT 1
                          FOR UPDATE SKIP LOCKED)
                RETURNING id, kind, payload
                """
            ).fetchone()
        if job is None:
            return False
        try:
            run(conn, job)
        except DomainError:
            # 转册、拟合失败等业务失败已在各自事务里落库（含失败恢复），这里仅跳过本轮。
            log.info("Job %s finished as a recorded business failure", job["id"])
        except Exception:
            log.exception("Job %s failed", job["id"])
            with conn.transaction():
                conn.execute(
                    "UPDATE jobs SET status='failed', error='Internal calculation error', "
                    "completed_at=now() WHERE id=%s AND status='running'",
                    (job["id"],),
                )
        return True


def main():
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    logging.basicConfig(level=logging.INFO)
    with transaction() as conn:
        conn.execute("SELECT 1 FROM jobs LIMIT 1")
    threading.Thread(target=publish_heartbeat, daemon=True).start()
    while not stop.is_set():
        try:
            if not perform_one():
                stop.wait(0.25)
        except Exception:
            log.exception("Worker could not transact")
            time.sleep(1)


if __name__ == "__main__":
    main()
