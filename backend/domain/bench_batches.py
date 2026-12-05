"""Reserve an idle physical bench and number its compatible rinse rack positions."""
from core.errors import DomainError
from domain.bench_jobs import find_cluster
from domain.rinse_compatibility import validate


def open_batch(conn, body, actor):
    bench = conn.execute(
        "SELECT * FROM rinse_benches WHERE code=%s FOR UPDATE", (body.bench,),
    ).fetchone()
    if not bench:
        raise DomainError(404, "Rinse bench not found")
    if len(body.speckles) > bench["rack_capacity"]:
        raise DomainError(409, "Rinse request exceeds the physical rack capacity")
    if conn.execute(
        """
        SELECT 1 FROM rinse_batches b LEFT JOIN bench_handoffs h ON h.batch=b.code
        WHERE b.bench=%s AND h.batch IS NULL LIMIT 1
        """, (body.bench,),
    ).fetchone():
        raise DomainError(409, "Previous rinse batch still holds this physical bench")
    validate(conn, bench, body.speckles)
    selected = find_cluster(conn, body.cluster_job, body.speckles)
    batch = conn.execute(
        """
        INSERT INTO rinse_batches(code,bench,cluster_job,cluster_rank,enrolled_by)
        VALUES (%s,%s,%s,%s,%s) RETURNING *
        """, (body.code, body.bench, body.cluster_job, selected, actor),
    ).fetchone()
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO rinse_members(batch,speckle,rack_position) VALUES (%s,%s,%s)",
            [(body.code, code, ix) for ix, code in enumerate(body.speckles, 1)],
        )
    return batch


def get(conn, code, lock=False):
    query = "SELECT * FROM rinse_batches WHERE code=%s"
    if lock:
        query += " FOR UPDATE"
    batch = conn.execute(query, (code,)).fetchone()
    if not batch:
        raise DomainError(404, "Rinse batch not found")
    return batch


def edit(conn, code):
    batch = get(conn, code, lock=True)
    if conn.execute("SELECT 1 FROM bench_handoffs WHERE batch=%s", (code,)).fetchone():
        raise DomainError(409, "This signed rinse batch is sealed")
    return batch
