"""Store desk: issue against department indents, maintenance / general issue, returns, stock adjustments, bin locations.
Every quantity moves through mfg_stock_service, so the plant ledger stays the only stock record."""
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.routers.mfg_setup import ADMIN, _audit, _not_own, _rows, _scope
from app.services import mfg_stock_service as stk

router = APIRouter(prefix="/manufacturing/store-desk", tags=["store desk"])
PURPOSES = {"ISSUE": ("MAINTENANCE", "GENERAL", "SAMPLE"), "RETURN": ("RETURN",), "ADJUST": ("DAMAGE", "EXPIRY", "COUNT_DIFFERENCE", "OTHER")}
ZERO = Decimal("0")

# oldest expiry first, then the batch that arrived first
BATCHES = """SELECT m.batch_no, m.brand_id, m.qty - COALESCE((SELECT SUM(r.qty) FROM mfg_fg_reservations r WHERE r.store_id = m.store_id
        AND r.product_id = m.product_id AND r.batch_no = m.batch_no AND r.brand_id = m.brand_id), 0) AS free, d.expiry_date
    FROM mfg_stock m LEFT JOIN mfg_batch_dates d ON d.product_id = m.product_id AND d.batch_no = m.batch_no
    WHERE m.store_id = :s AND m.product_id = :p AND m.qty > 0
    ORDER BY d.expiry_date NULLS LAST, (SELECT MIN(t.id) FROM mfg_stock_txns t WHERE t.to_store_id = m.store_id
        AND t.product_id = m.product_id AND t.batch_no = m.batch_no), m.batch_no"""


async def _own_store(db, user, store_id: int):
    sc = await _scope(db, user)
    if sc is not None and store_id not in sc:
        raise HTTPException(403, "You do not have access to that department.")
    s = (await db.execute(text("SELECT kind, usable FROM mfg_stores WHERE id = :s AND is_active"), {"s": store_id})).first()
    if not s:
        raise HTTPException(404, "Store not found.")
    return s


async def _check_free(db, store_id: int, product_id: int, batch_no: str, brand_id: int, base: Decimal):
    """Stock promised to a customer order cannot be issued or written off."""
    free = next((stk.d(r["free"]) for r in await _rows(db, BATCHES, {"s": store_id, "p": product_id})
                 if r["batch_no"] == batch_no and r["brand_id"] == brand_id), ZERO)
    if base > free:
        it = await stk.item(db, product_id)
        raise HTTPException(400, f"Only {max(free, ZERO).normalize():f} {it['unit']} of '{it['name']}'"
                                 f"{f' (batch {batch_no})' if batch_no else ''} is free in this store.")


@router.get("/batches")
async def batches(store_id: int, product_id: int, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    await _own_store(db, user, store_id)
    return await _rows(db, BATCHES, {"s": store_id, "p": product_id})


# ── department indents ────────────────────────────────────────────────────────
@router.get("/indents")
async def indents(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Approved indent lines still pending, with what each usable store has of the item."""
    lines = await _rows(db, """SELECT h.id AS pr_id, h.pr_no, h.pr_date, h.required_date, h.priority, h.store_id, d.name AS department,
        i.id AS pr_item_id, i.product_id, i.name, i.uom, i.qty, i.issued_qty, COALESCE(o.ordered, 0) AS ordered_qty,
        i.qty - i.issued_qty - COALESCE(o.ordered, 0) AS pending
        FROM pr_items i JOIN pr_headers h ON h.id = i.pr_id JOIN mfg_stores d ON d.id = h.store_id
        LEFT JOIN (SELECT x.pr_item_id, SUM(x.order_qty) AS ordered FROM po_items x JOIN po_headers p ON p.id = x.po_id
                   WHERE p.status <> 'cancelled' GROUP BY 1) o ON o.pr_item_id = i.id
        WHERE h.status IN ('APPROVED', 'CONVERTED') AND i.qty > i.issued_qty AND i.product_id IS NOT NULL
        ORDER BY h.required_date NULLS LAST, h.id, i.id""")
    stock = await _rows(db, """SELECT m.product_id, m.store_id, s.name AS store, SUM(m.qty) - COALESCE(SUM(r.res), 0) AS free
        FROM mfg_stock m JOIN mfg_stores s ON s.id = m.store_id
        LEFT JOIN (SELECT store_id, product_id, batch_no, brand_id, SUM(qty) AS res FROM mfg_fg_reservations GROUP BY 1, 2, 3, 4) r
          ON r.store_id = m.store_id AND r.product_id = m.product_id AND r.batch_no = m.batch_no AND r.brand_id = m.brand_id
        WHERE s.usable AND NOT s.is_wip AND m.qty > 0 AND m.product_id = ANY(:p) GROUP BY m.product_id, m.store_id, s.name""",
        {"p": [l["product_id"] for l in lines] or [0]})
    for l in lines:
        f = float(await stk.factor(db, l["product_id"], l["uom"]))
        l["stores"] = [{"store_id": s["store_id"], "store": s["store"], "available": round(s["free"] / f, 3)}
                       for s in stock if s["product_id"] == l["product_id"] and s["store_id"] != l["store_id"] and s["free"] > 0]
    return lines


class issue_line(BaseModel):
    pr_item_id: int
    from_store_id: int
    qty: Decimal = Field(gt=0)
    batch_no: Optional[str] = None      # None = oldest expiry first


class issue_in(BaseModel):
    lines: list[issue_line] = Field(min_length=1)


@router.post("/indents/{pid}/issue")
async def issue_indent(pid: int, b: issue_in, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    h = (await db.execute(text("SELECT * FROM pr_headers WHERE id = :i FOR UPDATE"), {"i": pid})).mappings().first()
    if not h or h["status"] not in ("APPROVED", "CONVERTED") or not h["store_id"]:
        raise HTTPException(400, "Only an approved department indent can be issued.")
    doc = await stk.next_doc(db, "ISS")
    for ln in b.lines:
        it = (await db.execute(text("""SELECT i.*, i.qty - i.issued_qty - COALESCE((SELECT SUM(x.order_qty) FROM po_items x JOIN po_headers p
            ON p.id = x.po_id WHERE x.pr_item_id = i.id AND p.status <> 'cancelled'), 0) AS pending
            FROM pr_items i WHERE i.id = :i AND i.pr_id = :p"""), {"i": ln.pr_item_id, "p": pid})).mappings().first()
        if not it:
            raise HTTPException(400, "That line is not on this indent.")
        # what was ordered for this line may be issued once it arrives; never more than asked in total
        if ln.qty > stk.d(it["qty"]) - stk.d(it["issued_qty"]):
            raise HTTPException(400, f"'{it['name']}': only {(stk.d(it['qty']) - stk.d(it['issued_qty'])).normalize():f} {it['uom']} left to issue.")
        src = await _own_store(db, user, ln.from_store_id)
        if not src.usable or ln.from_store_id == h["store_id"]:
            raise HTTPException(400, "Choose the store that holds the usable stock.")
        need = await stk.to_base(db, it["product_id"], ln.qty, it["uom"])
        for r in await _rows(db, BATCHES, {"s": ln.from_store_id, "p": it["product_id"]}):
            if need <= 0:
                break
            if ln.batch_no is not None and r["batch_no"] != ln.batch_no:
                continue
            take = min(need, stk.d(r["free"]))
            if take > 0:
                await stk.post(db, txn_type="INDENT_ISSUE", product_id=it["product_id"], qty_base=take, from_store=ln.from_store_id,
                               to_store=h["store_id"], user_id=user.user_id, batch_no=r["batch_no"], brand_id=r["brand_id"],
                               ref_type="indent", ref_id=pid, ref_no=h["pr_no"], doc_no=doc)
                need -= take
        if need > 0:
            raise HTTPException(400, f"Not enough free stock of '{it['name']}' in that store.")
        await db.execute(text("UPDATE pr_items SET issued_qty = issued_qty + :q WHERE id = :i"), {"q": ln.qty, "i": ln.pr_item_id})
    await _audit(db, user, "indent_issue", pid, doc, f"{doc}: issued against {h['pr_no']}")
    await db.commit()
    return {"doc_no": doc}


# ── issue / return / adjustment slips ─────────────────────────────────────────
class slip_line(BaseModel):
    product_id: int
    qty: Decimal                        # base unit; only an adjustment may be negative (stock reduced)
    batch_no: str = ""
    brand_id: int = 0


class slip_in(BaseModel):
    kind: str = Field(pattern="^(ISSUE|RETURN|ADJUST)$")
    store_id: int
    purpose: str
    remarks: str = Field(min_length=3, max_length=300)
    ref_slip_id: Optional[int] = None
    lines: list[slip_line] = Field(min_length=1)


async def _post_slip(db, user, sid: int):
    s = (await db.execute(text("SELECT * FROM mfg_slips WHERE id = :i"), {"i": sid})).mappings().one()
    for ln in (await db.execute(text("SELECT * FROM mfg_slip_lines WHERE slip_id = :i ORDER BY id"), {"i": sid})).mappings().all():
        out = s["kind"] == "ISSUE" or ln["qty"] < 0
        q = abs(stk.d(ln["qty"]))
        if out:
            await _check_free(db, s["store_id"], ln["product_id"], ln["batch_no"], ln["brand_id"], q)
        await stk.post(db, txn_type={"ISSUE": f"{s['purpose']}_ISSUE", "RETURN": "ISSUE_RETURN", "ADJUST": f"ADJ_{s['purpose']}"}[s["kind"]][:30],
                       product_id=ln["product_id"], qty_base=q, from_store=s["store_id"] if out else None,
                       to_store=None if out else s["store_id"], user_id=user.user_id, batch_no=ln["batch_no"], brand_id=ln["brand_id"],
                       ref_type="slip", ref_id=sid, ref_no=s["slip_no"], doc_no=s["slip_no"], remarks=s["remarks"])


@router.get("/slips")
async def slips(kind: str = "", db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    sc = await _scope(db, user)
    heads = await _rows(db, """SELECT h.*, s.name AS store, u.name AS created_by_name, a.name AS approved_by_name, r.slip_no AS ref_slip_no
        FROM mfg_slips h JOIN mfg_stores s ON s.id = h.store_id LEFT JOIN users u ON u.id = h.created_by LEFT JOIN users a ON a.id = h.approved_by
        LEFT JOIN mfg_slips r ON r.id = h.ref_slip_id
        WHERE (:k = '' OR h.kind = :k) AND (CAST(:a AS INT[]) IS NULL OR h.store_id = ANY(:a)) ORDER BY h.id DESC LIMIT 300""", {"k": kind, "a": sc})
    lines = await _rows(db, """SELECT l.*, p.name AS item, UPPER(COALESCE(p.unit, 'PCS')) AS unit,
        COALESCE((SELECT SUM(x.qty) FROM mfg_slip_lines x JOIN mfg_slips r ON r.id = x.slip_id WHERE r.ref_slip_id = l.slip_id
            AND x.product_id = l.product_id AND x.batch_no = l.batch_no AND x.brand_id = l.brand_id), 0) AS returned
        FROM mfg_slip_lines l JOIN products p ON p.id = l.product_id WHERE l.slip_id = ANY(:ids) ORDER BY l.id""",
        {"ids": [h["id"] for h in heads] or [0]})
    for h in heads:
        h["lines"] = [l for l in lines if l["slip_id"] == h["id"]]
    return heads


@router.post("/slips")
async def create_slip(b: slip_in, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    await _own_store(db, user, b.store_id)
    if b.purpose not in PURPOSES[b.kind]:
        raise HTTPException(400, f"Choose a purpose: {', '.join(PURPOSES[b.kind])}.")
    if any(l.qty == 0 or (b.kind != "ADJUST" and l.qty < 0) for l in b.lines):
        raise HTTPException(400, "Enter a quantity on every line.")
    if len({(l.product_id, l.batch_no, l.brand_id) for l in b.lines}) != len(b.lines):
        raise HTTPException(400, "The same item and batch is on two lines.")
    if b.kind == "RETURN":
        ref = (await db.execute(text("SELECT * FROM mfg_slips WHERE id = :i AND kind = 'ISSUE' FOR UPDATE"), {"i": b.ref_slip_id})).mappings().first()
        if not ref or ref["store_id"] != b.store_id:
            raise HTTPException(400, "Pick the issue slip the material is coming back from.")
        for l in b.lines:
            left = stk.d((await db.execute(text("""SELECT COALESCE(SUM(CASE WHEN h.id = :i THEN x.qty ELSE -x.qty END), 0)
                FROM mfg_slip_lines x JOIN mfg_slips h ON h.id = x.slip_id WHERE (h.id = :i OR h.ref_slip_id = :i)
                AND x.product_id = :p AND x.batch_no = :b AND x.brand_id = :br"""),
                {"i": b.ref_slip_id, "p": l.product_id, "b": l.batch_no, "br": l.brand_id})).scalar())
            if l.qty > left:
                raise HTTPException(400, f"Only {max(left, ZERO).normalize():f} can still be returned against {ref['slip_no']}.")
    status = "PENDING" if b.kind == "ADJUST" else "POSTED"
    no = await stk.next_doc(db, {"ISSUE": "ISS", "RETURN": "RTN", "ADJUST": "ADJ"}[b.kind])
    sid = (await db.execute(text("""INSERT INTO mfg_slips (slip_no, kind, store_id, purpose, remarks, ref_slip_id, status, created_by)
        VALUES (:n, :k, :s, :p, :r, :ref, :st, :u) RETURNING id"""), {"n": no, "k": b.kind, "s": b.store_id, "p": b.purpose, "r": b.remarks,
        "ref": b.ref_slip_id if b.kind == "RETURN" else None, "st": status, "u": user.user_id})).scalar()
    for l in b.lines:
        await db.execute(text("INSERT INTO mfg_slip_lines (slip_id, product_id, batch_no, brand_id, qty) VALUES (:i, :p, :b, :br, :q)"),
                         {"i": sid, "p": l.product_id, "b": l.batch_no, "br": l.brand_id, "q": l.qty})
    if status == "POSTED":
        await _post_slip(db, user, sid)
    await _audit(db, user, f"create_{b.kind.lower()}_slip", sid, no, f"{no}: {b.purpose} - {b.remarks}")
    await db.commit()
    return {"id": sid, "slip_no": no, "status": status}


async def _decide(db, user, sid: int, approve: bool):
    s = (await db.execute(text("SELECT * FROM mfg_slips WHERE id = :i FOR UPDATE"), {"i": sid})).mappings().first()
    if not s or s["status"] != "PENDING":
        raise HTTPException(400, "This adjustment is not waiting for approval.")
    if user.role not in ADMIN + ("manager",):
        raise HTTPException(403, "Only a manager or administrator can approve an adjustment.")
    _not_own(s["created_by"], user)
    status = "POSTED" if approve else "REJECTED"
    await db.execute(text("UPDATE mfg_slips SET status = :s, approved_by = :u, approved_at = NOW() WHERE id = :i"),
                     {"s": status, "u": user.user_id, "i": sid})
    if approve:
        await _post_slip(db, user, sid)
    await _audit(db, user, "decide_adjustment", sid, s["slip_no"], f"{s['slip_no']} {status.lower()}")
    await db.commit()
    return {"status": status}


@router.post("/slips/{sid}/approve")
async def approve_slip(sid: int, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return await _decide(db, user, sid, True)


@router.post("/slips/{sid}/reject")
async def reject_slip(sid: int, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    return await _decide(db, user, sid, False)


# ── rack / bin and settings ───────────────────────────────────────────────────
class bin_in(BaseModel):
    store_id: int
    product_id: int
    bin_code: str = Field(max_length=30)


@router.get("/bins")
async def bins(store_id: int, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    await _own_store(db, user, store_id)
    return await _rows(db, """SELECT x.product_id, p.item_code, p.name AS item, UPPER(COALESCE(p.unit, 'PCS')) AS unit, b.bin_code, x.qty
        FROM (SELECT product_id, SUM(qty) AS qty FROM (SELECT product_id, qty FROM mfg_stock WHERE store_id = :s
              UNION ALL SELECT product_id, 0 FROM mfg_item_bins WHERE store_id = :s) y GROUP BY 1) x
        JOIN products p ON p.id = x.product_id LEFT JOIN mfg_item_bins b ON b.store_id = :s AND b.product_id = x.product_id
        ORDER BY b.bin_code NULLS FIRST, p.name""", {"s": store_id})


@router.put("/bins")
async def set_bin(b: bin_in, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    await _own_store(db, user, b.store_id)
    p = {"s": b.store_id, "p": b.product_id, "b": b.bin_code.strip().upper()}
    if p["b"]:
        await db.execute(text("""INSERT INTO mfg_item_bins (store_id, product_id, bin_code) VALUES (:s, :p, :b)
            ON CONFLICT (store_id, product_id) DO UPDATE SET bin_code = EXCLUDED.bin_code"""), p)
    else:
        await db.execute(text("DELETE FROM mfg_item_bins WHERE store_id = :s AND product_id = :p"), p)
    await db.commit()
    return {"success": True}


class settings_in(BaseModel):
    grn_excess_pct: Decimal = Field(ge=0, le=5)


async def excess_pct(db) -> Decimal:
    return Decimal((await db.execute(text("SELECT value FROM smp_settings WHERE key = 'grn_excess_pct'"))).scalar() or "0")


@router.get("/settings")
async def get_settings(db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    return {"grn_excess_pct": float(await excess_pct(db))}


@router.put("/settings")
async def put_settings(b: settings_in, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    if user.role not in ADMIN:
        raise HTTPException(403, "Only an administrator can change this limit.")
    await db.execute(text("""INSERT INTO smp_settings (key, value) VALUES ('grn_excess_pct', :v)
        ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value"""), {"v": str(b.grn_excess_pct)})
    await _audit(db, user, "store_settings", 0, "GRN", f"Excess receipt limit set to {b.grn_excess_pct}%")
    await db.commit()
    return {"success": True}
