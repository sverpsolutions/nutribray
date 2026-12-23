"""Delivery plants, three-level PO approval with revisions, vendor share links, sample / pilot-lot POs, PO notifications.

PO approval: draft → pending_approval (level 1 Purchase → 2 Plant Head → 3 Management) → approved.
rejected / returned go back to the preparer, who edits and submits again. An approved PO changes only through revise().
"""
import json
import secrets
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import access
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.routers.mfg_setup import ADMIN, _rows
from app.services import mfg_stock_service as stk
from app.services import po_email_service
from app.services.auth_service import write_audit

router = APIRouter()
LEVELS = {1: ("Purchase", "approve_purchase"), 2: ("Plant Head", "approve_plant"), 3: ("Management", "approve_mgmt")}
PO_TYPES = ("REGULAR", "SAMPLE", "PILOT")
RESULTS = ("PENDING", "UNDER_TRIAL", "PASSED", "FAILED", "RETRIAL", "APPROVED_REGULAR")
SHARE_DAYS = 30


async def has(db, user, slug: str) -> bool:
    return user.role in ADMIN or slug in await access.effective_permissions(db, user.user_id, user.role, None)


async def need(db, user, slug: str, why: str):
    if not await has(db, user, slug):
        raise HTTPException(403, f"Access denied: {why}")


async def _po(db, po_id: int, lock: bool = False) -> dict:
    h = (await db.execute(text("SELECT * FROM po_headers WHERE id = :i" + (" FOR UPDATE" if lock else "")), {"i": po_id})).mappings().first()
    if not h:
        raise HTTPException(404, "PO not found")
    access.check_outlet(h["outlet_id"])
    return dict(h)


async def levels_for(db, po_type: str) -> list[int]:
    """Regular and pilot POs always need all three; sample POs follow Settings (all three unless reduced)."""
    if po_type != "SAMPLE":
        return [1, 2, 3]
    v = (await db.execute(text("SELECT value FROM smp_settings WHERE key = 'sample_po_levels'"))).scalar()
    return sorted({int(x) for x in (v or "").split(",") if x.strip() in ("1", "2", "3")}) or [1, 2, 3]


async def history(db, po: dict, action: str, user, remarks: Optional[str] = None, level: Optional[int] = None, snapshot=None):
    await db.execute(text("""INSERT INTO po_approvals (po_id, revision_no, level, level_name, action, remarks, user_id, user_name, snapshot)
        VALUES (:p, :r, :l, :n, :a, :m, :u, (SELECT name FROM users WHERE id = :u), CAST(:s AS JSONB))"""),
        {"p": po["id"], "r": po["revision_no"], "l": level, "n": LEVELS[level][0] if level else None, "a": action, "m": remarks,
         "u": user.user_id, "s": json.dumps(snapshot, default=str) if snapshot else None})
    await db.execute(text("INSERT INTO po_audit_log (po_id, action, description, created_by, created_at) VALUES (:p, :a, :d, :u, NOW())"),
                     {"p": po["id"], "a": f"{LEVELS[level][0] + ': ' if level else ''}{action.title()}"[:50], "d": remarks or "", "u": user.user_id})
    await write_audit(db=db, module="purchase_order", action=action.lower(), record_id=po["id"], record_no=po["po_no"],
                      description=f"PO {po['po_no']} {action.lower()}" + (f" at {LEVELS[level][0]}" if level else "") + (f": {remarks}" if remarks else ""),
                      user_id=user.user_id, user_name=user.username)


# ── plants ───────────────────────────────────────────────────────────────────
class plant_in(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    address: str = Field(min_length=5, max_length=500)
    gstin: str = Field(min_length=15, max_length=15)
    is_active: bool = True


@router.get("/plants")
async def plants(db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    return await _rows(db, "SELECT id, name, address, gstin, is_active FROM plants ORDER BY id")


async def _save_plant(db, user, b: plant_in, pid: Optional[int]):
    if user.role not in ADMIN:
        raise HTTPException(403, "Only an administrator can change Plant Master.")
    p = {**b.model_dump(), "name": b.name.strip(), "gstin": b.gstin.upper(), "i": pid}
    if (await db.execute(text("SELECT 1 FROM plants WHERE LOWER(name) = LOWER(:name) AND id IS DISTINCT FROM CAST(:i AS INT)"), p)).first():
        raise HTTPException(400, "A plant with this name already exists.")
    if pid:
        if not (await db.execute(text("UPDATE plants SET name = :name, address = :address, gstin = :gstin, is_active = :is_active WHERE id = :i RETURNING id"), p)).first():
            raise HTTPException(404, "Plant not found.")
    else:
        pid = (await db.execute(text("INSERT INTO plants (name, address, gstin, is_active) VALUES (:name, :address, :gstin, :is_active) RETURNING id"), p)).scalar()
    await write_audit(db=db, module="settings", action="plant_saved", record_id=pid, record_no=p["name"],
                      description=f"Plant {p['name']} saved", user_id=user.user_id, user_name=user.username)
    await db.commit()
    return {"id": pid}


@router.post("/plants")
async def add_plant(b: plant_in, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return await _save_plant(db, user, b, None)


@router.put("/plants/{pid}")
async def edit_plant(pid: int, b: plant_in, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return await _save_plant(db, user, b, pid)


async def set_plant(db, po_id: int, plant_id: int):
    """Copy the plant's current name, address and GSTIN onto the PO."""
    if not (await db.execute(text("""UPDATE po_headers h SET plant_id = p.id, plant_name = p.name, plant_address = p.address, company_gstin = p.gstin
            FROM plants p WHERE h.id = :h AND p.id = :p AND p.is_active RETURNING h.id"""), {"h": po_id, "p": plant_id})).first():
        raise HTTPException(400, "Choose an active delivery plant.")


# ── sample / pilot details captured with the PO ──────────────────────────────
class trial_in(BaseModel):
    smp_request_id: Optional[int] = None
    title: Optional[str] = Field(None, max_length=200)
    purpose: Optional[str] = None
    requested_by: Optional[str] = Field(None, max_length=100)
    parameters: Optional[str] = None
    qc_requirements: Optional[str] = None
    feedback_due_date: Optional[date] = None
    is_paid: bool = True
    sample_cost: Optional[Decimal] = None
    remarks: Optional[str] = None


async def save_trial(db, po_id: int, po_type: str, t: Optional[trial_in]):
    if po_type not in PO_TYPES:
        raise HTTPException(400, "Unknown PO type.")
    old_ref = (await db.execute(text("SELECT ref_no FROM po_trials WHERE po_id = :p"), {"p": po_id})).scalar()
    t = t or trial_in()
    if po_type == "REGULAR" and not t.smp_request_id:
        await db.execute(text("DELETE FROM po_trials WHERE po_id = :p"), {"p": po_id})
        return
    if po_type != "REGULAR" and not (t.purpose or "").strip():
        raise HTTPException(400, "Enter the purpose of the sample / trial.")
    if t.smp_request_id:
        st = (await db.execute(text("SELECT status FROM smp_requests WHERE id = :i FOR UPDATE"), {"i": t.smp_request_id})).scalar()
        if not st or st in ("CANCELLED", "CLOSED"):
            raise HTTPException(400, "That sample request is not open.")
        if po_type == "SAMPLE":
            dup = (await db.execute(text("""SELECT h.po_no FROM po_trials x JOIN po_headers h ON h.id = x.po_id WHERE x.smp_request_id = :s
                AND h.po_type = 'SAMPLE' AND h.status <> 'cancelled' AND h.id <> :p LIMIT 1"""), {"s": t.smp_request_id, "p": po_id})).scalar()
            if dup:
                raise HTTPException(400, f"This sample request already has sample PO {dup}.")
    ref = old_ref or (await stk.next_doc(db, "TRL" if po_type == "PILOT" else "SPO") if po_type != "REGULAR" else None)
    data = t.model_dump()
    cols = list(data)
    await db.execute(text(f"""INSERT INTO po_trials (po_id, ref_no, {", ".join(cols)}) VALUES (:p, :ref, {", ".join(":" + c for c in cols)})
        ON CONFLICT (po_id) DO UPDATE SET ref_no = :ref, {", ".join(f"{c} = :{c}" for c in cols)}"""), {"p": po_id, "ref": ref, **data})


# ── approval ─────────────────────────────────────────────────────────────────
async def submit_po(db, po_id: int, user):
    h = await _po(db, po_id, lock=True)
    if h["approval_status"] not in ("draft", "rejected", "returned"):
        raise HTTPException(400, f"PO {h['po_no']} cannot be submitted: it is {h['approval_status'].replace('_', ' ')}.")
    if not h["plant_id"]:
        raise HTTPException(400, "Choose the Delivery Plant before submitting.")
    if not (await db.execute(text("SELECT 1 FROM po_items WHERE po_id = :i LIMIT 1"), {"i": po_id})).first():
        raise HTTPException(400, "Add at least one item.")
    if (await db.execute(text("SELECT 1 FROM po_items WHERE po_id = :i AND COALESCE(NULLIF(order_qty, 0), qty, 0) <= 0 LIMIT 1"), {"i": po_id})).first():
        raise HTTPException(400, "Enter the order quantity for every item before submitting.")
    level = (await levels_for(db, h["po_type"]))[0]
    await db.execute(text("""UPDATE po_headers SET status = 'pending_approval', approval_status = 'pending_approval', approval_level = :l,
        reject_reason = NULL, updated_at = NOW() WHERE id = :i OR parent_po_id = :i"""), {"l": level, "i": po_id})
    await history(db, h, "SUBMITTED", user)


async def decide_po(db, po_id: int, user, status: str, remarks: Optional[str]) -> str:
    """Approve / reject / return the PO at its current level, or cancel it. Returns the new approval_status."""
    h = await _po(db, po_id, lock=True)
    remarks = (remarks or "").strip() or None
    if status == "cancelled":
        await need(db, user, "purchase_order.cancel", "you cannot cancel purchase orders.")
        if (await db.execute(text("SELECT 1 FROM po_items WHERE po_id = :i AND received_qty > 0 LIMIT 1"), {"i": po_id})).first():
            raise HTTPException(400, "Material has already been received on this PO; it cannot be cancelled.")
        await db.execute(text("""UPDATE po_headers SET status = 'cancelled', approval_status = 'cancelled', reject_reason = :m, updated_at = NOW()
            WHERE id = :i OR parent_po_id = :i"""), {"m": remarks, "i": po_id})
        await revoke_links(db, po_id)
        await history(db, h, "CANCELLED", user, remarks)
        return "cancelled"
    if status not in ("approved", "rejected", "returned"):
        raise HTTPException(400, "Unknown action.")
    if h["approval_status"] != "pending_approval":
        raise HTTPException(400, f"PO {h['po_no']} is not waiting for approval.")
    level = h["approval_level"]
    name, perm = LEVELS[level]
    await need(db, user, f"purchase_order.{perm}", f"this PO is waiting for {name} approval.")
    if status != "approved" and not remarks:
        raise HTTPException(400, "Give the reason for rejecting or returning the PO.")
    if status == "approved":
        later = [x for x in await levels_for(db, h["po_type"]) if x > level]
        if later:
            await db.execute(text("UPDATE po_headers SET approval_level = :l, updated_at = NOW() WHERE id = :i OR parent_po_id = :i"), {"l": later[0], "i": po_id})
        else:
            await db.execute(text("""UPDATE po_headers SET status = 'approved', approval_status = 'approved', approved_by = :u, approved_at = NOW(),
                approval_remarks = :m, updated_at = NOW() WHERE id = :i OR parent_po_id = :i"""), {"u": user.user_id, "m": remarks, "i": po_id})
        await history(db, h, "APPROVED", user, remarks, level)
        return "pending_approval" if later else "approved"
    await db.execute(text("""UPDATE po_headers SET status = :s, approval_status = :s, reject_reason = :m, updated_at = NOW()
        WHERE id = :i OR parent_po_id = :i"""), {"s": status, "m": remarks, "i": po_id})
    await history(db, h, status.upper(), user, remarks, level)
    return status


class reason_in(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


@router.post("/purchases/po/{po_id}/submit")
async def submit(po_id: int, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    await need(db, user, "purchase_order.create", "you cannot submit purchase orders.")
    await submit_po(db, po_id, user)
    await db.commit()
    return {"success": True}


@router.post("/purchases/po/{po_id}/revise")
async def revise(po_id: int, b: reason_in, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Reopen an approved PO as a new revision. The approved version is kept; approval starts again from level 1."""
    await need(db, user, "purchase_order.edit", "you cannot revise purchase orders.")
    h = await _po(db, po_id, lock=True)
    if h["approval_status"] != "approved":
        raise HTTPException(400, "Only an approved PO is revised. A draft or returned PO can be edited directly.")
    items = await _rows(db, "SELECT product_id, order_qty, rate, gst_percent, total, received_qty FROM po_items WHERE po_id = :i ORDER BY id", {"i": po_id})
    if any(i["received_qty"] for i in items):
        raise HTTPException(400, "Material has already been received on this PO. Raise a new PO for the change.")
    await history(db, h, "REVISED", user, b.reason, snapshot={"header": h, "items": items})
    await db.execute(text("""UPDATE po_headers SET status = 'draft', approval_status = 'draft', approval_level = 1, approved_by = NULL,
        approved_at = NULL, revision_no = revision_no + 1, updated_at = NOW() WHERE id = :i OR parent_po_id = :i"""), {"i": po_id})
    await revoke_links(db, po_id)
    await db.execute(text("UPDATE po_email_outbox SET status = 'FAILED', last_error = 'PO was revised' WHERE po_id = :i AND status IN ('QUEUED','RETRY')"), {"i": po_id})
    await db.commit()
    return {"success": True}


@router.get("/purchases/po-approvals")
async def approval_queue(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """The pending dashboard: every PO waiting, at which level, and whether this user may act on it."""
    mine = [n for n, (_, p) in LEVELS.items() if await has(db, user, f"purchase_order.{p}")]
    params: dict = {}
    rows = await _rows(db, f"""SELECT h.id, h.po_no, h.po_date, h.po_type, h.plant_name, h.total_amount, h.approval_level, h.revision_no,
        s.name AS vendor, u.name AS created_by_name, h.updated_at FROM po_headers h JOIN suppliers s ON s.id = h.supplier_id
        LEFT JOIN users u ON u.id = h.created_by WHERE h.approval_status = 'pending_approval' AND h.parent_po_id IS NULL
        {access.outlet_filter("h.outlet_id", params)} ORDER BY h.id""", params)
    for r in rows:
        r["level_name"] = LEVELS[r["approval_level"]][0]
        r["mine"] = r["approval_level"] in mine
    done = await _rows(db, """SELECT a.po_id, h.po_no, a.level_name, a.action, a.remarks, a.created_at FROM po_approvals a
        JOIN po_headers h ON h.id = a.po_id WHERE a.user_id = :u AND a.level IS NOT NULL ORDER BY a.id DESC LIMIT 50""", {"u": user.user_id})
    return {"rows": rows, "my_levels": mine, "levels": {n: v[0] for n, v in LEVELS.items()}, "done": done}


@router.get("/po-notifications")
async def notifications(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Header bell: POs waiting for this user, and approvals / rejections / returns for the purchase team."""
    if not await has(db, user, "purchase_order.view"):
        return []
    out = []
    q = await approval_queue(db, user)
    mine = [r for r in q["rows"] if r["mine"]]
    if mine:
        out.append({"id": f"wait-{len(mine)}-{mine[-1]['id']}", "kind": "waiting", "title": f"{len(mine)} PO(s) waiting for your approval",
                    "desc": ", ".join(r["po_no"] for r in mine[:4]), "at": mine[-1]["updated_at"], "path": "/purchases/po-approvals"})
    if await has(db, user, "purchase_order.create"):
        for a in await _rows(db, """SELECT a.id, a.po_id, h.po_no, a.action, a.level_name, a.user_name, a.remarks, a.created_at, h.approval_status
                FROM po_approvals a JOIN po_headers h ON h.id = a.po_id WHERE a.created_at > NOW() - INTERVAL '7 days' AND (a.action IN ('REJECTED','RETURNED')
                OR (a.action = 'APPROVED' AND h.approval_status = 'approved' AND a.id = (SELECT MAX(id) FROM po_approvals WHERE po_id = a.po_id AND action = 'APPROVED')))
                ORDER BY a.id DESC LIMIT 10"""):
            out.append({"id": f"a{a['id']}", "kind": a["action"].lower(), "title": f"PO {a['po_no']} {a['action'].lower()}",
                        "desc": f"{a['level_name']} · {a['user_name'] or ''}" + (f": {a['remarks']}" if a["remarks"] else ""),
                        "at": a["created_at"], "path": f"/purchases/po/{a['po_id']}"})
    late = [t for t in await trials(db, user) if t["feedback_state"] == "OVERDUE"]
    if late:
        out.append({"id": f"late-{len(late)}-{late[0]['id']}", "kind": "overdue", "title": f"{len(late)} sample / pilot feedback overdue",
                    "desc": ", ".join(t["ref_no"] for t in late[:4]), "at": late[0]["feedback_due_date"], "path": "/purchases/po-approvals"})
    return out


@router.get("/po-trials")
async def trials(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Sample and pilot-lot register: result, and whether feedback is pending or overdue."""
    await need(db, user, "purchase_order.view", "you cannot view purchase orders.")
    params: dict = {}
    return await _rows(db, f"""SELECT h.id, h.po_no, h.po_type, t.ref_no, r.request_no, t.title, s.name AS vendor, h.plant_name, h.approval_status,
        t.result, t.feedback_due_date, t.feedback_date,
        CASE WHEN t.result IN ('PASSED','FAILED','APPROVED_REGULAR') THEN 'DONE' WHEN t.feedback_due_date < CURRENT_DATE THEN 'OVERDUE' ELSE 'PENDING' END AS feedback_state
        FROM po_trials t JOIN po_headers h ON h.id = t.po_id JOIN suppliers s ON s.id = h.supplier_id LEFT JOIN smp_requests r ON r.id = t.smp_request_id
        WHERE t.ref_no IS NOT NULL AND h.status <> 'cancelled' {access.outlet_filter("h.outlet_id", params)} ORDER BY h.id DESC LIMIT 300""", params)


# ── PO screen: everything beyond the old PO detail ───────────────────────────
async def _trial_stock(db, ref_no: Optional[str]):
    if not ref_no:
        return []
    return await _rows(db, """SELECT m.product_id, p.name AS item, m.batch_no, m.brand_id, m.qty, p.unit FROM mfg_stock m
        JOIN mfg_stores s ON s.id = m.store_id AND s.kind = 'TRIAL' JOIN products p ON p.id = m.product_id
        WHERE m.qty > 0 AND (m.batch_no = :r OR m.batch_no LIKE :r || '/%') ORDER BY p.name""", {"r": ref_no})


@router.get("/purchases/po/{po_id}/flow")
async def flow(po_id: int, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    await need(db, user, "purchase_order.view", "you cannot view purchase orders.")
    h = await _po(db, po_id)
    levels = await levels_for(db, h["po_type"])
    pending = h["approval_status"] == "pending_approval"
    trial = (await _rows(db, """SELECT t.*, r.request_no FROM po_trials t LEFT JOIN smp_requests r ON r.id = t.smp_request_id WHERE t.po_id = :i""", {"i": po_id}) or [None])[0]
    received = (await db.execute(text("SELECT COALESCE(SUM(received_qty), 0) FROM po_items WHERE po_id = :i"), {"i": po_id})).scalar()
    consumed = await _rows(db, """SELECT p.name AS item, t.batch_no, t.qty, t.remarks, t.posted_at AS created_at, t.txn_type FROM mfg_stock_txns t
        JOIN products p ON p.id = t.product_id WHERE t.ref_type = 'po_trial' AND t.ref_id = :i ORDER BY t.id""", {"i": po_id}) if trial else []
    return {
        "po_type": h["po_type"], "plant_id": h["plant_id"], "plant_name": h["plant_name"], "plant_address": h["plant_address"],
        "company_gstin": h["company_gstin"], "revision_no": h["revision_no"], "approval_status": h["approval_status"],
        "level": h["approval_level"] if pending else None, "levels": [{"level": n, "name": LEVELS[n][0]} for n in levels],
        "can_approve": pending and await has(db, user, f"purchase_order.{LEVELS[h['approval_level']][1]}"),
        "can_submit": h["approval_status"] in ("draft", "rejected", "returned") and await has(db, user, "purchase_order.create"),
        "can_revise": h["approval_status"] == "approved" and not received and await has(db, user, "purchase_order.edit"),
        "can_share": h["approval_status"] == "approved" and await has(db, user, "purchase_order.email"),
        "can_evaluate": await has(db, user, "mfg_qc.approve"),
        "history": await _rows(db, """SELECT revision_no, level_name, action, remarks, user_name, created_at FROM po_approvals
                                      WHERE po_id = :i ORDER BY id""", {"i": po_id}),
        "comms": await _rows(db, """SELECT c.channel, c.to_addr, c.action, c.created_at, u.name AS user_name FROM po_comm_log c
                                    LEFT JOIN users u ON u.id = c.user_id WHERE c.po_id = :i ORDER BY c.id DESC""", {"i": po_id}),
        "link_active": bool((await db.execute(text("SELECT 1 FROM po_share_links WHERE po_id = :i AND revoked_at IS NULL AND expires_at > NOW()"), {"i": po_id})).first()),
        "trial": trial, "trial_stock": await _trial_stock(db, trial and trial["ref_no"]), "consumed": consumed,
    }


# ── WhatsApp / share link ────────────────────────────────────────────────────
async def revoke_links(db, po_id: int):
    await db.execute(text("UPDATE po_share_links SET revoked_at = NOW() WHERE po_id = :i AND revoked_at IS NULL"), {"i": po_id})


@router.post("/purchases/po/{po_id}/share")
async def share(po_id: int, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """A secure link to this PO's PDF and the WhatsApp message that carries it. Opening WhatsApp is not delivery."""
    await need(db, user, "purchase_order.email", "you cannot send purchase orders to vendors.")
    h = await _po(db, po_id, lock=True)
    if h["approval_status"] != "approved":
        raise HTTPException(400, "Only an approved PO can be shared with the vendor.")
    s = (await db.execute(text("SELECT name, whatsapp_no, phone FROM suppliers WHERE id = :i"), {"i": h["supplier_id"]})).mappings().first()
    token = (await db.execute(text("""SELECT token FROM po_share_links WHERE po_id = :i AND revoked_at IS NULL AND expires_at > NOW()
        ORDER BY id DESC LIMIT 1"""), {"i": po_id})).scalar()
    if not token:
        token = secrets.token_urlsafe(32)
        await db.execute(text("INSERT INTO po_share_links (po_id, token, created_by, expires_at) VALUES (:p, :t, :u, :e)"),
                         {"p": po_id, "t": token, "u": user.user_id, "e": datetime.now() + timedelta(days=SHARE_DAYS)})
    number = "".join(ch for ch in (s["whatsapp_no"] or s["phone"] or "") if ch.isdigit())
    if len(number) == 10:
        number = "91" + number
    message = "\n".join(x for x in (
        f"Dear {s['name']},", f"Purchase Order {h['po_no']}" + (f" (revision {h['revision_no']})" if h["revision_no"] else ""),
        f"PO date: {h['po_date']:%d-%m-%Y}", f"Delivery plant: {h['plant_name'] or '-'}", h["plant_address"], f"Our GSTIN: {h['company_gstin'] or '-'}",
        f"Expected delivery: {h['expected_date']:%d-%m-%Y}" if h["expected_date"] else None) if x)
    await db.execute(text("INSERT INTO po_comm_log (po_id, channel, to_addr, action, user_id) VALUES (:p, 'WHATSAPP', :t, :a, :u)"),
                     {"p": po_id, "t": number or None, "a": "Message prepared and link shared (delivery not confirmed)", "u": user.user_id})
    await db.commit()
    return {"token": token, "number": number, "message": message, "expires_days": SHARE_DAYS}


@router.post("/purchases/po/{po_id}/share/revoke")
async def revoke(po_id: int, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    await need(db, user, "purchase_order.email", "you cannot manage vendor links.")
    await _po(db, po_id)
    await revoke_links(db, po_id)
    await db.execute(text("INSERT INTO po_comm_log (po_id, channel, action, user_id) VALUES (:p, 'LINK', 'Vendor link revoked', :u)"), {"p": po_id, "u": user.user_id})
    await db.commit()
    return {"success": True}


@router.get("/po-share/{token}")
async def shared_pdf(token: str, db: AsyncSession = Depends(get_db)):
    """Public by design: the unguessable token is the key. Serves only the vendor's PDF of one approved PO."""
    r = (await db.execute(text("""SELECT l.id, l.po_id, h.po_no FROM po_share_links l JOIN po_headers h ON h.id = l.po_id
        WHERE l.token = :t AND l.revoked_at IS NULL AND l.expires_at > NOW() AND h.approval_status = 'approved'"""), {"t": token})).mappings().first()
    if not r:
        raise HTTPException(404, "This link has expired or was withdrawn. Please ask us for a new one.")
    pdf = po_email_service.build_pdf(await po_email_service.po_data(db, r["po_id"]))
    await db.execute(text("UPDATE po_share_links SET views = views + 1, last_viewed_at = NOW() WHERE id = :i"), {"i": r["id"]})
    await db.commit()
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{r["po_no"]}.pdf"',
                                                               "Cache-Control": "no-store", "X-Robots-Tag": "noindex"})


# ── sample / pilot evaluation and stock ──────────────────────────────────────
class evaluate_in(BaseModel):
    result: str
    feedback: Optional[str] = None
    feedback_date: Optional[date] = None


class trial_move_in(BaseModel):
    product_id: int
    batch_no: str
    brand_id: int = 0
    qty: Decimal = Field(gt=0)
    to_store_id: Optional[int] = None
    remarks: str = Field(min_length=3, max_length=300)


async def _trial(db, po_id: int) -> dict:
    await _po(db, po_id, lock=True)
    t = (await db.execute(text("SELECT * FROM po_trials WHERE po_id = :i"), {"i": po_id})).mappings().first()
    if not t or not t["ref_no"]:
        raise HTTPException(400, "This is not a sample or pilot lot PO.")
    return dict(t)


@router.post("/po-trials/{po_id}/result")
async def trial_result(po_id: int, b: evaluate_in, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    await need(db, user, "mfg_qc.approve", "only QC records the trial result.")
    t = await _trial(db, po_id)
    if b.result not in RESULTS:
        raise HTTPException(400, "Unknown result.")
    if b.result in ("PASSED", "FAILED", "RETRIAL", "APPROVED_REGULAR") and not (b.feedback or "").strip():
        raise HTTPException(400, "Enter the evaluation feedback.")
    await db.execute(text("""UPDATE po_trials SET result = :r, feedback = COALESCE(:f, feedback), feedback_date = COALESCE(:d, feedback_date, CURRENT_DATE),
        result_by = :u, result_at = NOW() WHERE po_id = :i"""), {"r": b.result, "f": b.feedback, "d": b.feedback_date, "u": user.user_id, "i": po_id})
    await write_audit(db=db, module="purchase_order", action="trial_result", record_id=po_id, record_no=t["ref_no"],
                      description=f"{t['ref_no']}: {b.result}" + (f" — {b.feedback}" if b.feedback else ""), user_id=user.user_id, user_name=user.username)
    await db.commit()
    return {"success": True}


async def _trial_move(db, user, po_id: int, b: trial_move_in, txn: str, to_store: Optional[int]):
    t = await _trial(db, po_id)
    if not (b.batch_no == t["ref_no"] or b.batch_no.startswith(t["ref_no"] + "/")):
        raise HTTPException(400, "That batch does not belong to this trial.")
    store = (await db.execute(text("SELECT id FROM mfg_stores WHERE kind = 'TRIAL' AND is_active ORDER BY id LIMIT 1"))).scalar()
    await stk.post(db, txn_type=txn, product_id=b.product_id, qty_base=b.qty, from_store=store, to_store=to_store, user_id=user.user_id,
                   batch_no=b.batch_no, brand_id=b.brand_id, ref_type="po_trial", ref_id=po_id, ref_no=t["ref_no"], remarks=b.remarks)
    return t


@router.post("/po-trials/{po_id}/consume")
async def trial_consume(po_id: int, b: trial_move_in, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    await need(db, user, "mfg_qc.approve", "only QC records trial consumption.")
    await _trial_move(db, user, po_id, b, "TRIAL_CONSUME", None)
    await db.execute(text("UPDATE po_trials SET result = 'UNDER_TRIAL' WHERE po_id = :i AND result = 'PENDING'"), {"i": po_id})
    await db.commit()
    return {"success": True}


@router.post("/po-trials/{po_id}/release")
async def trial_release(po_id: int, b: trial_move_in, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """QC releases sample / pilot stock into regular stock, only after it passed."""
    await need(db, user, "mfg_qc.approve", "only authorised QC personnel release sample stock.")
    t = await _trial(db, po_id)
    if t["result"] not in ("PASSED", "APPROVED_REGULAR"):
        raise HTTPException(400, "Record the result as Passed or Approved for Regular Purchase before releasing the stock.")
    kind = (await db.execute(text("SELECT kind FROM mfg_stores WHERE id = :s AND is_active"), {"s": b.to_store_id})).scalar()
    if kind not in ("RAW", "PACKAGING", "PLAIN_TIN", "PRINTED"):
        raise HTTPException(400, "Release into the Raw Material, Packaging, Plain Tin or Printed Tin store.")
    await _trial_move(db, user, po_id, b, "TRIAL_RELEASE", b.to_store_id)
    await db.commit()
    return {"success": True}


# ── vendor contact used on POs ───────────────────────────────────────────────
class vendor_contact_in(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    contact_name: Optional[str] = Field(None, max_length=100)
    email: Optional[str] = Field(None, max_length=100)
    phone: str = Field(min_length=6, max_length=20)
    whatsapp_no: Optional[str] = Field(None, max_length=20)
    gst_number: Optional[str] = Field(None, max_length=20)
    address: Optional[str] = None
    payment_terms: Optional[str] = None
    delivery_terms: Optional[str] = None


@router.get("/suppliers/{sid}/contact")
async def vendor_contact(sid: int, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    await need(db, user, "suppliers.view", "you cannot view vendors.")
    r = await _rows(db, """SELECT s.name, s.contact_name, s.email, s.phone, s.whatsapp_no, s.gst_number, s.address, t.payment_terms, t.delivery_terms
        FROM suppliers s LEFT JOIN supplier_po_terms t ON t.supplier_id = s.id WHERE s.id = :i""", {"i": sid})
    if not r:
        raise HTTPException(404, "Vendor not found.")
    return r[0]


@router.put("/suppliers/{sid}/contact")
async def save_vendor_contact(sid: int, b: vendor_contact_in, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    await need(db, user, "suppliers.edit", "you cannot edit vendors.")
    if b.email and not po_email_service.valid_emails(b.email):
        raise HTTPException(400, "Enter a valid e-mail address.")
    wa = "".join(ch for ch in (b.whatsapp_no or "") if ch.isdigit())
    if b.whatsapp_no and not (b.whatsapp_no.strip().startswith("+") and 11 <= len(wa) <= 15):
        raise HTTPException(400, "Enter the WhatsApp number with country code, for example +919876543210.")
    p = {**b.model_dump(), "whatsapp_no": "+" + wa if wa else None, "i": sid}
    if not (await db.execute(text("""UPDATE suppliers SET name = :name, contact_name = :contact_name, email = :email, phone = :phone, whatsapp_no = :whatsapp_no,
            gst_number = :gst_number, address = :address, updated_at = NOW() WHERE id = :i RETURNING id"""), p)).first():
        raise HTTPException(404, "Vendor not found.")
    if not (await db.execute(text("UPDATE supplier_po_terms SET payment_terms = :payment_terms, delivery_terms = :delivery_terms WHERE supplier_id = :i RETURNING supplier_id"), p)).first():
        from app.models.purchase import supplier_po_terms
        db.add(supplier_po_terms(supplier_id=sid, payment_terms=b.payment_terms, delivery_terms=b.delivery_terms))
    await write_audit(db=db, module="suppliers", action="contact_saved", record_id=sid, record_no=b.name,
                      description=f"Vendor contact updated for {b.name}", user_id=user.user_id, user_name=user.username)
    await db.commit()
    return {"success": True}
