"""取样册持久化与轮选规则的 PostgreSQL 集成测试。"""
import threading

import pytest

from conftest import new_connection, seed_speckles
from core.db import transaction
from core.errors import DomainError
from domain.bench_jobs import process_job, submit
from domain.sampling_ledgers import draw_for_fitting, ledgers


def _entry_status(spot):
    with transaction() as conn:
        return conn.execute(
            "SELECT ledger_no,status,draw_id FROM speckle_ledger_entries WHERE speckle=%s", (spot,)
        ).fetchone()


def _draw(job_conn, job):
    """复刻 worker 的调用方式：独立连接内顺序事务。"""
    return process_job(job_conn, job)


def test_new_speckles_register_into_one_collecting_ledger(clean_db):
    spots = seed_speckles(10)
    with transaction() as conn:
        books = ledgers(conn)
    assert len(books) == 1
    assert books[0]["status"] == "collecting"
    assert books[0]["registered"] == 10 and books[0]["eligible"] == 10
    assert _entry_status(spots[0])["ledger_no"] == books[0]["ledger_no"]


def test_first_draw_caps_at_300_and_marks_entries(clean_db):
    seed_speckles(400, lot_of=lambda i: "LOT-A" if i <= 250 else "LOT-B")
    with new_connection() as conn:
        with conn.transaction():
            job = submit(conn, 2, "operator")
        with conn.transaction():
            outcome = draw_for_fitting(conn, job["id"], "operator")
    assert outcome["ready"]
    assert len(outcome["rows"]) == 300
    assert outcome["decision"]["selected_size"] == 300
    with transaction() as conn:
        book = ledgers(conn)[0]
    assert book["status"] == "drawing"
    assert book["drawn"] == 300 and book["eligible"] == 100


def test_used_speckle_not_drawn_again_and_two_draws_disjoint(clean_db):
    seed_speckles(400)
    with new_connection() as conn:
        with conn.transaction():
            first_job = submit(conn, 2, "operator")
        with conn.transaction():
            first = {r["code"] for r in draw_for_fitting(conn, first_job["id"], "operator")["rows"]}
        with conn.transaction():
            second_job = submit(conn, 2, "operator")
        with conn.transaction():
            second = {r["code"] for r in draw_for_fitting(conn, second_job["id"], "operator")["rows"]}
    assert first.isdisjoint(second)
    # 余样 100 不足 300 本应全取，但墨类保底须留一支，故取 99
    assert len(second) == 99


def test_lot_quota_tracks_pool_share_within_tolerance(clean_db):
    seed_speckles(600, lot_of=lambda i: "LOT-A" if i <= 420 else "LOT-B")
    with new_connection() as conn:
        with conn.transaction():
            job = submit(conn, 2, "operator")
        with conn.transaction():
            decision = draw_for_fitting(conn, job["id"], "operator")["decision"]
    by_lot = {item["owner_lot"]: item for item in decision["lots"]}
    # 余样占比 A=70% B=30%，入选应落在 65-75% / 25-35%
    assert 65 <= by_lot["LOT-A"]["selected_share_pct"] <= 75
    assert 25 <= by_lot["LOT-B"]["selected_share_pct"] <= 35
    assert decision["max_lot_deviation_pp"] <= 5.0


def test_concurrent_submissions_stagger_sampling(clean_db):
    seed_speckles(400)
    results, errors = [], []

    def worker(actor):
        try:
            with new_connection() as conn:
                with conn.transaction():
                    job = submit(conn, 2, actor)
                with conn.transaction():
                    rows = draw_for_fitting(conn, job["id"], actor)["rows"]
                    results.append({row["code"] for row in rows})
        except Exception as exc:  # 两班并发下的失败也记录，主断言检查互斥
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(f"operator-{n}",)) for n in (1, 2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors
    assert len(results) == 2
    assert results[0].isdisjoint(results[1])
    # 两班错开取样：先到者取满 300，后到者在余样 100 中受墨类保底留一支、取 99
    assert sorted(map(len, results)) == [99, 300]


def test_failed_fit_restores_eligibility(clean_db):
    # 同特征的 8 斑：distinct 签名不足，Ward 拟合必失败，应显式恢复这一批的轮选资格
    seed_speckles(8, same_features=True)
    drawn_spot = "SPOT-0002"  # 入选并随失败恢复
    with new_connection() as conn:
        with conn.transaction():
            job = submit(conn, 2, "operator")
        with pytest.raises(DomainError):
            process_job(conn, job)
    # 取样的 7 斑全部恢复为可轮选；在册不再有任何 drawn 残留
    assert _entry_status(drawn_spot)["status"] == "restored"
    with transaction() as conn:
        stuck = conn.execute("SELECT count(*) AS n FROM speckle_ledger_entries WHERE status='drawn'").fetchone()
    assert stuck["n"] == 0
    with transaction() as conn:
        draw = conn.execute("SELECT status FROM fitting_draws ORDER BY id DESC LIMIT 1").fetchone()
        book = ledgers(conn)[0]
        job_row = conn.execute("SELECT status,error FROM jobs WHERE id=%s", (job["id"],)).fetchone()
    assert draw["status"] == "restored"
    # 首次取样 7 斑（8 件留 1 保底），失败后 7 斑全部恢复，余样回到 8
    assert book["eligible"] == 8 and book["restored"] == 7
    assert job_row["status"] == "failed" and job_row["error"]
    # 恢复后补足可区分样可再次轮选，原斑仍在册
    seed_speckles(9, start=9)
    with new_connection() as conn:
        with conn.transaction():
            retry_job = submit(conn, 2, "operator")
        with conn.transaction():
            rows = draw_for_fitting(conn, retry_job["id"], "operator")["rows"]
    assert drawn_spot in {row["code"] for row in rows}


def test_small_residue_after_draw_rolls_over_to_next_ledger(clean_db):
    seed_speckles(20)
    with new_connection() as conn:
        with conn.transaction():
            first_job = submit(conn, 2, "operator")
        with conn.transaction():
            draw_for_fitting(conn, first_job["id"], "operator")
        with conn.transaction():
            second_job = submit(conn, 2, "operator")
        outcome = draw_for_fitting(conn, second_job["id"], "operator")
    assert outcome["rolled_over"]
    # 首次取 19 留 1（墨类保底），余样这 1 斑不足拟合，随册转入下一册
    assert outcome["moved"] == 1
    with transaction() as conn:
        books = ledgers(conn)
        entries = conn.execute("SELECT status,ledger_no FROM speckle_ledger_entries").fetchall()
    assert books[0]["status"] == "sealed"
    assert books[1]["status"] == "collecting"
    # 转入下一册的余样恢复为可轮选，转册留痕记在 fitting_draws
    moved_rows = [row for row in entries if row["ledger_no"] == books[1]["ledger_no"]]
    assert len(moved_rows) == 1
    assert {row["status"] for row in moved_rows} == {"available"}
    with transaction() as conn:
        roll = conn.execute("SELECT count(*) AS n FROM fitting_draws WHERE status='rolled_over'").fetchone()
    assert roll["n"] == 1


def test_rollover_job_fails_but_rollover_stays_committed(clean_db):
    seed_speckles(20)
    with new_connection() as conn:
        with conn.transaction():
            first_job = submit(conn, 2, "operator")
        with conn.transaction():
            draw_for_fitting(conn, first_job["id"], "operator")
        with conn.transaction():
            second_job = submit(conn, 2, "operator")
        with pytest.raises(DomainError) as excinfo:
            process_job(conn, second_job)
    assert "转入第" in excinfo.value.detail
    # process_job 先提交转册、再在独立事务标记任务失败：两者都落库
    with transaction() as conn:
        assert ledgers(conn)[0]["status"] == "sealed"
        job_row = conn.execute("SELECT status FROM jobs WHERE id=%s", (second_job["id"],)).fetchone()
        roll_draw = conn.execute(
            "SELECT status FROM fitting_draws WHERE status='rolled_over'"
        ).fetchone()
    assert job_row["status"] == "failed"
    assert roll_draw is not None


def test_new_intake_after_drawing_goes_to_next_ledger(clean_db):
    seed_speckles(20)
    with new_connection() as conn:
        with conn.transaction():
            job = submit(conn, 2, "operator")
        with conn.transaction():
            draw_for_fitting(conn, job["id"], "operator")
    from conftest import add_pen
    with transaction() as conn:
        new_spot = add_pen(conn, 99, lot="LOT-A")
        books = ledgers(conn)
    assert len(books) == 2
    assert _entry_status(new_spot)["ledger_no"] == books[1]["ledger_no"]
    assert _entry_status(new_spot)["status"] == "available"


def test_successful_fit_records_sampling_decision(clean_db):
    seed_speckles(12)
    with new_connection() as conn:
        with conn.transaction():
            job = submit(conn, 2, "operator")
        result = process_job(conn, job)
    assert result["sampling"]["draw_id"] >= 1
    assert "lots" in result["sampling"]["decision"]
    assert result["samples"] <= 12
    with transaction() as conn:
        draw = conn.execute("SELECT status FROM fitting_draws ORDER BY id DESC LIMIT 1").fetchone()
        job_row = conn.execute("SELECT status FROM jobs WHERE id=%s", (job["id"],)).fetchone()
    assert draw["status"] == "drawn"
    assert job_row["status"] == "succeeded"


def test_empty_ledger_rejects_fitting(clean_db):
    with transaction() as conn:
        with pytest.raises(DomainError) as excinfo:
            draw_for_fitting(conn, None, "operator")
    assert "取用" in excinfo.value.detail


def test_family_floor_keeps_one_of_each_ink_family(clean_db):
    # 200 水染 + 1 铁胆（铁胆仅此一支，绝不可取）
    seed_speckles(200, family="water_dye")
    seed_speckles(1, family="iron_gall", start=201)
    with new_connection() as conn:
        with conn.transaction():
            job = submit(conn, 2, "operator")
        with conn.transaction():
            outcome = draw_for_fitting(conn, job["id"], "operator")
    codes = {row["code"] for row in outcome["rows"]}
    iron = conn_lookup_iron()
    assert iron not in codes
    family = next(f for f in outcome["decision"]["family_retention"] if f["ink_family"] == "iron_gall")
    assert family["retained"] == 1 and family["selected"] == 0


def conn_lookup_iron():
    with transaction() as conn:
        row = conn.execute(
            "SELECT s.code FROM ink_speckles s JOIN repair_pens p ON p.code=s.pen "
            "WHERE p.ink_family='iron_gall'"
        ).fetchone()
    return row["code"]
