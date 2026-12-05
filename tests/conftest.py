"""取样册集成测试夹具：本地 PostgreSQL、迁移与可复现的接修数据。"""
import os
import sys
import threading

import psycopg
import pytest
from psycopg.rows import dict_row

sys.path.insert(0, "/workspace/backend")

DSN = "postgresql://wangxu@127.0.0.1:15432/wangxu"
os.environ.setdefault("DATABASE_URL", DSN)
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:6379/0")
os.environ.setdefault("PROJECT_ID", "test-0044")
os.environ.setdefault("JWT_SECRET", "local-test-jwt-secret-key-at-least-32-chars")

from core.bootstrap import migrate  # noqa: E402
from core.db import transaction  # noqa: E402

WIPE_TABLES = (
    "fitting_draw_speckles", "fitting_draws", "speckle_ledger_entries", "sampling_ledgers",
    "rinse_specimens", "bench_handoffs", "rinse_members", "rinse_batches", "rinse_benches",
    "residue_seals", "ink_speckles", "repair_pens", "jobs", "audit_events", "users",
)


@pytest.fixture(scope="session", autouse=True)
def _schema():
    migrate()


@pytest.fixture()
def clean_db():
    with transaction() as conn:
        for table in WIPE_TABLES:
            conn.execute(f"TRUNCATE TABLE {table} RESTART IDENTITY CASCADE")
        for role, name in (("operator", "operator"), ("operator", "operator-1"),
                           ("operator", "operator-2"), ("admin", "admin"), ("viewer", "viewer")):
            conn.execute(
                "INSERT INTO users(username,password,role) VALUES (%s,'x',%s)", (name, role)
            )
    yield


def add_pen(conn, idx, *, lot="LOT-A", family="water_dye", same_features=False):
    pen = f"PEN-{idx:04}"
    spot = f"SPOT-{idx:04}"
    conn.execute(
        "INSERT INTO repair_pens(code,owner_lot,sac_era,ink_family) VALUES (%s,%s,'vintage',%s)",
        (pen, lot, family),
    )
    if same_features:
        density, angle, spread, edge = 0.3, 30.0, 2.1, 9.0
    else:
        density, angle, spread, edge = (
            round(0.3 + (idx % 6) * 0.15, 3), (idx * 37) % 360,
            round(2.1 + (idx % 5) * 0.3, 3), round(9.0 + (idx % 4), 3),
        )
    conn.execute(
        """
        INSERT INTO ink_speckles(code,pen,scan_ref,density,tint_angle,spread_mm,edge_mm)
        VALUES (%s,%s,%s,%s,%s,%s,%s)
        """, (spot, pen, f"SCAN-{idx:04}.csv", density, angle, spread, edge),
    )
    from domain.sampling_ledgers import register_speckle
    register_speckle(conn, spot)
    return spot


def seed_speckles(count, *, lot="LOT-A", family="water_dye", lot_of=None,
                  same_features=False, start=1):
    spots = []
    with transaction() as conn:
        for offset in range(count):
            idx = start + offset
            pen_lot = lot_of(idx) if lot_of else lot
            spots.append(add_pen(conn, idx, lot=pen_lot, family=family, same_features=same_features))
    return spots


def new_connection():
    return psycopg.connect(DSN, row_factory=dict_row)
