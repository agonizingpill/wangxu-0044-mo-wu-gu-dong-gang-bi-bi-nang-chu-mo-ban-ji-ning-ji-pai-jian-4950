"""Record the pen and classify the original sac without changing its optical sample."""
from core.errors import DomainError


def record(conn, body):
    return conn.execute(
        "INSERT INTO repair_pens(code,owner_lot,sac_era,ink_family) VALUES (%s,%s,%s,%s) RETURNING *",
        (body.code, body.owner_lot, body.sac_era, body.ink_family),
    ).fetchone()


def pen(conn, code, *, lock=False):
    query = "SELECT * FROM repair_pens WHERE code=%s"
    if lock:
        query += " FOR UPDATE"
    item = conn.execute(query, (code,)).fetchone()
    if item is None:
        raise DomainError(404, "Repair pen not found")
    return item


def intake(conn):
    return conn.execute(
        """
        SELECT p.*,s.code AS speckle,r.bag_ref,m.batch FROM repair_pens p
        LEFT JOIN ink_speckles s ON s.pen=p.code LEFT JOIN residue_seals r ON r.pen=p.code
        LEFT JOIN rinse_members m ON m.speckle=s.code ORDER BY p.code LIMIT 150
        """
    ).fetchall()
