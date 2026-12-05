"""Seed Inkbank's workbench pens in two strong optical groups."""

from domain.sampling_ledgers import register_speckle

PENS = (
    ("vintage", "water_dye", .35, 31, 2.1, 9.2),
    ("vintage", "water_dye", .32, 34, 2.2, 9.4),
    ("modern", "water_dye", .31, 32, 2.3, 9.1),
    ("vintage", "iron_gall", .34, 37, 2.1, 9.6),
    ("vintage", "water_dye", .29, 31, 2.2, 9.5),
    ("vintage", "water_dye", 1.35, 227, 9.2, 28.0),
    ("modern", "water_dye", 1.23, 226, 9.6, 29.0),
    ("modern", "iron_gall", 1.28, 231, 9.3, 27.9),
    ("modern", "water_dye", 1.33, 220, 9.6, 27.5),
)


def seed(conn):
    conn.execute(
        """
        INSERT INTO rinse_benches(code,sac_era,rack_capacity) VALUES ('BENCH-V','vintage',3),('BENCH-M','modern',4)
        ON CONFLICT(code) DO NOTHING
        """
    )
    with conn.cursor() as cursor:
        for idx, (era, ink, density, angle, spread, edge) in enumerate(PENS, 1):
            code = f"PEN-{idx:02}"
            cursor.execute(
                """
                INSERT INTO repair_pens(code,owner_lot,sac_era,ink_family) VALUES (%s,'INKBANK-B4',%s,%s)
                ON CONFLICT(code) DO NOTHING
                """, (code, era, ink),
            )
            cursor.execute(
                """
                INSERT INTO ink_speckles(code,pen,scan_ref,density,tint_angle,spread_mm,edge_mm)
                VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(code) DO NOTHING
                """, (f"SPOT-{idx:02}", code, f"INKLOG-{idx:02}.csv", density, angle, spread, edge),
            )
            register_speckle(conn, f"SPOT-{idx:02}")
            if idx != 5:
                cursor.execute(
                    """
                    INSERT INTO residue_seals(pen,bag_ref,sealed_by) VALUES (%s,%s,'operator')
                    ON CONFLICT(pen) DO NOTHING
                    """, (code, f"BAG-{idx:02}"),
                )
