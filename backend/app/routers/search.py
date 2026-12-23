"""Global search box: records across modules, each group shown only to users who may view that module."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import access
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.routers.mfg_setup import _rows
from app.routers.po_flow import has

router = APIRouter()


@router.get("/search")
async def search(q: str = Query(min_length=2, max_length=60), db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    like = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    groups = []

    async def add(label, perm, sql, path, scope=None, product=False):
        if perm and not await has(db, user, perm):
            return
        p = {"q": like}
        where = (access.outlet_filter(scope, p) if scope else "") + (access.product_filter("p", p) if product else "")
        rows = await _rows(db, sql.format(scope=where), p)
        if rows:
            groups.append({"group": label, "items": [{"title": r["title"], "sub": r["sub"], "path": path.format(**r)} for r in rows]})

    po = """SELECT h.id, h.po_no || COALESCE(' · ' || t.ref_no, '') AS title, concat_ws(' · ', s.name, h.plant_name, REPLACE(h.approval_status, '_', ' ')) AS sub
        FROM po_headers h JOIN suppliers s ON s.id = h.supplier_id LEFT JOIN po_trials t ON t.po_id = h.id WHERE {cond} {{scope}} AND
        (h.po_no ILIKE :q OR s.name ILIKE :q OR s.supplier_code ILIKE :q OR h.plant_name ILIKE :q OR t.ref_no ILIKE :q OR EXISTS
         (SELECT 1 FROM po_items i JOIN products p ON p.id = i.product_id WHERE i.po_id = h.id AND (p.name ILIKE :q OR p.item_code ILIKE :q)))
        ORDER BY h.id DESC LIMIT 6"""
    await add("Purchase orders", "purchase_order.view", po.format(cond="h.po_type <> 'PILOT'"), "/purchases/po/{id}", scope="h.outlet_id")
    await add("Pilot lots", "purchase_order.view", po.format(cond="h.po_type = 'PILOT'"), "/purchases/po/{id}", scope="h.outlet_id")
    await add("Vendors", "suppliers.view", """SELECT id, name AS title, concat_ws(' · ', supplier_code, city, phone) AS sub FROM suppliers
        WHERE (name ILIKE :q OR supplier_code ILIKE :q) {scope} ORDER BY name LIMIT 6""", "/masters/suppliers/{id}")
    await add("Items (raw and packing material)", "items.view", """SELECT p.id, p.name AS title, concat_ws(' · ', p.item_code,
        CASE p.item_type WHEN 'RM' THEN 'Raw material' WHEN 'PM' THEN 'Packing material' ELSE p.item_type END) AS sub
        FROM products p WHERE (p.name ILIKE :q OR p.item_code ILIKE :q) {scope} ORDER BY p.name LIMIT 8""", "/products/edit/{id}", product=True)
    await add("Goods received (GRN)", "grn.view", """SELECT h.id, h.purchase_no AS title, concat_ws(' · ', s.name, 'Inv ' || h.invoice_no, pl.name) AS sub
        FROM unit_wise_purchases h LEFT JOIN suppliers s ON s.id = h.supplier_id LEFT JOIN plants pl ON pl.id = h.plant_id WHERE
        (h.purchase_no ILIKE :q OR h.invoice_no ILIKE :q OR s.name ILIKE :q OR pl.name ILIKE :q OR EXISTS
         (SELECT 1 FROM unit_wise_purchase_items i JOIN products p ON p.id = i.product_id WHERE i.purchase_id = h.id AND (p.name ILIKE :q OR p.item_code ILIKE :q)))
        {scope} ORDER BY h.id DESC LIMIT 6""", "/purchases/grn/print/{id}", scope="h.outlet_id")
    await add("Batches", "grn.view", """SELECT h.id, i.batch_no AS title, concat_ws(' · ', p.name, h.purchase_no, 'QC ' || LOWER(i.qc_status)) AS sub
        FROM unit_wise_purchase_items i JOIN unit_wise_purchases h ON h.id = i.purchase_id JOIN products p ON p.id = i.product_id
        WHERE i.batch_no ILIKE :q {scope} ORDER BY i.id DESC LIMIT 6""", "/purchases/grn/print/{id}", scope="h.outlet_id", product=True)
    await add("Sample requests", "samples.view", """SELECT r.id, r.request_no AS title, concat_ws(' · ', (SELECT string_agg(sample_name, ', ') FROM smp_items WHERE request_id = r.id),
        REPLACE(r.status, '_', ' ')) AS sub FROM smp_requests r WHERE (r.request_no ILIKE :q OR EXISTS (SELECT 1 FROM smp_items i WHERE i.request_id = r.id AND i.sample_name ILIKE :q))
        {scope} ORDER BY r.id DESC LIMIT 6""", "/samples?open={id}", scope="r.outlet_id")
    await add("Plants", None, "SELECT id, name AS title, address AS sub FROM plants WHERE name ILIKE :q {scope} ORDER BY id LIMIT 4", "/settings/plants")
    return groups
