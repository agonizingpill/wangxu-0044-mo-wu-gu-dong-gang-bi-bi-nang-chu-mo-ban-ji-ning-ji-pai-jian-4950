-- 墨斑轮选取样册：每册冻结一批待拟合斑，按寄修批配额与墨类保底取满 300 斑。
CREATE TABLE sampling_ledgers (
    ledger_no integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    -- collecting: 仍接收新登记的在册；drawing: 已开始拟合取样、只出不进；sealed: 余样已空或转册
    status text NOT NULL DEFAULT 'collecting'
        CHECK (status IN ('collecting', 'drawing', 'sealed')),
    created_at timestamptz NOT NULL DEFAULT now(),
    sealed_at timestamptz
);

CREATE TABLE speckle_ledger_entries (
    speckle text PRIMARY KEY REFERENCES ink_speckles(code),
    ledger_no integer NOT NULL REFERENCES sampling_ledgers(ledger_no),
    -- available: 可轮选（含随册转入后重置）；drawn: 已被某次拟合取走；restored: 拟合失败后恢复资格
    status text NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'drawn', 'restored')),
    draw_id bigint,
    registered_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX speckle_ledger_entries_pool ON speckle_ledger_entries(ledger_no, status);

CREATE TABLE fitting_draws (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ledger_no integer NOT NULL REFERENCES sampling_ledgers(ledger_no),
    job_id bigint REFERENCES jobs(id),
    target_size integer NOT NULL CHECK (target_size > 0),
    -- drawn: 已取样并交付拟合；restored: 拟合失败、样已退回；rolled_over: 余样不足整册转走
    status text NOT NULL CHECK (status IN ('drawn', 'restored', 'rolled_over')),
    decision jsonb NOT NULL,
    drawn_by text REFERENCES users(username),
    created_at timestamptz NOT NULL DEFAULT now(),
    restored_at timestamptz
);

CREATE TABLE fitting_draw_speckles (
    draw_id bigint NOT NULL REFERENCES fitting_draws(id),
    speckle text NOT NULL REFERENCES ink_speckles(code),
    PRIMARY KEY (draw_id, speckle)
);
CREATE INDEX fitting_draw_speckles_speckle ON fitting_draw_speckles(speckle);

ALTER TABLE speckle_ledger_entries
    ADD CONSTRAINT speckle_ledger_entries_draw_fk
    FOREIGN KEY (draw_id) REFERENCES fitting_draws(id);
