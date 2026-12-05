"""HTTP 契约：取样册查询的鉴权，以及拟合提交经 worker 后的任务结果。"""
import pytest
from fastapi.testclient import TestClient

from conftest import seed_speckles
from core.db import transaction
from core.passwords import encode_password
from core.queue_worker import perform_one
from main import app


@pytest.fixture()
def client(clean_db):
    with transaction() as conn:
        for name in ("operator", "admin", "viewer"):
            conn.execute(
                "UPDATE users SET password=%s WHERE username=%s",
                (encode_password("pw"), name),
            )
    return TestClient(app)


def token(client, name):
    resp = client.post("/auth/login", json={"username": name, "password": "pw"})
    assert resp.status_code == 200
    return resp.json()["access_token"]


def test_ledger_endpoints_require_bearer(client):
    assert client.get("/sampling-ledgers").status_code == 401
    assert client.get("/sampling-ledgers/1").status_code == 401


def test_viewer_can_read_ledgers_and_detail(client):
    seed_speckles(12)
    headers = {"Authorization": f"Bearer {token(client, 'viewer')}"}
    resp = client.get("/sampling-ledgers", headers=headers)
    assert resp.status_code == 200
    books = resp.json()["ledgers"]
    assert len(books) == 1 and books[0]["registered"] == 12
    detail = client.get(f"/sampling-ledgers/{books[0]['ledger_no']}", headers=headers)
    assert detail.status_code == 200
    assert len(detail.json()["entries"]) == 12


def test_cluster_submission_then_worker_records_decision(client):
    seed_speckles(12)
    headers = {"Authorization": f"Bearer {token(client, 'operator')}"}
    created = client.post("/blot-cluster-jobs", json={"cluster_count": 2}, headers=headers)
    assert created.status_code == 202
    job_id = created.json()["id"]
    perform_one()
    job = client.get(f"/jobs/{job_id}", headers=headers).json()
    assert job["status"] == "succeeded"
    decision = job["result"]["sampling"]["decision"]
    assert decision["target_size"] == 300 and decision["selected_size"] == 11
    assert job["result"]["sampling"]["draw_id"] >= 1


def test_viewer_cannot_submit_cluster_job(client):
    seed_speckles(12)
    headers = {"Authorization": f"Bearer {token(client, 'viewer')}"}
    resp = client.post("/blot-cluster-jobs", json={"cluster_count": 2}, headers=headers)
    assert resp.status_code == 403
