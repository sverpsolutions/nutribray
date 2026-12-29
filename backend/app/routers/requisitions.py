"""Purchase requisition (stage 4): from an approved sample (or entered directly) → approval levels → Purchase Order.
The PO is a normal PO in the existing module, created as "pending approval", carrying the approved specification."""
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import access
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.purchase import po_header, po_item
from app.routers.mfg_setup import ADMIN, _rows
from app.routers.purchases import _log_audit, _next_po_no
from app.routers.sample_flow import settings
from app.routers.samples import _get as sample_get, _status as sample_status, save_upload
from app.routers import po_flow
from app.services import mfg_stock_service as stk
from app.services.auth_service import write_audit

router = APIRouter(tags=["requisitions"])

# (name, roles that may approve it); level 3 applies only above the amount set in Settings
LEVELS = [("Department", ("dept_orders", "dept_management", "manager")),
          ("Purchase Manager", ("dept_purchase", "purchase_manager")),
          ("Management", ("dept_management",))]


def levels_needed(total: Decimal, above: str) -> int:
    return 3 if above not in ("", None) and total > Decimal(above) else 2


class pr_item_in(BaseModel):
    smp_item_id: Optional[int] = None
    product_id: Optional[int] = None
    name: str = Field(min_length=2, max_length=200)
    qty: Decimal = Field(gt=0)
    uom: str = Field(min_length=1, max_length=20)
    rate: Decimal = Field(Decimal("0"), ge=0)
    spec: Optional[str] = None


class pr_in(BaseModel):
    pr_date: date
    smp_request_id: Optional[int] = None
    department: Optional[str] = Field(None, max_length=60)
    outlet_id: Optional[int] = None
    store_id: Optional[int] = None      # set = department indent: may be issued from stock instead of bought
    supplier_id: Optional[int] = None
    customer_id: Optional[int] = None
    priority: str = Field("NORMAL", pattern="^(LOW|NORMAL|HIGH|URGENT)$")
    required_date: Optional[date] = None
    remarks: Optional[str] = None
    attachment: Optional[str] = Field(None, max_length=300)
    items: list[pr_item_in] = Field(min_length=1)


class decision_in(BaseModel):
    approve: bool
    remarks: Optional[str] = Field(None, max_length=500)


async def _pr(db, pid: int, lock: bool = False) -> dict:
    r = (await db.execute(text("SELECT * FROM pr_headers WHERE id = :i" + (" FOR UPDATE" if lock else "")), {"i": pid})).mappings().first()
    if not r:
        raise HTTPException(404, "Requisition not found.")
    access.check_outlet(r["outlet_id"])
    return dict(r)


async def _log(db, user, pr: dict, level: int, name: str, decision: str, remarks: Optional[str]):
    await db.execute(text("INSERT INTO pr_approvals (pr_id, level, level_name, decision, remarks, user_id) VALUES (:p, :l, :n, :d, :r, :u)"),
                     {"p": pr["id"], "l": level, "n": name, "d": decision, "r": remarks, "u": user.user_id})
    await write_audit(db=db, module="requisition", action=decision.lower(), record_id=pr["id"], record_no=pr["pr_no"],
                      description=f"{pr['pr_no']} {name}: {decision.lower()}" + (f" — {remarks}" if remarks else ""),
                      user_id=user.user_id, user_name=user.username)


async def _save_items(db, pid: int, items: list[pr_item_in]) -> Decimal:
    await db.execute(text("DELETE FROM pr_items WHERE pr_id = :i"), {"i": pid})
    total = Decimal("0")
    for it in items:
        amount = (it.qty * it.rate).quantize(Decimal("0.01"))
        total += amount
        rev = None
        if it.smp_item_id:
            rev = (await db.execute(text("SELECT spec_revision FROM smp_items WHERE id = :i"), {"i": it.smp_item_id})).scalar()
        await db.execute(text("""INSERT INTO pr_items (pr_id, smp_item_id, product_id, name, qty, uom, rate, amount, spec, spec_revision)
            VALUES (:p, :smp_item_id, :product_id, :name, :qty, :uom, :rate, :a, :spec, :rev)"""),
            {**it.model_dump(), "p": pid, "a": amount, "rev": rev})
    await db.execute(text("UPDATE pr_headers SET total = :t WHERE id = :i"), {"t": total, "i": pid})
    return total


async def _approved_spec(db, item_id: int) -> str:
    """Text of what was approved: the written specification plus the QC readings that passed."""
    it = (await db.execute(text("SELECT expected_spec, parameters FROM smp_items WHERE id = :i"), {"i": item_id})).mappings().first()
    readings = await _rows(db, """SELECT x.parameter, x.expected, x.min_val, x.max_val, x.unit, x.actual FROM qc_results x
        WHERE x.inspection_id = (SELECT id FROM qc_inspections WHERE smp_item_id = :i AND result = 'PASS' ORDER BY id DESC LIMIT 1)
        ORDER BY x.id""", {"i": item_id})
    lines = [v for v in (it["expected_spec"], it["parameters"]) if v] if it else []
    for r in readings:
        limit = r["expected"] or " to ".join(f"{v:g}" for v in (r["min_val"], r["max_val"]) if v is not None)
        lines.append(f"{r['parameter']}: {limit or '—'} {r['unit'] or ''} (approved sample: {r['actual']})".strip())
    return "\n".join(lines)


@router.get("/requisitions")
async def list_prs(status: str = "", db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    scope = access.allowed_outlets()
    rows = await _rows(db, """SELECT h.id, h.pr_no, h.pr_date, h.status, h.level, h.total, h.priority, h.required_date, s.name AS supplier,
        r.request_no, p.po_no, u.username AS created_by_name,
        (SELECT string_agg(i.name, ', ' ORDER BY i.id) FROM pr_items i WHERE i.pr_id = h.id) AS items
        FROM pr_headers h LEFT JOIN suppliers s ON s.id = h.supplier_id LEFT JOIN smp_requests r ON r.id = h.smp_request_id
        LEFT JOIN po_headers p ON p.id = h.po_id LEFT JOIN users u ON u.id = h.created_by
        WHERE (:st = '' OR h.status = :st) AND (CAST(:sc AS INT[]) IS NULL OR h.outlet_id IS NULL OR h.outlet_id = ANY(:sc))
        ORDER BY h.id DESC LIMIT 500""", {"st": status, "sc": list(scope) if scope is not None else None})
    for r in rows:
        r["waiting_for"] = LEVELS[r["level"]][0] if r["status"] == "PENDING" else None
    ready = await _rows(db, """SELECT r.id, r.request_no, c.name AS customer, s.name AS supplier,
        (SELECT string_agg(i.sample_name, ', ' ORDER BY i.id) FROM smp_items i WHERE i.request_id = r.id) AS samples
        FROM smp_requests r LEFT JOIN customers c ON c.id = r.customer_id LEFT JOIN suppliers s ON s.id = r.supplier_id
        WHERE r.status = 'APPROVED_FOR_PURCHASE' ORDER BY r.id""")
    return {"rows": rows, "ready_samples": ready}


@router.get("/requisitions/po-tracking")
async def po_tracking(db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    """Sample → feedback/QC → PR → PO → received, one line per requisition."""
    return await _rows(db, """SELECT h.id, r.request_no, h.pr_no, h.status AS pr_status, s.name AS supplier, p.id AS po_id, p.po_no,
        p.approval_status AS po_approval, p.status AS po_status,
        (SELECT COALESCE(SUM(order_qty), 0) FROM po_items WHERE po_id = p.id) AS ordered,
        (SELECT COALESCE(SUM(received_qty), 0) FROM po_items WHERE po_id = p.id) AS received,
        (SELECT string_agg(g.purchase_no || ' (QC ' || lower(g.qc_status) || ')', ', ') FROM unit_wise_purchases g WHERE g.po_id = p.id) AS grns
        FROM pr_headers h LEFT JOIN smp_requests r ON r.id = h.smp_request_id LEFT JOIN suppliers s ON s.id = h.supplier_id
        LEFT JOIN po_headers p ON p.id = h.po_id ORDER BY h.id DESC LIMIT 500""")


@router.get("/requisitions/from-sample/{rid}")
async def from_sample(rid: int, db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    """Pre-filled requisition for an approved sample; nothing is saved yet."""
    r = await sample_get(db, rid)
    if r["status"] != "APPROVED_FOR_PURCHASE":
        raise HTTPException(400, "The sample needs both customer approval and QC pass before a requisition.")
    items = await _rows(db, "SELECT * FROM smp_items WHERE request_id = :i ORDER BY id", {"i": rid})
    return {"smp_request_id": rid, "request_no": r["request_no"], "department": r["department"], "outlet_id": r["outlet_id"],
            "supplier_id": r["supplier_id"], "customer_id": r["customer_id"],
            "items": [{"smp_item_id": i["id"], "product_id": i["product_id"], "name": i["sample_name"], "qty": i["qty"], "uom": i["uom"],
                       "rate": 0, "spec": await _approved_spec(db, i["id"])} for i in items]}


@router.post("/requisitions/files")
async def pr_file(file: UploadFile = File(...), _=Depends(get_current_user)):
    return {"path": await save_upload(file)}


@router.get("/requisitions/{pid}")
async def detail(pid: int, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    h = await _pr(db, pid)
    head = (await _rows(db, """SELECT h.*, s.name AS supplier, c.name AS customer, r.request_no, p.po_no, p.approval_status AS po_approval
        FROM pr_headers h LEFT JOIN suppliers s ON s.id = h.supplier_id LEFT JOIN customers c ON c.id = h.customer_id
        LEFT JOIN smp_requests r ON r.id = h.smp_request_id LEFT JOIN po_headers p ON p.id = h.po_id WHERE h.id = :i""", {"i": pid}))[0]
    head["items"] = await _rows(db, """SELECT i.*, p.name AS product, COALESCE((SELECT SUM(x.order_qty) FROM po_items x
            JOIN po_headers o ON o.id = x.po_id WHERE x.pr_item_id = i.id AND o.status <> 'cancelled'), 0) AS ordered_qty FROM pr_items i LEFT JOIN products p ON p.id = i.product_id
        WHERE i.pr_id = :i ORDER BY i.id""", {"i": pid})
    head["approvals"] = await _rows(db, """SELECT a.level_name, a.decision, a.remarks, a.created_at, u.username FROM pr_approvals a
        LEFT JOIN users u ON u.id = a.user_id WHERE a.pr_id = :i ORDER BY a.id""", {"i": pid})
    for i in head["items"]:
        i["pending"] = max(i["qty"] - i["issued_qty"] - i["ordered_qty"], 0)
        i["available"] = None
        if i["product_id"]:
            base = stk.d((await db.execute(text("""SELECT COALESCE(SUM(m.qty), 0) FROM mfg_stock m JOIN mfg_stores s ON s.id = m.store_id
                WHERE m.product_id = :p AND s.usable AND NOT s.is_wip AND s.id <> COALESCE(:own, 0)"""),
                {"p": i["product_id"], "own": head["store_id"]})).scalar())
            try:
                i["available"] = round(float(base / await stk.factor(db, i["product_id"], i["uom"])), 3)
            except HTTPException:       # unit with no conversion to the stock unit
                pass
    cfg = await settings(db)
    head["levels"] = [n for n, _ in LEVELS[:levels_needed(Decimal(str(head["total"])), cfg["pr_management_above"])]]
    head["can_approve"] = h["status"] == "PENDING" and _why_not(user, h, cfg) is None
    return head


def _why_not(user, h: dict, cfg: dict) -> Optional[str]:
    if user.role in ADMIN:
        return None
    name, roles = LEVELS[h["level"]]
    if user.role not in roles:
        return f"This requisition is waiting for {name} approval."
    if cfg["pr_segregation"] == "1" and h["created_by"] == user.user_id:
        return "You cannot approve your own requisition."
    return None


@router.post("/requisitions")
async def create(b: pr_in, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    access.check_outlet(b.outlet_id)
    sample = None
    if b.smp_request_id:
        sample = await sample_get(db, b.smp_request_id, lock=True)
        if sample["status"] != "APPROVED_FOR_PURCHASE":
            raise HTTPException(400, "The sample needs both customer approval and QC pass before a requisition.")
        own = set((await db.execute(text("SELECT id FROM smp_items WHERE request_id = :i"), {"i": b.smp_request_id})).scalars())
        if any(i.smp_item_id and i.smp_item_id not in own for i in b.items):
            raise HTTPException(400, "A line points to a sample from another request.")
    elif any(i.smp_item_id for i in b.items):
        raise HTTPException(400, "Sample lines sent without the sample request.")
    no = await stk.next_doc(db, "PR")
    pid = (await db.execute(text("""INSERT INTO pr_headers (pr_no, pr_date, smp_request_id, department, outlet_id, store_id, supplier_id, customer_id,
        priority, required_date, remarks, attachment, created_by) VALUES (:no, :pr_date, :smp_request_id, :department, :outlet_id, :store_id,
        :supplier_id, :customer_id, :priority, :required_date, :remarks, :attachment, :u) RETURNING id"""),
        {**b.model_dump(exclude={"items"}), "no": no, "u": user.user_id})).scalar()
    await _save_items(db, pid, b.items)
    await _log(db, user, {"id": pid, "pr_no": no}, 0, "Created", "CREATED", None)
    if sample:
        await sample_status(db, user, sample, "CONVERTED_TO_PR", f"Requisition {no}")
    await db.commit()
    return {"id": pid, "pr_no": no}


@router.put("/requisitions/{pid}")
async def update(pid: int, b: pr_in, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Any change sends the requisition back to draft, so changed quantity, rate or specification is approved again."""
    h = await _pr(db, pid, lock=True)
    if (await db.execute(text("SELECT 1 FROM po_headers WHERE pr_id = :i AND status <> 'cancelled'"), {"i": pid})).scalar():
        raise HTTPException(400, "A purchase order exists for this requisition. Cancel the PO first.")
    if (await db.execute(text("SELECT 1 FROM pr_items WHERE pr_id = :i AND issued_qty > 0"), {"i": pid})).scalar():
        raise HTTPException(400, "Material has already been issued against this indent; it cannot be changed.")
    access.check_outlet(b.outlet_id)
    await db.execute(text("""UPDATE pr_headers SET pr_date = :pr_date, department = :department, outlet_id = :outlet_id, store_id = :store_id, supplier_id = :supplier_id,
        customer_id = :customer_id, priority = :priority, required_date = :required_date, remarks = :remarks, attachment = :attachment,
        status = 'DRAFT', level = 0, po_id = NULL, updated_at = NOW() WHERE id = :i"""),
        {**b.model_dump(exclude={"items", "smp_request_id"}), "i": pid})
    await _save_items(db, pid, b.items)
    await _log(db, user, h, 0, "Edited", "EDITED", "Needs approval again" if h["status"] != "DRAFT" else None)
    await db.commit()
    return {"id": pid, "pr_no": h["pr_no"]}


@router.post("/requisitions/{pid}/submit")
async def submit(pid: int, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    h = await _pr(db, pid, lock=True)
    if h["status"] != "DRAFT":
        raise HTTPException(400, "Only a draft requisition can be submitted.")
    if not h["supplier_id"] and not h["store_id"]:
        raise HTTPException(400, "Choose the suggested supplier before submitting.")
    await db.execute(text("UPDATE pr_headers SET status = 'PENDING', level = 0, updated_at = NOW() WHERE id = :i"), {"i": pid})
    await _log(db, user, h, 0, "Submitted", "SUBMITTED", None)
    await db.commit()
    return {"success": True}


@router.post("/requisitions/{pid}/approve")
async def decide(pid: int, b: decision_in, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    h = await _pr(db, pid, lock=True)
    if h["status"] != "PENDING":
        raise HTTPException(400, "This requisition is not waiting for approval.")
    cfg = await settings(db)
    why = _why_not(user, h, cfg)
    if why:
        raise HTTPException(403, why)
    name = LEVELS[h["level"]][0]
    if not b.approve:
        if not (b.remarks or "").strip():
            raise HTTPException(400, "Give a reason for rejecting.")
        status, level = "REJECTED", h["level"]
    else:
        level = h["level"] + 1
        status = "APPROVED" if level >= levels_needed(h["total"], cfg["pr_management_above"]) else "PENDING"
    await db.execute(text("UPDATE pr_headers SET status = :s, level = :l, updated_at = NOW() WHERE id = :i"), {"s": status, "l": level, "i": pid})
    await _log(db, user, h, h["level"] + 1, name, "APPROVED" if b.approve else "REJECTED", b.remarks)
    await db.commit()
    return {"status": status}


class po_line_in(BaseModel):
    pr_item_id: int
    qty: Decimal = Field(gt=0)


class po_plant_in(BaseModel):
    plant_id: int
    supplier_id: Optional[int] = None
    lines: Optional[list[po_line_in]] = None      # none = everything still pending


@router.post("/purchases/po/from-pr/{pid}")
async def to_po(pid: int, b: po_plant_in, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    h = await _pr(db, pid, lock=True)
    if h["status"] not in ("APPROVED", "CONVERTED"):
        raise HTTPException(400, "Only an approved requisition can become a purchase order.")
    supplier = b.supplier_id or h["supplier_id"]
    if not supplier:
        raise HTTPException(400, "Choose the supplier for this purchase order.")
    items = await _rows(db, """SELECT i.*, COALESCE(p.gst_percent, 0) AS gst, i.qty - i.issued_qty - COALESCE((SELECT SUM(x.order_qty)
            FROM po_items x JOIN po_headers o ON o.id = x.po_id WHERE x.pr_item_id = i.id AND o.status <> 'cancelled'), 0) AS pending FROM pr_items i LEFT JOIN products p ON p.id = i.product_id
        WHERE i.pr_id = :i ORDER BY i.id""", {"i": pid})
    want = {l.pr_item_id: l.qty for l in b.lines} if b.lines is not None else {i["id"]: stk.d(i["pending"]) for i in items}
    if set(want) - {i["id"] for i in items}:
        raise HTTPException(400, "A line is not on this requisition.")
    for i in items:
        if want.get(i["id"], 0) > stk.d(i["pending"]):
            raise HTTPException(400, f"'{i['name']}': only {max(stk.d(i['pending']), Decimal(0)).normalize():f} {i['uom']} is pending.")
    left = any(stk.d(i["pending"]) - max(want.get(i["id"], Decimal(0)), Decimal(0)) > 0 for i in items)
    items = [i for i in items if want.get(i["id"], 0) > 0]
    if not items:
        raise HTTPException(400, "Nothing is pending to order on this requisition.")
    missing = [i["name"] for i in items if not i["product_id"]]
    if missing:
        raise HTTPException(400, f"Create these in Item Master and pick them on the requisition first: {', '.join(missing)}")
    if any(i["rate"] <= 0 for i in items):
        raise HTTPException(400, "Enter a rate on every line first.")
    await access.check_products(db, [i["product_id"] for i in items])
    sample_no = (await db.execute(text("SELECT request_no FROM smp_requests WHERE id = :i"), {"i": h["smp_request_id"]})).scalar()
    po = po_header(po_no=await _next_po_no(db), supplier_id=supplier, outlet_id=h["outlet_id"], po_date=date.today(),
                   expected_date=h["required_date"], status="pending_approval", approval_status="pending_approval", created_by=user.user_id,
                   notes=f"From requisition {h['pr_no']}" + (f", sample {sample_no}" if sample_no else ""))
    db.add(po)
    await db.flush()
    total = Decimal("0")
    lines = []
    for i in items:
        qty, rate, gst = want[i["id"]], stk.d(i["rate"]), stk.d(i["gst"])
        amt = (qty * rate).quantize(Decimal("0.01"))
        line_total = (amt * (1 + gst / 100)).quantize(Decimal("0.01"))
        total += line_total
        li = po_item(po_id=po.id, product_id=i["product_id"], qty=qty, order_qty=qty, rate=rate, gst_percent=gst, amount=amt, total=line_total)
        db.add(li)
        lines.append((li, i))
    po.total_amount = total
    await db.flush()
    for li, i in lines:
        await db.execute(text("UPDATE po_items SET pr_item_id = :p, spec_snapshot = :s, spec_revision = :r WHERE id = :i"),
                         {"p": i["id"], "s": i["spec"], "r": i["spec_revision"], "i": li.id})
    await db.execute(text("UPDATE po_headers SET pr_id = :p WHERE id = :i"), {"p": pid, "i": po.id})
    await po_flow.set_plant(db, po.id, b.plant_id)
    await po_flow.history(db, {"id": po.id, "po_no": po.po_no, "revision_no": 0}, "SUBMITTED", user)
    await db.execute(text("UPDATE pr_headers SET status = :st, po_id = :po, updated_at = NOW() WHERE id = :i"),
                     {"st": "APPROVED" if left else "CONVERTED", "po": po.id, "i": pid})
    await _log_audit(db, po.id, "PO Created", f"From requisition {h['pr_no']}", new_status="pending_approval", user_id=user.user_id)
    await _log(db, user, h, 0, "Purchase order", "CONVERTED", po.po_no)
    await db.commit()
    return {"po_id": po.id, "po_no": po.po_no}
