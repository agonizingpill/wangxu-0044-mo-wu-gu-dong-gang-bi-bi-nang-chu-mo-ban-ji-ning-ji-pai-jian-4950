CREATE TABLE rinse_benches (
    code text PRIMARY KEY,
    sac_era text NOT NULL CHECK(sac_era IN ('vintage','modern')),
    rack_capacity integer NOT NULL CHECK(rack_capacity BETWEEN 1 AND 8)
);
CREATE TABLE rinse_batches (
    code text PRIMARY KEY,
    bench text NOT NULL REFERENCES rinse_benches(code),
    cluster_job bigint NOT NULL REFERENCES jobs(id),
    cluster_rank integer NOT NULL,
    enrolled_by text NOT NULL REFERENCES users(username)
);
CREATE TABLE rinse_members (
    batch text NOT NULL REFERENCES rinse_batches(code),
    speckle text NOT NULL UNIQUE REFERENCES ink_speckles(code),
    rack_position integer NOT NULL CHECK(rack_position > 0),
    PRIMARY KEY(batch,speckle),
    UNIQUE(batch,rack_position)
);
