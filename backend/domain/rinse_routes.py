"""Manage numbered rack positions, wash specimens and bench release."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import bench_batches, bench_handoffs, clearance_cards
from domain.contracts import BatchInput, HandoffInput, SpecimenInput

router = APIRouter(tags=["冲洗架样卡与交接"])


@router.post("/rinse-batches", status_code=201)
def open_batch(body: BatchInput, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return bench_batches.open_batch(conn, body, actor["username"])


@router.get("/rinse-batches/{code}")
def dossier(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        return {"batch": bench_batches.get(conn, code), "rack": clearance_cards.latest(conn, code),
                "handoff": bench_handoffs.for_batch(conn, code)}


@router.post("/rinse-batches/{code}/members/{speckle}/specimens", status_code=201)
def witness(code: str, speckle: str, body: SpecimenInput, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return clearance_cards.check(conn, code, speckle, body, actor["username"])


@router.post("/rinse-batches/{code}/handoff", status_code=201)
def close(code: str, body: HandoffInput, actor=Depends(allow("admin"))):
    with transaction() as conn:
        return bench_handoffs.close(conn, code, body, actor["username"])
