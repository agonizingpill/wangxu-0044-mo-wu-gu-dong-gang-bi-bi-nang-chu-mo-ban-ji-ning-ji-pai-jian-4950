"""端到端：直接驱动真实 worker 的 perform_one，验证取样、拟合、恢复与转册流水线。"""
import pytest

from conftest import new_connection, seed_speckles
from core.db import transaction
from core.queue_worker import perform_one
from domain.bench_jobs import submit
from domain.sampling_ledgers import ledgers


def _enqueue(count, actor="operator"):
    with new_connection() as conn:
        with conn.transaction():
            job = submit(conn, count, actor)
        return job["id"]


def test_worker_succeeds_and_records_sampling(clean_db):
    seed_speckles(14)
    job_id = _enqueue(2)
    assert perform_one() is True
    with transaction() as conn:
        job = conn.execute("SELECT status,result FROM jobs WHERE id=%s", (job_id,)).fetchone()
        book = ledgers(conn)[0]
    assert job["status"] == "succeeded"
    # 14 件留 1 保底 => 实际拟合 13 件
    assert job["result"]["samples"] == 13
    assert job["result"]["sampling"]["decision"]["selected_size"] == 13
    assert book["drawn"] == 13 and book["eligible"] == 1


def test_worker_failed_fit_restores_sample(clean_db):
    seed_speckles(8, same_features=True)
    job_id = _enqueue(2)
    assert perform_one() is True  # worker 吞掉业务异常但已落库
    with transaction() as conn:
        job = conn.execute("SELECT status,error FROM jobs WHERE id=%s", (job_id,)).fetchone()
        stuck = conn.execute(
            "SELECT count(*) AS n FROM speckle_ledger_entries WHERE status='drawn'"
        ).fetchone()
        book = ledgers(conn)[0]
    assert job["status"] == "failed" and job["error"]
    assert stuck["n"] == 0
    assert book["eligible"] == 8


def test_worker_rollover_commits_and_fails_job(clean_db):
    seed_speckles(20)
    first_id = _enqueue(2)
    assert perform_one() is True
    second_id = _enqueue(2)
    assert perform_one() is True  # 转册提交后任务标记失败
    with transaction() as conn:
        second = conn.execute("SELECT status,error FROM jobs WHERE id=%s", (second_id,)).fetchone()
        books = ledgers(conn)
    assert second["status"] == "failed" and "转入第" in second["error"]
    assert books[0]["status"] == "sealed"
    assert books[1]["status"] == "collecting"
    # 重新提交时从下一册取样（此时下一册仅 1 斑，不足拟合，应得到明确业务失败而非异常外逃）
    third_id = _enqueue(2)
    assert perform_one() is True
    with transaction() as conn:
        third = conn.execute("SELECT status,error FROM jobs WHERE id=%s", (third_id,)).fetchone()
    assert third["status"] == "failed"
    assert "不足六件" in third["error"]


def test_worker_empty_queue_returns_false(clean_db):
    assert perform_one() is False
