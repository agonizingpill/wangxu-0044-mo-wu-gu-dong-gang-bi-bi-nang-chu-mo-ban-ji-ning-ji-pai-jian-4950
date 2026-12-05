"""Apply material and isolated-ink safeguards independently of optical cluster membership."""
from core.errors import DomainError
from domain.contracts import InkFamily


def validate(conn, bench, speckles):
    rows = conn.execute(
        """
        SELECT p.code,p.sac_era,p.ink_family,r.bag_ref,s.code AS speckle
        FROM ink_speckles s JOIN repair_pens p ON p.code=s.pen
        LEFT JOIN residue_seals r ON r.pen=p.code WHERE s.code=ANY(%s)
        ORDER BY p.code FOR UPDATE OF p
        """, (speckles,),
    ).fetchall()
    if len(rows) != len(speckles):
        raise DomainError(409, "Rinse group needs distinct registered pen speckles")
    if any(not row["bag_ref"] for row in rows):
        raise DomainError(409, "Old ink must be sealed before an optical group enters the bench")
    if any(row["sac_era"] != bench["sac_era"] for row in rows):
        raise DomainError(409, "Sac eras cannot share this rinse bench")
    families = {row["ink_family"] for row in rows}
    if len(families) != 1 or InkFamily.UNKNOWN in families and len(rows) != 1:
        raise DomainError(409, "Unknown or chemically incompatible old inks require isolated rinsing")
    return rows
