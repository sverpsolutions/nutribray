"""Sample management, stage 1: sample request → approval → dispatch to customer, with full status history.
Customer feedback, sample QC and conversion to a purchase requisition come in later stages and move the same status."""
import os
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import access
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.routers.mfg_setup import ADMIN, _rows
from app.services import mfg_stock_service as stk
from app.services.auth_service import write_audit

router = APIRouter(prefix="/samples", tags=["samples"])
FILE_TYPES = (".png", ".jpg", ".jpeg", ".webp", ".pdf", ".doc", ".docx", ".xls", ".xlsx")


class item_in(BaseModel):
    sample_name: str = Field(min_length=2, max_length=200)
    description: Optional[str] = None
    category: Optional[str] = Field(None, max_length=100)
    product_id: Optional[int] = None
    qty: Decimal = Field(gt=0)
    uom: str = Field(min_length=1, max_length=20)
    cost: Optional[Decimal] = Field(None, ge=0)
    parameters: Optional[str] = None
    expected_spec: Optional[str] = None
    actual_spec: Optional[str] = None


class request_in(BaseModel):
    request_date: date
    department: Optional[str] = Field(None, max_length=60)
    outlet_id: Optional[int] = None
    requested_by: Optional[str] = Field(None, max_length=100)
    customer_id: Optional[int] = None
    supplier_id: Optional[int] = None
    purpose: str = Field(min_length=3, max_length=300)
    remarks: Optional[str] = None
    feedback_days: int = Field(2, ge=1, le=365)
    items: list[item_in] = Field(min_length=1)


class move_in(BaseModel):
    action: str = Field(pattern="^(submit|send|close)$")
    remarks: Optional[str] = Field(None, max_length=500)
    dispatch_date: Optional[date] = None


class note_in(BaseModel):
    remarks: Optional[str] = Field(None, max_length=500)
    send_back: bool = False


async def save_upload(file: UploadFile) -> str:
    """Image / PDF / Word / Excel up to 10 MB under uploads/samples; returns its URL path."""
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in FILE_TYPES:
        raise HTTPException(400, "Attach an image, PDF, Word or Excel file.")
    data = await file.read()
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(400, "File is larger than 10 MB.")
    os.makedirs("uploads/samples", exist_ok=True)
    name = f"smp_{datetime.now():%Y%m%d%H%M%S}_{uuid.uuid4().hex}{ext}"
    with open(os.path.join("uploads/samples", name), "wb") as fh:
        fh.write(data)
    return f"/uploads/samples/{name}"


async def _get(db, rid: int, lock: bool = False) -> dict:
    r = (await db.execute(text("SELECT * FROM smp_requests WHERE id = :i" + (" FOR UPDATE" if lock else "")), {"i": rid})).mappings().first()
    if not r:
        raise HTTPException(404, "Sample request not found.")
    access.check_outlet(r["outlet_id"])
    return dict(r)


async def _status(db, user, r: dict, status: str, remarks: Optional[str] = None):
    await db.execute(text("UPDATE smp_requests SET status = :s, updated_at = NOW() WHERE id = :i"), {"s": status, "i": r["id"]})
    await db.execute(text("INSERT INTO smp_status_history (request_id, status, remarks, user_id) VALUES (:i, :s, :r, :u)"),
                     {"i": r["id"], "s": status, "r": remarks, "u": user.user_id})
    await write_audit(db=db, module="samples", action=status.lower(), record_id=r["id"], record_no=r["request_no"],
                      description=f"{r['request_no']} → {status.replace('_', ' ').title()}" + (f": {remarks}" if remarks else ""),
                      user_id=user.user_id, user_name=user.username)


async def _save_items(db, rid: int, items: list[item_in]):
    await db.execute(text("DELETE FROM smp_items WHERE request_id = :i"), {"i": rid})
    for it in items:
        await db.execute(text("""INSERT INTO smp_items (request_id, sample_name, description, category, product_id, qty, uom, cost,
            parameters, expected_spec, actual_spec) VALUES (:request_id, :sample_name, :description, :category, :product_id, :qty, :uom,
            :cost, :parameters, :expected_spec, :actual_spec)"""), {"request_id": rid, **it.model_dump()})


@router.get("/lookups")
async def lookups(db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    days = (await db.execute(text("SELECT value FROM smp_settings WHERE key = 'default_feedback_days'"))).scalar()
    return {
        "default_feedback_days": int(days or 2),
        "customers": await _rows(db, "SELECT id, name FROM customers ORDER BY name LIMIT 2000"),
        "suppliers": await _rows(db, "SELECT id, name FROM suppliers ORDER BY name LIMIT 2000"),
        "outlets": await _rows(db, "SELECT id, outlet_name AS name FROM outlets ORDER BY outlet_name"),
        "units": await _rows(db, "SELECT unit_code AS code FROM unit_master WHERE is_active ORDER BY unit_code"),
        "categories": [r["name"] for r in await _rows(db, "SELECT name FROM item_categories UNION SELECT name FROM categories ORDER BY 1")],
        "departments": [r["name"] for r in await _rows(db, "SELECT name FROM roles WHERE slug LIKE 'dept_%' ORDER BY name")],
    }


@router.get("")
async def register(status: str = "", search: str = "", date_from: Optional[date] = None, date_to: Optional[date] = None,
                   db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    scope = access.allowed_outlets()
    rows = await _rows(db, """SELECT r.id, r.request_no, r.request_date, r.department, r.status, r.dispatch_date, r.feedback_due_date,
        r.requested_by, c.name AS customer, s.name AS supplier,
        (SELECT string_agg(i.sample_name, ', ' ORDER BY i.id) FROM smp_items i WHERE i.request_id = r.id) AS samples,
        (r.status = 'FEEDBACK_PENDING' AND r.feedback_due_date < CURRENT_DATE) AS overdue
        FROM smp_requests r LEFT JOIN customers c ON c.id = r.customer_id LEFT JOIN suppliers s ON s.id = r.supplier_id
        WHERE (:st = '' OR r.status = :st)
          AND (CAST(:f AS DATE) IS NULL OR r.request_date >= :f) AND (CAST(:t AS DATE) IS NULL OR r.request_date <= :t)
          AND (:q = '' OR r.request_no ILIKE :like OR c.name ILIKE :like OR s.name ILIKE :like
               OR EXISTS (SELECT 1 FROM smp_items i WHERE i.request_id = r.id AND i.sample_name ILIKE :like))
          AND (CAST(:sc AS INT[]) IS NULL OR r.outlet_id IS NULL OR r.outlet_id = ANY(:sc))
        ORDER BY r.id DESC LIMIT 500""",
        {"st": status, "q": search.strip(), "like": f"%{search.strip()}%", "f": date_from, "t": date_to,
         "sc": list(scope) if scope is not None else None})
    counts = {r["status"]: r["n"] for r in await _rows(db, "SELECT status, COUNT(*) AS n FROM smp_requests GROUP BY status")}
    return {"rows": rows, "counts": counts}


@router.get("/{rid}")
async def detail(rid: int, db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    await _get(db, rid)
    head = (await _rows(db, """SELECT r.*, c.name AS customer, s.name AS supplier, o.outlet_name AS outlet FROM smp_requests r
        LEFT JOIN customers c ON c.id = r.customer_id LEFT JOIN suppliers s ON s.id = r.supplier_id
        LEFT JOIN outlets o ON o.id = r.outlet_id WHERE r.id = :i""", {"i": rid}))[0]
    head["items"] = await _rows(db, """SELECT i.*, p.name AS product, p.item_code FROM smp_items i
        LEFT JOIN products p ON p.id = i.product_id WHERE i.request_id = :i ORDER BY i.id""", {"i": rid})
    head["history"] = await _rows(db, """SELECT h.status, h.remarks, h.created_at, u.username FROM smp_status_history h
        LEFT JOIN users u ON u.id = h.user_id WHERE h.request_id = :i ORDER BY h.id""", {"i": rid})
    head["files"] = await _rows(db, "SELECT id, filename, path FROM smp_attachments WHERE request_id = :i ORDER BY id", {"i": rid})
    return head


@router.post("")
async def create(b: request_in, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    access.check_outlet(b.outlet_id)
    no = await stk.next_doc(db, "SMP")
    head = b.model_dump(exclude={"items"})
    rid = (await db.execute(text("""INSERT INTO smp_requests (request_no, request_date, department, outlet_id, requested_by, customer_id,
        supplier_id, purpose, remarks, feedback_days, created_by) VALUES (:no, :request_date, :department, :outlet_id, :requested_by,
        :customer_id, :supplier_id, :purpose, :remarks, :feedback_days, :u) RETURNING id"""), {**head, "no": no, "u": user.user_id})).scalar()
    await _save_items(db, rid, b.items)
    await _status(db, user, {"id": rid, "request_no": no}, "DRAFT", "Created")
    await db.commit()
    return {"id": rid, "request_no": no}


@router.put("/{rid}")
async def update(rid: int, b: request_in, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    r = await _get(db, rid, lock=True)
    if r["status"] != "DRAFT":
        raise HTTPException(400, "Only a draft can be edited. Ask the approver to send it back.")
    access.check_outlet(b.outlet_id)
    await db.execute(text("""UPDATE smp_requests SET request_date = :request_date, department = :department, outlet_id = :outlet_id,
        requested_by = :requested_by, customer_id = :customer_id, supplier_id = :supplier_id, purpose = :purpose, remarks = :remarks,
        feedback_days = :feedback_days, updated_at = NOW() WHERE id = :i"""), {**b.model_dump(exclude={"items"}), "i": rid})
    await _save_items(db, rid, b.items)
    await write_audit(db=db, module="samples", action="edit", record_id=rid, record_no=r["request_no"],
                      description=f"{r['request_no']} edited", user_id=user.user_id, user_name=user.username)
    await db.commit()
    return {"id": rid, "request_no": r["request_no"]}


@router.post("/{rid}/move")
async def move(rid: int, b: move_in, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """submit: draft → pending approval · send: prepared → sent to customer, feedback clock starts · close."""
    r = await _get(db, rid, lock=True)
    need = {"submit": "DRAFT", "send": "PREPARED", "close": "FEEDBACK_PENDING"}[b.action]
    if r["status"] != need:
        raise HTTPException(400, f"{r['request_no']} is {r['status'].replace('_', ' ').lower()}; this step is not possible now.")
    if b.action == "submit":
        await _status(db, user, r, "PENDING_APPROVAL", b.remarks or "Submitted for approval")
    elif b.action == "send":
        sent = b.dispatch_date or date.today()
        if sent > date.today():
            raise HTTPException(400, "Dispatch date cannot be in the future.")
        due = sent + timedelta(days=r["feedback_days"])
        await db.execute(text("UPDATE smp_requests SET dispatch_date = :d, feedback_due_date = :due WHERE id = :i"), {"d": sent, "due": due, "i": rid})
        await _status(db, user, r, "SENT", b.remarks or f"Sent on {sent:%d-%m-%Y}")
        await _status(db, user, r, "FEEDBACK_PENDING", f"Feedback due {due:%d-%m-%Y}")
    else:
        if not (b.remarks or "").strip():
            raise HTTPException(400, "Give a reason for closing.")
        await _status(db, user, r, "CLOSED", b.remarks)
    await db.commit()
    return {"success": True}


@router.post("/{rid}/approve")
async def approve(rid: int, b: note_in, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Approver passes the request (sample gets prepared) or sends it back to draft. Never your own request."""
    r = await _get(db, rid, lock=True)
    if r["status"] != "PENDING_APPROVAL":
        raise HTTPException(400, f"{r['request_no']} is not waiting for approval.")
    if r["created_by"] == user.user_id and user.role not in ADMIN:
        raise HTTPException(403, "You cannot approve your own sample request.")
    if b.send_back:
        if not (b.remarks or "").strip():
            raise HTTPException(400, "Say what has to be corrected.")
        await _status(db, user, r, "DRAFT", f"Sent back: {b.remarks}")
    else:
        await _status(db, user, r, "PREPARED", b.remarks or "Approved; sample prepared")
    await db.commit()
    return {"success": True}


@router.post("/{rid}/cancel")
async def cancel(rid: int, b: note_in, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    r = await _get(db, rid, lock=True)
    if r["status"] in ("CLOSED", "CANCELLED"):
        raise HTTPException(400, f"{r['request_no']} is already {r['status'].lower()}.")
    if not (b.remarks or "").strip():
        raise HTTPException(400, "Give a reason for cancelling.")
    await _status(db, user, r, "CANCELLED", b.remarks)
    await db.commit()
    return {"success": True}


@router.post("/{rid}/files")
async def attach(rid: int, file: UploadFile = File(...), db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Sample photo or document, 10 MB max."""
    r = await _get(db, rid)
    if r["status"] == "CANCELLED":
        raise HTTPException(400, "This request is cancelled.")
    path = await save_upload(file)
    await db.execute(text("INSERT INTO smp_attachments (request_id, filename, path, uploaded_by) VALUES (:i, :f, :p, :u)"),
                     {"i": rid, "f": (file.filename or "file")[:200], "p": path, "u": user.user_id})
    await db.commit()
    return {"success": True, "path": path}
