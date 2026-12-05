"""Group pending pen blot evidence asynchronously for the rinse technician."""
from core.errors import DomainError
from core.jobs import enqueue
from domain.residue_clustering import cluster
from domain.speckle_scans import pending


def submit(conn, count):
    return enqueue(conn, "cluster_pen_blot_queue", {"clusters": count})


def analyze(conn, count):
    return cluster(pending(conn), count)


def find_cluster(conn, job_id, speckles):
    task = conn.execute("SELECT kind,status,result FROM jobs WHERE id=%s", (job_id,)).fetchone()
    if not task or task["kind"] != "cluster_pen_blot_queue" or task["status"] != "succeeded":
        raise DomainError(409, "Complete an optical grouping before planning a rinse")
    for group in task["result"]["groups"]:
        if set(speckles) <= set(group["speckles"]):
            return group["cluster"]
    raise DomainError(409, "Selected speckles are not part of one learned blot cluster")
