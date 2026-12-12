"""Sample management stages 2, 3 and 6: customer feedback, sample QC, dashboard, reports and settings.
Included before routers/samples.py so that /samples/feedback etc. are not read as /samples/{id}."""
from datetime import date, timedelta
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
from app.routers.samples import _get, _status, save_upload
from app.services import mfg_stock_service as stk
from app.services import qc_rules
from app.services.auth_service import write_audit

router = APIRouter(tags=["sample flow"])
MANAGERS = ADMIN + ("manager",)


async def _advance(db, user, r: dict, note: str):
    items = [(i["feedback_status"], i["qc_status"]) for i in
             await _rows(db, "SELECT feedback_status, qc_status FROM smp_items WHERE request_id = :i", {"i": r["id"]})]
    new = qc_rules.sample_status(items, r["dispatch_date"] is not None)
    if new != r["status"]:
        await _status(db, user, r, new, note)


# ── customer feedback ─────────────────────────────────────────────────────────
@router.get("/samples/{rid}/evaluation")
async def evaluation(rid: int, db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    """Everything the printed Sample Evaluation / Feedback Form shows, one form per sample item. Blank = fill by hand."""
    r = await _get(db, rid)
    head = (await _rows(db, """SELECT r.request_no, r.request_date, r.purpose, r.requested_by, r.status, c.name AS customer, s.name AS supplier,
        concat_ws(', ', s.address, s.city, s.state, s.pincode) AS supplier_address, u.username AS created_by
        FROM smp_requests r LEFT JOIN customers c ON c.id = r.customer_id LEFT JOIN suppliers s ON s.id = r.supplier_id
        LEFT JOIN users u ON u.id = r.created_by WHERE r.id = :i""", {"i": rid}))[0]
    forms = []
    for it in await _rows(db, """SELECT i.id, i.sample_name, i.qty, i.uom, i.cost, i.expected_spec, i.parameters, i.spec_revision, p.item_code
                                 FROM smp_items i LEFT JOIN products p ON p.id = i.product_id WHERE i.request_id = :i ORDER BY i.id""", {"i": rid}):
        qc = (await _rows(db, "SELECT id, result, remarks, inspection_date FROM qc_inspections WHERE smp_item_id = :i ORDER BY id DESC LIMIT 1", {"i": it["id"]}) or [None])[0]
        fb = (await _rows(db, "SELECT decision, feedback, feedback_date FROM smp_feedback WHERE item_id = :i ORDER BY id DESC LIMIT 1", {"i": it["id"]}) or [None])[0]
        rows = await _rows(db, "SELECT parameter, unit, expected, min_val, max_val, actual, result FROM qc_results WHERE inspection_id = :i ORDER BY id",
                           {"i": qc["id"]}) if qc else []
        forms.append({**it, "qc_result": qc and qc["result"], "qc_remarks": qc and qc["remarks"], "qc_date": qc and qc["inspection_date"],
                      "decision": fb and fb["decision"], "feedback": fb and fb["feedback"], "feedback_date": fb and fb["feedback_date"], "tests": rows})
    return {**head, "forms": forms}


@router.get("/samples/feedback")
async def feedback_list(db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    pending = await _rows(db, """SELECT i.id AS item_id, i.sample_name, i.qty, i.uom, r.id AS request_id, r.request_no, c.name AS customer,
        r.dispatch_date, r.feedback_due_date, (r.feedback_due_date < CURRENT_DATE) AS overdue,
        (SELECT COUNT(*) FROM smp_feedback f WHERE f.item_id = i.id) AS rounds
        FROM smp_items i JOIN smp_requests r ON r.id = i.request_id LEFT JOIN customers c ON c.id = r.customer_id
        WHERE i.feedback_status = 'PENDING' AND r.dispatch_date IS NOT NULL AND r.status IN ('FEEDBACK_PENDING', 'QC_PENDING', 'QC_REJECTED')
        ORDER BY r.feedback_due_date, r.id, i.id""")
    done = await _rows(db, """SELECT f.id, f.round, f.decision, f.feedback_date, f.contact_person, f.feedback, f.remarks, f.attachment,
        i.sample_name, r.id AS request_id, r.request_no, c.name AS customer, u.username
        FROM smp_feedback f JOIN smp_items i ON i.id = f.item_id JOIN smp_requests r ON r.id = f.request_id
        LEFT JOIN customers c ON c.id = r.customer_id LEFT JOIN users u ON u.id = f.entered_by ORDER BY f.id DESC LIMIT 300""")
    return {"pending": pending, "done": done}


class feedback_in(BaseModel):
    item_id: int
    decision: str = Field(pattern="^(APPROVED|REJECTED|MODIFICATION_REQUIRED)$")
    feedback_date: date
    contact_person: Optional[str] = Field(None, max_length=100)
    feedback: str = Field(min_length=3)
    remarks: Optional[str] = None
    attachment: Optional[str] = Field(None, max_length=300)


@router.post("/samples/{rid}/feedback")
async def add_feedback(rid: int, b: feedback_in, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    r = await _get(db, rid, lock=True)
    if r["dispatch_date"] is None or r["status"] not in ("FEEDBACK_PENDING", "QC_PENDING", "QC_REJECTED"):
        raise HTTPException(400, "Feedback can be entered only after the sample is sent to the customer.")
    it = (await db.execute(text("SELECT * FROM smp_items WHERE id = :i AND request_id = :r"), {"i": b.item_id, "r": rid})).mappings().first()
    if not it:
        raise HTTPException(404, "Sample item not found in this request.")
    if it["feedback_status"] != "PENDING":
        raise HTTPException(400, "Feedback for this sample is already recorded. Send a new round if it has to change.")
    if b.feedback_date > date.today() or b.feedback_date < r["dispatch_date"]:
        raise HTTPException(400, "Feedback date must be between the dispatch date and today.")
    n = (await db.execute(text("SELECT COUNT(*) FROM smp_feedback WHERE item_id = :i"), {"i": b.item_id})).scalar() + 1
    await db.execute(text("""INSERT INTO smp_feedback (request_id, item_id, round, decision, feedback_date, contact_person, feedback, remarks,
        attachment, entered_by) VALUES (:r, :item_id, :n, :decision, :feedback_date, :contact_person, :feedback, :remarks, :attachment, :u)"""),
        {**b.model_dump(), "r": rid, "n": n, "u": user.user_id})
    await db.execute(text("UPDATE smp_items SET feedback_status = :s WHERE id = :i"), {"s": b.decision, "i": b.item_id})
    await _advance(db, user, r, f"Customer feedback on {it['sample_name']}: {b.decision.replace('_', ' ').lower()}")
    await db.commit()
    return {"success": True}


class resend_in(BaseModel):
    dispatch_date: date
    changes: str = Field(min_length=3, max_length=500)


@router.post("/samples/{rid}/resend")
async def resend(rid: int, b: resend_in, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Modified sample goes out again: new revision, fresh feedback and QC for whatever did not pass."""
    r = await _get(db, rid, lock=True)
    if r["status"] not in ("MODIFICATION_REQUIRED", "QC_REJECTED"):
        raise HTTPException(400, "Only a sample that needs modification or failed QC can be sent again.")
    if b.dispatch_date > date.today():
        raise HTTPException(400, "Dispatch date cannot be in the future.")
    # a changed sample is a new specification: customer and QC both look again
    await db.execute(text("""UPDATE smp_items SET spec_revision = spec_revision + 1, feedback_status = 'PENDING', qc_status = 'PENDING'
        WHERE request_id = :i AND (feedback_status <> 'APPROVED' OR qc_status = 'FAILED')"""), {"i": rid})
    due = b.dispatch_date + timedelta(days=r["feedback_days"])
    await db.execute(text("UPDATE smp_requests SET dispatch_date = :d, feedback_due_date = :due WHERE id = :i"),
                     {"d": b.dispatch_date, "due": due, "i": rid})
    await _status(db, user, r, "SENT", f"Modified sample sent: {b.changes}")
    await _status(db, user, {**r, "status": "SENT"}, "FEEDBACK_PENDING", f"Feedback due {due:%d-%m-%Y}")
    await db.commit()
    return {"success": True}


# ── sample QC ─────────────────────────────────────────────────────────────────
QC_OPEN = ("PREPARED", "FEEDBACK_PENDING", "QC_PENDING", "QC_REJECTED")


@router.get("/samples/qc/queue")
async def qc_queue(db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    pending = await _rows(db, f"""SELECT i.id AS item_id, i.sample_name, i.qty, i.uom, i.parameters, i.expected_spec, i.qc_status,
        i.feedback_status, i.spec_revision, r.id AS request_id, r.request_no, r.status, c.name AS customer
        FROM smp_items i JOIN smp_requests r ON r.id = i.request_id LEFT JOIN customers c ON c.id = r.customer_id
        WHERE i.qc_status <> 'PASSED' AND r.status IN {QC_OPEN} ORDER BY r.id, i.id""")
    done = await _rows(db, """SELECT q.id, q.inspection_no, q.inspection_date, q.inspection_type, q.attempt, q.result, q.remarks, q.attachment,
        i.sample_name, r.request_no, u.username,
        (SELECT string_agg(x.parameter || ': ' || x.actual || ' (' || x.result || ')', ', ' ORDER BY x.id) FROM qc_results x WHERE x.inspection_id = q.id) AS details
        FROM qc_inspections q JOIN smp_items i ON i.id = q.smp_item_id JOIN smp_requests r ON r.id = i.request_id
        LEFT JOIN users u ON u.id = q.inspector_id WHERE q.source = 'SAMPLE' ORDER BY q.id DESC LIMIT 300""")
    return {"pending": pending, "done": done}


@router.get("/samples/qc/parameters")
async def qc_parameters(db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    return await _rows(db, "SELECT * FROM qc_parameters WHERE is_active ORDER BY name")


class inspection_in(BaseModel):
    inspection_date: date
    inspection_type: Optional[str] = Field(None, max_length=60)
    remarks: str = Field(min_length=3)
    attachment: Optional[str] = Field(None, max_length=300)
    results: list[qc_rules.result_in] = Field(min_length=1)


@router.post("/samples/qc/items/{item_id}")
async def inspect(item_id: int, b: inspection_in, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    it = (await db.execute(text("SELECT * FROM smp_items WHERE id = :i"), {"i": item_id})).mappings().first()
    if not it:
        raise HTTPException(404, "Sample item not found.")
    r = await _get(db, it["request_id"], lock=True)
    if r["status"] not in QC_OPEN:
        raise HTTPException(400, f"{r['request_no']} is {r['status'].replace('_', ' ').lower()}; QC is not open for it.")
    if it["qc_status"] == "PASSED":
        raise HTTPException(400, "This sample has already passed QC.")
    if it["qc_status"] == "FAILED" and user.role not in MANAGERS:
        raise HTTPException(403, "This sample failed QC. Only a manager or administrator can reinspect it.")
    attempt = (await db.execute(text("SELECT COUNT(*) FROM qc_inspections WHERE smp_item_id = :i"), {"i": item_id})).scalar() + 1
    no = await stk.next_doc(db, "SQC")
    result = await qc_rules.save_inspection(db, inspection_no=no, source="SAMPLE", results=b.results, user_id=user.user_id,
                                            inspection_date=b.inspection_date, smp_item_id=item_id, attempt=attempt,
                                            inspection_type=b.inspection_type, remarks=b.remarks, attachment=b.attachment)
    await db.execute(text("UPDATE smp_items SET qc_status = :s WHERE id = :i"), {"s": "PASSED" if result == "PASS" else "FAILED", "i": item_id})
    await _advance(db, user, r, f"QC {no} {it['sample_name']}: {'passed' if result == 'PASS' else 'failed'}")
    await db.commit()
    return {"inspection_no": no, "result": result}


@router.post("/samples/qc/files")
async def qc_file(file: UploadFile = File(...), _=Depends(get_current_user)):
    """QC photo or report (sample QC and incoming QC)."""
    return {"path": await save_upload(file)}


# ── dashboard and reports ─────────────────────────────────────────────────────
@router.get("/samples/dashboard")
async def dashboard(db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    one = (await _rows(db, """SELECT
        (SELECT COUNT(*) FROM smp_requests WHERE status = 'PENDING_APPROVAL') AS sample_approval,
        (SELECT COUNT(*) FROM smp_requests WHERE status = 'FEEDBACK_PENDING') AS feedback_pending,
        (SELECT COUNT(*) FROM smp_requests WHERE status = 'FEEDBACK_PENDING' AND feedback_due_date < CURRENT_DATE) AS feedback_overdue,
        (SELECT COUNT(*) FROM smp_items i JOIN smp_requests r ON r.id = i.request_id WHERE i.qc_status = 'PENDING'
            AND r.status IN ('PREPARED','FEEDBACK_PENDING','QC_PENDING')) AS sample_qc_pending,
        (SELECT COUNT(*) FROM smp_requests WHERE status = 'APPROVED_FOR_PURCHASE') AS ready_for_pr,
        (SELECT COUNT(*) FROM pr_headers WHERE status = 'PENDING') AS pr_approval,
        (SELECT COUNT(*) FROM pr_headers WHERE status = 'APPROVED') AS pr_to_po,
        (SELECT COUNT(*) FROM unit_wise_purchase_items pi JOIN unit_wise_purchases p ON p.id = pi.purchase_id
            WHERE pi.qc_status = 'PENDING' AND p.status <> 'draft') AS grn_qc_pending,
        (SELECT COUNT(*) FROM mfg_stock m JOIN mfg_stores s ON s.id = m.store_id WHERE s.kind = 'REJECTED' AND m.qty > 0) AS rejected_lines,
        (SELECT COUNT(*) FROM temperature_checks WHERE result = 'FAIL' AND created_at > NOW() - INTERVAL '30 days') AS temperature_fails"""))[0]
    by_status = await _rows(db, "SELECT status, COUNT(*) AS n FROM smp_requests GROUP BY status ORDER BY n DESC")
    overdue = await _rows(db, """SELECT r.id, r.request_no, c.name AS customer, r.feedback_due_date, CURRENT_DATE - r.feedback_due_date AS days_late,
        (SELECT string_agg(i.sample_name, ', ') FROM smp_items i WHERE i.request_id = r.id) AS samples
        FROM smp_requests r LEFT JOIN customers c ON c.id = r.customer_id
        WHERE r.status = 'FEEDBACK_PENDING' AND r.feedback_due_date < CURRENT_DATE ORDER BY r.feedback_due_date LIMIT 50""")
    return {"counts": one, "by_status": by_status, "overdue": overdue}


# key -> (title, SQL). Every column alias is the heading shown and exported.
REPORTS = {
    "samples": ("Sample register", """SELECT r.request_no AS "Request", r.request_date AS "Date", i.sample_name AS "Sample", i.qty AS "Qty", i.uom AS "UOM",
        c.name AS "Customer", s.name AS "Supplier", r.status AS "Status", i.feedback_status AS "Feedback", i.qc_status AS "QC"
        FROM smp_items i JOIN smp_requests r ON r.id = i.request_id LEFT JOIN customers c ON c.id = r.customer_id
        LEFT JOIN suppliers s ON s.id = r.supplier_id WHERE r.request_date BETWEEN :f AND :t ORDER BY r.id DESC"""),
    "pending_feedback": ("Pending customer feedback", """SELECT r.request_no AS "Request", i.sample_name AS "Sample", c.name AS "Customer",
        r.dispatch_date AS "Sent", r.feedback_due_date AS "Due", GREATEST(CURRENT_DATE - r.feedback_due_date, 0) AS "Days late"
        FROM smp_items i JOIN smp_requests r ON r.id = i.request_id LEFT JOIN customers c ON c.id = r.customer_id
        WHERE i.feedback_status = 'PENDING' AND r.status IN ('FEEDBACK_PENDING','QC_PENDING') AND r.dispatch_date BETWEEN :f AND :t
        ORDER BY r.feedback_due_date"""),
    "requisitions": ("Purchase requisitions", """SELECT h.pr_no AS "PR", h.pr_date AS "Date", r.request_no AS "Sample request", s.name AS "Supplier",
        h.total AS "Amount", h.priority AS "Priority", h.status AS "Status", p.po_no AS "PO"
        FROM pr_headers h LEFT JOIN smp_requests r ON r.id = h.smp_request_id LEFT JOIN suppliers s ON s.id = h.supplier_id
        LEFT JOIN po_headers p ON p.id = h.po_id WHERE h.pr_date BETWEEN :f AND :t ORDER BY h.id DESC"""),
    "sample_qc": ("Sample QC", """SELECT q.inspection_no AS "Inspection", q.inspection_date AS "Date", r.request_no AS "Request", i.sample_name AS "Sample",
        q.attempt AS "Attempt", q.result AS "Result", u.username AS "Inspector", q.remarks AS "Remarks"
        FROM qc_inspections q JOIN smp_items i ON i.id = q.smp_item_id JOIN smp_requests r ON r.id = i.request_id
        LEFT JOIN users u ON u.id = q.inspector_id WHERE q.source = 'SAMPLE' AND q.inspection_date BETWEEN :f AND :t ORDER BY q.id DESC"""),
    "purchase_qc": ("Purchase (GRN) QC", """SELECT p.purchase_no AS "GRN", p.invoice_date AS "Invoice date", s.name AS "Supplier", pr.name AS "Item",
        pi.qty + COALESCE(pi.free_qty, 0) AS "Received", pi.accepted_qty AS "Accepted", pi.rejected_qty AS "Rejected", pi.unit AS "UOM",
        pi.qc_status AS "QC", pi.inspection_reference AS "Inspection", pi.coa_attachment AS "COA"
        FROM unit_wise_purchase_items pi JOIN unit_wise_purchases p ON p.id = pi.purchase_id JOIN products pr ON pr.id = pi.product_id
        LEFT JOIN suppliers s ON s.id = p.supplier_id WHERE p.status <> 'draft' AND p.invoice_date BETWEEN :f AND :t ORDER BY p.id DESC"""),
    "temperature": ("Temperature checks", """SELECT CAST(t.created_at AS DATE) AS "Date", p.purchase_no AS "GRN", s.name AS "Supplier", pr.name AS "Item",
        t.min_c AS "Min °C", t.max_c AS "Max °C", t.actual_c AS "Actual °C", t.result AS "Result", u.username AS "Checked by", t.remarks AS "Remarks"
        FROM temperature_checks t JOIN unit_wise_purchase_items pi ON pi.id = t.purchase_item_id JOIN unit_wise_purchases p ON p.id = pi.purchase_id
        JOIN products pr ON pr.id = t.product_id LEFT JOIN suppliers s ON s.id = p.supplier_id LEFT JOIN users u ON u.id = t.checked_by
        WHERE CAST(t.created_at AS DATE) BETWEEN :f AND :t ORDER BY t.id DESC"""),
}
QC_REPORTS = ("sample_qc", "purchase_qc", "temperature")


async def _report(db, key: str, date_from: Optional[date], date_to: Optional[date]):
    title, sql = REPORTS[key]
    return {"title": title, "rows": await _rows(db, sql + " LIMIT 2000", {"f": date_from or date(2000, 1, 1), "t": date_to or date(2100, 1, 1)})}


@router.get("/samples/reports/{key}")
async def sample_report(key: str, date_from: Optional[date] = None, date_to: Optional[date] = None,
                        db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    if key not in REPORTS or key in QC_REPORTS:
        raise HTTPException(404, "Unknown report.")
    return await _report(db, key, date_from, date_to)


@router.get("/samples/qc/reports/{key}")
async def qc_report(key: str, date_from: Optional[date] = None, date_to: Optional[date] = None,
                    db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    if key not in QC_REPORTS:
        raise HTTPException(404, "Unknown report.")
    return await _report(db, key, date_from, date_to)


@router.get("/samples/qc/stock")
async def qc_stock(kind: str = "QC", db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    """What is sitting in Quarantine or Rejected right now, with the GRN it came in on."""
    if kind not in ("QC", "REJECTED"):
        raise HTTPException(400, "kind must be QC or REJECTED")
    return await _rows(db, """SELECT p.name AS item, p.item_code, m.batch_no, m.qty, p.unit, s.name AS store, m.updated_at,
        (SELECT t.ref_no FROM mfg_stock_txns t WHERE t.to_store_id = m.store_id AND t.product_id = m.product_id AND t.batch_no = m.batch_no
            ORDER BY t.id DESC LIMIT 1) AS last_ref
        FROM mfg_stock m JOIN mfg_stores s ON s.id = m.store_id JOIN products p ON p.id = m.product_id
        WHERE s.kind = :k AND m.qty > 0 ORDER BY m.updated_at DESC""", {"k": kind})


# ── settings and masters ──────────────────────────────────────────────────────
SETTING_KEYS = ("default_feedback_days", "pr_management_above", "pr_segregation")
DEFAULTS = {"default_feedback_days": "2", "pr_management_above": "", "pr_segregation": "1"}


async def settings(db) -> dict:
    saved = {r["key"]: r["value"] for r in await _rows(db, "SELECT key, value FROM smp_settings")}
    return {**DEFAULTS, **saved}


@router.get("/samples/settings")
async def get_settings(db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    return {"settings": await settings(db),
            "parameters": await _rows(db, "SELECT * FROM qc_parameters WHERE is_active ORDER BY name"),
            "temperatures": await _rows(db, "SELECT id, name, min_c, max_c FROM temperature_category_master WHERE is_active ORDER BY name")}


def _manager(user):
    if user.role not in MANAGERS:
        raise HTTPException(403, "Only a manager or administrator can change these settings.")


class settings_in(BaseModel):
    default_feedback_days: int = Field(ge=1, le=365)
    pr_management_above: Optional[Decimal] = Field(None, ge=0)
    pr_segregation: bool


@router.put("/samples/settings")
async def put_settings(b: settings_in, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    _manager(user)
    vals = {"default_feedback_days": str(b.default_feedback_days),
            "pr_management_above": "" if b.pr_management_above is None else str(b.pr_management_above),
            "pr_segregation": "1" if b.pr_segregation else "0"}
    for k, v in vals.items():
        await db.execute(text("INSERT INTO smp_settings (key, value) VALUES (:k, :v) ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value"),
                         {"k": k, "v": v})
    await write_audit(db=db, module="samples", action="settings", record_id=0, record_no="settings", description=f"Settings: {vals}",
                      user_id=user.user_id, user_name=user.username)
    await db.commit()
    return {"success": True}


class parameter_in(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    ptype: str
    unit: Optional[str] = Field(None, max_length=20)
    options: Optional[str] = Field(None, max_length=300)
    expected: Optional[str] = Field(None, max_length=100)
    min_val: Optional[Decimal] = None
    max_val: Optional[Decimal] = None
    is_active: bool = True


@router.put("/samples/settings/parameters")
async def save_parameter(b: parameter_in, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Add a parameter, or update the one with the same name (is_active = false removes it from pick lists)."""
    _manager(user)
    if b.ptype not in qc_rules.PARAM_TYPES:
        raise HTTPException(400, "Unknown parameter type.")
    if b.min_val is not None and b.max_val is not None and b.min_val > b.max_val:
        raise HTTPException(400, "Minimum is more than maximum.")
    await db.execute(text("""INSERT INTO qc_parameters (name, ptype, unit, options, expected, min_val, max_val, is_active)
        VALUES (:name, :ptype, :unit, :options, :expected, :min_val, :max_val, :is_active)
        ON CONFLICT (name) DO UPDATE SET ptype = EXCLUDED.ptype, unit = EXCLUDED.unit, options = EXCLUDED.options,
        expected = EXCLUDED.expected, min_val = EXCLUDED.min_val, max_val = EXCLUDED.max_val, is_active = EXCLUDED.is_active"""), b.model_dump())
    await db.commit()
    return {"success": True}


class temperature_in(BaseModel):
    min_c: Optional[Decimal] = None
    max_c: Optional[Decimal] = None


@router.put("/samples/settings/temperatures/{cid}")
async def save_temperature(cid: int, b: temperature_in, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    _manager(user)
    if b.min_c is not None and b.max_c is not None and b.min_c > b.max_c:
        raise HTTPException(400, "Minimum is more than maximum.")
    await db.execute(text("UPDATE temperature_category_master SET min_c = :a, max_c = :b WHERE id = :i"), {"a": b.min_c, "b": b.max_c, "i": cid})
    await db.commit()
    return {"success": True}
