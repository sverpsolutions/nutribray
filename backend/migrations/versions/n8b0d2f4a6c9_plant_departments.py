"""Plant departments: split the single 'manufacturing' permission into one module per department and add a role per department.

Revision ID: n8b0d2f4a6c9
Revises: m7a9c1e3f5b8
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "n8b0d2f4a6c9"
down_revision: Union[str, None] = "m7a9c1e3f5b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# role slug -> name, in the order work flows through the plant
ROLES = [
    ("dept_orders", "1. Orders", "Customer orders, order status and dispatch"),
    ("dept_ppc", "2. PPC", "Production planning, capacity, pending orders, material shortages"),
    ("dept_purchase", "3. Purchase", "Purchase requests, purchase orders, supplier management"),
    ("dept_store", "4. Store", "GRN, issue to production, stock, returns, stock take"),
    ("dept_qc", "5. QA/QC", "Finished-goods QC, batch approval, traceability"),
    ("dept_production", "6. Production", "BOM, production orders, batch manufacturing, yield"),
    ("dept_packing", "7. Packing", "Printing job work, coding, artwork and packing specs"),
    ("dept_fg_store", "8. FG Store", "Finished goods, batch-wise stock, expiry"),
    ("dept_management", "9. Management", "KPI, MIS, department performance (view only)"),
]


def upgrade() -> None:
    from app.core.access import MODULES, ROLE_TEMPLATES
    conn = op.get_bind()
    for key, label, _, acts in MODULES:
        for a in acts:
            conn.execute(sa.text("INSERT INTO permissions (module, name, slug) VALUES (:m, :n, :s) ON CONFLICT (slug) DO NOTHING"),
                         {"m": key, "n": f"{label} — {a}", "s": f"{key}.{a}"})
    # whoever had manufacturing.<action> keeps it, now in every plant department that offers that action
    mfg = [(k, acts) for k, _, _, acts in MODULES if k.startswith("mfg_")]
    for old in conn.execute(sa.text("SELECT slug FROM permissions WHERE slug LIKE 'manufacturing.%'")).scalars().all():
        act = old.split(".", 1)[1]
        new = [f"{k}.{act}" for k, acts in mfg if act in acts]
        conn.execute(sa.text("""INSERT INTO role_permissions (role_id, permission_id)
            SELECT rp.role_id, p.id FROM role_permissions rp JOIN permissions o ON o.id = rp.permission_id AND o.slug = :o
            JOIN permissions p ON p.slug = ANY(:n) ON CONFLICT DO NOTHING"""), {"o": old, "n": new})
        for s in new:
            conn.execute(sa.text("""INSERT INTO user_granular_permissions (user_id, slug, granted)
                SELECT user_id, CAST(:s AS VARCHAR), granted FROM user_granular_permissions g WHERE slug = CAST(:o AS VARCHAR)
                AND NOT EXISTS (SELECT 1 FROM user_granular_permissions x WHERE x.user_id = g.user_id AND x.slug = CAST(:s AS VARCHAR))"""), {"o": old, "s": s})
    conn.execute(sa.text("DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE slug LIKE 'manufacturing.%')"))
    conn.execute(sa.text("DELETE FROM user_granular_permissions WHERE slug LIKE 'manufacturing.%'"))
    conn.execute(sa.text("DELETE FROM permissions WHERE slug LIKE 'manufacturing.%'"))

    for slug, name, desc in ROLES:
        conn.execute(sa.text("""INSERT INTO roles (name, slug, description, is_active, created_at)
            SELECT CAST(:n AS VARCHAR), CAST(:s AS VARCHAR), CAST(:d AS VARCHAR), TRUE, NOW() WHERE NOT EXISTS (SELECT 1 FROM roles WHERE slug = CAST(:s AS VARCHAR))"""), {"n": name, "s": slug, "d": desc})
        conn.execute(sa.text("""INSERT INTO role_permissions (role_id, permission_id)
            SELECT r.id, p.id FROM roles r JOIN permissions p ON p.slug = ANY(:p) WHERE r.slug = :s
            AND NOT EXISTS (SELECT 1 FROM role_permissions x WHERE x.role_id = r.id)"""), {"p": ROLE_TEMPLATES[slug], "s": slug})


def downgrade() -> None:
    op.execute("DELETE FROM role_permissions WHERE role_id IN (SELECT id FROM roles WHERE slug LIKE 'dept_%')")
    op.execute("DELETE FROM roles WHERE slug LIKE 'dept_%' AND NOT EXISTS (SELECT 1 FROM users u WHERE u.role = roles.slug)")
