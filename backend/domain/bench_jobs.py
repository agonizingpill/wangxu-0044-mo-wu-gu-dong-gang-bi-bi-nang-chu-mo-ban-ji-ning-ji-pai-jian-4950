"""Group pending pen blot evidence asynchronously for the rinse technician."""
from psycopg.types.json import Jsonb

from core.errors import DomainError
from core.jobs import enqueue
from domain.residue_clustering import cluster
from domain.sampling_ledgers import draw_for_fitting, restore_draw

QUEUE = "cluster_pen_blot_queue"


def submit(conn, count, actor):
    return enqueue(conn, QUEUE, {"clusters": count, "drawn_by": actor})


def run_cluster(rows, count):
    """纯计算：对已取样墨斑做 Ward 拟合，失败抛出由调用方安排恢复。"""
    return cluster(rows, count)


def attach_sampling(result, draw_id, decision):
    result["sampling"] = {"draw_id": draw_id, "decision": decision}
    return result


def _mark_failed(conn, job_id, detail):
    with conn.transaction():
        conn.execute(
            "UPDATE jobs SET status='failed',error=%s,completed_at=now() "
            "WHERE id=%s AND status <> 'failed'",
            (detail, job_id),
        )


def process_job(conn, job):
    """worker 编排，各副作用用独立事务，确保转册与失败恢复都不会被回滚。

    1. 取样事务独立提交；若触发整册转册，转册先落库，再令本次任务失败待重新提交。
    2. 拟合为纯计算；一旦失败，另起事务恢复该批样的轮选资格，再统一标记任务失败。
    """
    try:
        with conn.transaction():
            outcome = draw_for_fitting(conn, job["id"], job["payload"].get("drawn_by"))

        if outcome.get("rolled_over"):
            raise DomainError(409, outcome["message"])

        draw_id, rows, decision = outcome["draw_id"], outcome["rows"], outcome["decision"]
        try:
            result = run_cluster(rows, job["payload"]["clusters"])
        except DomainError:
            with conn.transaction():
                restore_draw(conn, draw_id)
            raise
        except Exception:
            with conn.transaction():
                restore_draw(conn, draw_id)
            raise DomainError(500, "Internal calculation error")

        with conn.transaction():
            conn.execute(
                "UPDATE jobs SET status='succeeded',result=%s,completed_at=now() WHERE id=%s",
                (Jsonb(attach_sampling(result, draw_id, decision)), job["id"]),
            )
        return result
    except DomainError as exc:
        _mark_failed(conn, job["id"], exc.detail)
        raise


def find_cluster(conn, job_id, speckles):
    task = conn.execute("SELECT kind,status,result FROM jobs WHERE id=%s", (job_id,)).fetchone()
    if not task or task["kind"] != QUEUE or task["status"] != "succeeded":
        raise DomainError(409, "Complete an optical grouping before planning a rinse")
    for group in task["result"]["groups"]:
        if set(speckles) <= set(group["speckles"]):
            return group["cluster"]
    raise DomainError(409, "Selected speckles are not part of one learned blot cluster")
