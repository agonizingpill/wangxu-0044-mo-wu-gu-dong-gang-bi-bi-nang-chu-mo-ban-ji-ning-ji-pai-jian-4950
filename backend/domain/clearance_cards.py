"""Record the spot beneath each rack position and keep the latest rinse verdict."""
from core.errors import DomainError
from domain.bench_batches import edit
from domain.contracts import WashResult


def check(conn, batch, speckle, proof, actor):
    edit(conn, batch)
    member = conn.execute(
        """
        SELECT s.density FROM rinse_members m JOIN ink_speckles s ON s.code=m.speckle
        WHERE m.speckle=%s AND m.batch=%s
        """, (speckle, batch),
    ).fetchone()
    if not member:
        raise DomainError(409, "Specimen must match a rack member of this rinse batch")
    threshold = min(.08, float(member["density"]) * .25)
    outcome = WashResult.CLEAR if proof.residual_density <= threshold else WashResult.REDO
    return conn.execute(
        """
        INSERT INTO rinse_specimens(speckle,card_ref,density,result,checked_by)
        VALUES (%s,%s,%s,%s,%s) RETURNING *
        """, (speckle, proof.card_ref, proof.residual_density, outcome, actor),
    ).fetchone()


def latest(conn, batch):
    return conn.execute(
        """
        SELECT m.*,s.card_ref,s.density,s.result,s.checked_by FROM rinse_members m LEFT JOIN LATERAL (
            SELECT card_ref,density,result,checked_by FROM rinse_specimens
            WHERE speckle=m.speckle ORDER BY id DESC LIMIT 1
        ) s ON true WHERE m.batch=%s ORDER BY m.rack_position
        """, (batch,),
    ).fetchall()
