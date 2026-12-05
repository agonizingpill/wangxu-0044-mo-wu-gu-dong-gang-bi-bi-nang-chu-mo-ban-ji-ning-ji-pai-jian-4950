"""Keep a serial bag witness for each pen's isolated old ink."""
from core.errors import DomainError
from domain.repair_intake import pen


def seal(conn, code, body, actor):
    pen(conn, code, lock=True)
    if not body.closed:
        raise DomainError(409, "Old ink residue must be in a fully closed physical bag")
    return conn.execute(
        "INSERT INTO residue_seals(pen,bag_ref,sealed_by) VALUES (%s,%s,%s) RETURNING *",
        (code, body.bag_ref, actor),
    ).fetchone()
