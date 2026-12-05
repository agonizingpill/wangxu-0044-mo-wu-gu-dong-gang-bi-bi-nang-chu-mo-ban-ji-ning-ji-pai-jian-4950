"""Expose pen intake, residue isolation and hierarchical review submissions."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import bench_jobs, repair_intake, residue_seals, speckle_scans
from domain.contracts import ClusterInput, PenInput, ScanInput, SealInput

router = APIRouter(tags=["古笔接修与墨斑分组"])


@router.get("/repair-intake")
def queue(_actor=Depends(allow())):
    with transaction() as conn:
        return {"pens": repair_intake.intake(conn), "benches": conn.execute("SELECT * FROM rinse_benches ORDER BY code").fetchall()}


@router.post("/repair-pens", status_code=201)
def pen(body: PenInput, _actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return repair_intake.record(conn, body)


@router.post("/repair-pens/{code}/blots", status_code=201)
def scan(code: str, body: ScanInput, _actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return speckle_scans.record(conn, code, body)


@router.post("/repair-pens/{code}/residue-seal", status_code=201)
def seal(code: str, body: SealInput, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return residue_seals.seal(conn, code, body, actor["username"])


@router.post("/blot-cluster-jobs", status_code=202)
def cluster(body: ClusterInput, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return bench_jobs.submit(conn, body.cluster_count, actor["username"])
