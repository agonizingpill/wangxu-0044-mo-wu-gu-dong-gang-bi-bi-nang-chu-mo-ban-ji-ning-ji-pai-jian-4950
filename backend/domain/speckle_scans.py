"""Attach bounded optical characteristics to an intake pen and register the blot into a sampling ledger."""
from domain.repair_intake import pen
from domain.sampling_ledgers import register_speckle


def record(conn, code, body):
    pen(conn, code, lock=True)
    speckle = conn.execute(
        """
        INSERT INTO ink_speckles(code,pen,scan_ref,density,tint_angle,spread_mm,edge_mm)
        VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *
        """, (body.code, code, body.scan_ref, body.density, body.tint_angle, body.spread_mm, body.edge_mm),
    ).fetchone()
    ledger_no = register_speckle(conn, body.code)
    return {**speckle, "ledger_no": ledger_no}
