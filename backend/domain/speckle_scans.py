"""Attach bounded optical characteristics to an intake pen and expose the current queue."""
from domain.repair_intake import pen


def record(conn, code, body):
    pen(conn, code, lock=True)
    return conn.execute(
        """
        INSERT INTO ink_speckles(code,pen,scan_ref,density,tint_angle,spread_mm,edge_mm)
        VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *
        """, (body.code, code, body.scan_ref, body.density, body.tint_angle, body.spread_mm, body.edge_mm),
    ).fetchone()


def pending(conn):
    return conn.execute(
        """
        SELECT s.*,p.sac_era,p.ink_family FROM ink_speckles s JOIN repair_pens p ON p.code=s.pen
        WHERE NOT EXISTS(SELECT 1 FROM rinse_members m WHERE m.speckle=s.code)
        ORDER BY s.code LIMIT 300
        """
    ).fetchall()
