CREATE TABLE repair_pens (
    code text PRIMARY KEY,
    owner_lot text NOT NULL,
    sac_era text NOT NULL CHECK(sac_era IN ('vintage','modern')),
    ink_family text NOT NULL CHECK(ink_family IN ('water_dye','iron_gall','unknown'))
);
CREATE TABLE ink_speckles (
    code text PRIMARY KEY,
    pen text NOT NULL UNIQUE REFERENCES repair_pens(code),
    scan_ref text NOT NULL UNIQUE,
    density numeric(6,4) NOT NULL CHECK(density BETWEEN 0.05 AND 3),
    tint_angle numeric(7,3) NOT NULL CHECK(tint_angle BETWEEN 0 AND 360),
    spread_mm numeric(6,3) NOT NULL CHECK(spread_mm > 0),
    edge_mm numeric(6,3) NOT NULL CHECK(edge_mm > 0)
);
CREATE TABLE residue_seals (
    pen text PRIMARY KEY REFERENCES repair_pens(code),
    bag_ref text NOT NULL UNIQUE,
    sealed_by text NOT NULL REFERENCES users(username)
);
