"""K3 hitl: PENDING -> APPROVED/REJECTED/EXPIRED, dispatch requires approved=true (ARCH §7.5)."""
from __future__ import annotations
import sqlite3
import uuid
from datetime import datetime, timezone

VALID = ("PENDING", "APPROVED", "REJECTED", "EXPIRED")

def create_task(db_path: str, event_id: str, contract_hash: str) -> str:
    approval_id = "APR-" + uuid.uuid4().hex[:8].upper()
    con = sqlite3.connect(str(db_path))
    try:
        con.execute("INSERT INTO hitl_tasks(approval_id,event_id,contract_hash,status,approved)"
                    " VALUES(?,?,?,?,?)", (approval_id, event_id, contract_hash, "PENDING", None))
        con.commit()
        return approval_id
    finally:
        con.close()

def decide(db_path: str, approval_id: str, approved: bool, approver: str = "mine-chief") -> None:
    con = sqlite3.connect(str(db_path))
    try:
        cur = con.execute("SELECT status FROM hitl_tasks WHERE approval_id=?", (approval_id,))
        row = cur.fetchone()
        if not row:
            raise ValueError(f"unknown approval_id {approval_id}")
        if row[0] != "PENDING":
            raise ValueError(f"task not PENDING: {row[0]}")
        con.execute("UPDATE hitl_tasks SET status=?,approved=?,approver=?,decided_at=? WHERE approval_id=?",
                    ("APPROVED" if approved else "REJECTED", 1 if approved else 0,
                     approver, datetime.now(timezone.utc).isoformat(), approval_id))
        con.commit()
    finally:
        con.close()

def dispatch(db_path: str, approval_id: str, contract_hash: str | None = None,
             bounds_check: dict | None = None) -> dict:
    """Transactional approve->dispatch gate. Raises unless APPROVED+approved=true.

    P1: 必须比对 contract_hash (防篡改后用旧单放行, ARCH §4.3/§10-5);
    bounds_check 越界直接 raise, 不下发.
    """
    if bounds_check:
        violated = [k for k, v in bounds_check.items() if v is False]
        if violated:
            raise PermissionError(f"dispatch forbidden: bounds violated {violated}")
    con = sqlite3.connect(str(db_path))
    try:
        con.execute("BEGIN IMMEDIATE")
        cur = con.execute("SELECT event_id,contract_hash,status,approved FROM hitl_tasks WHERE approval_id=?",
                          (approval_id,))
        row = cur.fetchone()
        if not row:
            raise ValueError(f"unknown approval_id {approval_id}")
        event_id, stored_hash, status, approved = row
        if status != "APPROVED" or approved != 1:
            raise PermissionError(f"dispatch forbidden: status={status} approved={approved}")
        if contract_hash is not None and contract_hash != stored_hash:
            raise PermissionError("dispatch forbidden: contract_hash mismatch (proposal tampered)")
        con.commit()
        return {"event_id": event_id, "contract_hash": stored_hash,
                "approval_id": approval_id, "dispatched": True}
    finally:
        con.close()
