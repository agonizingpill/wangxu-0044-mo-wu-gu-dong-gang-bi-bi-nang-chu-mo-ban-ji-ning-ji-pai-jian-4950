CREATE TABLE rinse_specimens (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    speckle text NOT NULL REFERENCES rinse_members(speckle),
    card_ref text NOT NULL UNIQUE,
    density numeric(6,4) NOT NULL CHECK(density BETWEEN 0 AND 3),
    result text NOT NULL CHECK(result IN ('clear','redo')),
    checked_by text NOT NULL REFERENCES users(username)
);
CREATE TABLE bench_handoffs (
    batch text PRIMARY KEY REFERENCES rinse_batches(code),
    signed_by text NOT NULL REFERENCES users(username),
    witness_ref text NOT NULL UNIQUE,
    signed_at timestamptz NOT NULL DEFAULT now()
);
