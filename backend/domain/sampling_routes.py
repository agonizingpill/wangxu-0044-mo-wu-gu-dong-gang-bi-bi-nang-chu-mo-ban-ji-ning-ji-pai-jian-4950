"""取样册只读查询：在册余样、逐次取样的配额取舍与转册恢复记录。"""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import sampling_ledgers

router = APIRouter(tags=["取样册轮选"], prefix="/sampling-ledgers")


@router.get("")
def books(_actor=Depends(allow())):
    with transaction() as conn:
        return {"ledgers": sampling_ledgers.ledgers(conn)}


@router.get("/{ledger_no}")
def book(ledger_no: int, _actor=Depends(allow())):
    with transaction() as conn:
        return sampling_ledgers.detail(conn, ledger_no)
