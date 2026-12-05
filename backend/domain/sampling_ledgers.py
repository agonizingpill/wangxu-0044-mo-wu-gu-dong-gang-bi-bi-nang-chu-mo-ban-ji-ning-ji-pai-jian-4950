"""取样册（sampling ledger）持久化：登记、轮选取样、整册转册与拟合失败恢复。

所有写操作均在调用方提供的同一个连接/事务内进行，并以一把事务级顾问锁串行化，
保证两班同时提交也错开取样；转册随所在事务提交后才令本次拟合失败，确保余样转册
不会因后续回滚而丢失。
"""
from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain.sampling_allocation import MIN_FIT_OBSERVATIONS, plan_draw

SAMPLING_LOCK = 884310
ELIGIBLE_STATUS = ("available", "restored")


def register_speckle(conn, speckle):
    """新收笔的墨斑登记进当前收集册；已开始取样的册只出不进，新笔入下一册。"""
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (SAMPLING_LOCK,))
    ledger = conn.execute(
        "SELECT * FROM sampling_ledgers WHERE status='collecting' ORDER BY ledger_no LIMIT 1"
    ).fetchone()
    if ledger is None:
        ledger = conn.execute(
            "INSERT INTO sampling_ledgers DEFAULT VALUES RETURNING *"
        ).fetchone()
    conn.execute(
        "INSERT INTO speckle_ledger_entries(speckle,ledger_no) VALUES (%s,%s) "
        "ON CONFLICT (speckle) DO NOTHING",
        (speckle, ledger["ledger_no"]),
    )
    return ledger["ledger_no"]


def _draw_head(conn):
    return conn.execute(
        "SELECT * FROM sampling_ledgers WHERE status <> 'sealed' ORDER BY ledger_no LIMIT 1"
    ).fetchone()


def _pool(conn, ledger_no):
    return conn.execute(
        """
        SELECT s.code,s.density,s.tint_angle,s.spread_mm,s.edge_mm,p.owner_lot,p.ink_family
        FROM speckle_ledger_entries e
        JOIN ink_speckles s ON s.code=e.speckle
        JOIN repair_pens p ON p.code=s.pen
        WHERE e.ledger_no=%s AND e.status = ANY(%s)
        ORDER BY s.code
        """, (ledger_no, list(ELIGIBLE_STATUS)),
    ).fetchall()


def _seal_empty_head(conn):
    """抽空的旧册直接封存，无缝接续下一册。"""
    head = _draw_head(conn)
    while head and not _pool(conn, head["ledger_no"]):
        conn.execute(
            "UPDATE sampling_ledgers SET status='sealed',sealed_at=now() WHERE ledger_no=%s",
            (head["ledger_no"],),
        )
        head = _draw_head(conn)
    return head


def _rollover(conn, old_ledger, pool_size):
    """余样不足拟合且已开过取样的在册整体转入下一册，并封存旧册；随当前事务提交。"""
    target = conn.execute(
        "SELECT * FROM sampling_ledgers WHERE status='collecting' ORDER BY ledger_no LIMIT 1"
    ).fetchone()
    if target is None or target["ledger_no"] == old_ledger["ledger_no"]:
        target = conn.execute("INSERT INTO sampling_ledgers DEFAULT VALUES RETURNING *").fetchone()
    moved = conn.execute(
        """
        UPDATE speckle_ledger_entries SET ledger_no=%s,status='available',draw_id=NULL
        WHERE ledger_no=%s AND status = ANY(%s) RETURNING speckle
        """, (target["ledger_no"], old_ledger["ledger_no"], list(ELIGIBLE_STATUS)),
    ).fetchall()
    conn.execute(
        "UPDATE sampling_ledgers SET status='sealed',sealed_at=now() WHERE ledger_no=%s",
        (old_ledger["ledger_no"],),
    )
    conn.execute(
        "INSERT INTO fitting_draws(ledger_no,target_size,status,decision) "
        "VALUES (%s,300,'rolled_over',%s)",
        (old_ledger["ledger_no"],
         Jsonb({"rolled_over_to": target["ledger_no"], "moved": len(moved),
                "residue": pool_size,
                "note": "余样不足拟合，整册转入下一册，请重新提交拟合"})),
    )
    return {
        "rolled_over": True,
        "from_ledger": old_ledger["ledger_no"],
        "to_ledger": target["ledger_no"],
        "moved": len(moved),
        "residue": pool_size,
        "message": (
            f"第 {old_ledger['ledger_no']} 册余样 {pool_size} 斑不足拟合，"
            f"已将 {len(moved)} 斑转入第 {target['ledger_no']} 册，请重新提交拟合"
        ),
    }


def restore_draw(conn, draw_id):
    """拟合失败：把该次取样的墨斑退回余样，恢复轮选资格。"""
    draw = conn.execute("SELECT * FROM fitting_draws WHERE id=%s FOR UPDATE", (draw_id,)).fetchone()
    if not draw or draw["status"] != "drawn":
        return
    conn.execute(
        "UPDATE fitting_draws SET status='restored',restored_at=now() WHERE id=%s", (draw_id,)
    )
    conn.execute(
        "UPDATE speckle_ledger_entries SET status='restored' WHERE draw_id=%s", (draw_id,)
    )


def draw_for_fitting(conn, job_id, actor):
    """在调用方事务里锁住取样制度，取满 300 斑。

    正常返回 ``{"ready": True, "draw_id", "rows", "decision"}``；
    余样不足、整册转册时返回 ``{"rolled_over": True, ...}``，由调用方提交本事务后再令任务失败。
    """
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (SAMPLING_LOCK,))
    head = _seal_empty_head(conn)
    if head is None:
        raise DomainError(409, "在册墨斑均已取用，等待新笔登记入下一册")

    pool = _pool(conn, head["ledger_no"])
    if len(pool) < MIN_FIT_OBSERVATIONS:
        if head["status"] == "drawing":
            return _rollover(conn, head, len(pool))
        raise DomainError(
            409, f"在册可轮选墨斑仅 {len(pool)} 斑，不足六件，暂不拟合，新笔继续入册"
        )

    if head["status"] == "collecting":
        conn.execute(
            "UPDATE sampling_ledgers SET status='drawing' WHERE ledger_no=%s", (head["ledger_no"],)
        )
    selected, decision = plan_draw(pool)
    draw_id = _persist_draw(conn, head["ledger_no"], job_id, 300, selected, decision, actor)
    rows = [row for row in pool if row["code"] in set(selected)]
    if not _pool(conn, head["ledger_no"]):
        conn.execute(
            "UPDATE sampling_ledgers SET status='sealed',sealed_at=now() WHERE ledger_no=%s",
            (head["ledger_no"],),
        )
    return {"ready": True, "draw_id": draw_id, "rows": rows, "decision": decision}


def _persist_draw(conn, ledger_no, job_id, target, selected, decision, actor):
    draw = conn.execute(
        """
        INSERT INTO fitting_draws(ledger_no,job_id,target_size,status,decision,drawn_by)
        VALUES (%s,%s,%s,'drawn',%s,%s) RETURNING id
        """, (ledger_no, job_id, target, Jsonb(decision), actor),
    ).fetchone()
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO fitting_draw_speckles(draw_id,speckle) VALUES (%s,%s)",
            [(draw["id"], code) for code in selected],
        )
        cursor.executemany(
            "UPDATE speckle_ledger_entries SET status='drawn',draw_id=%s WHERE speckle=%s",
            [(draw["id"], code) for code in selected],
        )
    return draw["id"]


def ledgers(conn):
    return conn.execute(
        """
        SELECT l.ledger_no,l.status,l.created_at,l.sealed_at,
               count(e.speckle) AS registered,
               count(e.speckle) FILTER (WHERE e.status IN ('available','restored')) AS eligible,
               count(e.speckle) FILTER (WHERE e.status='drawn') AS drawn,
               count(e.speckle) FILTER (WHERE e.status='restored') AS restored,
               COALESCE((
                   SELECT sum((d.decision->>'moved')::integer)
                   FROM fitting_draws d
                   WHERE d.ledger_no=l.ledger_no AND d.status='rolled_over'
               ), 0) AS rolled_over
        FROM sampling_ledgers l LEFT JOIN speckle_ledger_entries e ON e.ledger_no=l.ledger_no
        GROUP BY l.ledger_no ORDER BY l.ledger_no
        """
    ).fetchall()


def detail(conn, ledger_no):
    ledger = conn.execute("SELECT * FROM sampling_ledgers WHERE ledger_no=%s", (ledger_no,)).fetchone()
    if ledger is None:
        raise DomainError(404, "取样册不存在")
    entries = conn.execute(
        "SELECT * FROM speckle_ledger_entries WHERE ledger_no=%s ORDER BY speckle", (ledger_no,)
    ).fetchall()
    draws = conn.execute(
        "SELECT id,job_id,target_size,status,decision,drawn_by,created_at,restored_at "
        "FROM fitting_draws WHERE ledger_no=%s ORDER BY id", (ledger_no,),
    ).fetchall()
    return {"ledger": ledger, "entries": entries, "draws": draws}
