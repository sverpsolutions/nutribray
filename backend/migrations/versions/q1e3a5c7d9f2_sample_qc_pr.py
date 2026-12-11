"""Sample management stages 2-6: customer feedback, QC inspections, purchase requisition, temperature checks, settings.

Revision ID: q1e3a5c7d9f2
Revises: p0d2f4b6c8e1
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "q1e3a5c7d9f2"
down_revision: Union[str, None] = "p0d2f4b6c8e1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE smp_items ADD COLUMN spec_revision INT NOT NULL DEFAULT 1")
    op.execute("""CREATE TABLE smp_feedback (
        id SERIAL PRIMARY KEY, request_id INT NOT NULL REFERENCES smp_requests(id) ON DELETE CASCADE,
        item_id INT NOT NULL REFERENCES smp_items(id) ON DELETE CASCADE, round INT NOT NULL, decision VARCHAR(30) NOT NULL,
        feedback_date DATE NOT NULL, contact_person VARCHAR(100), feedback TEXT NOT NULL, remarks TEXT, attachment VARCHAR(300),
        entered_by INT, created_at TIMESTAMP NOT NULL DEFAULT NOW())""")
    op.execute("""CREATE TABLE qc_parameters (
        id SERIAL PRIMARY KEY, name VARCHAR(100) NOT NULL UNIQUE, ptype VARCHAR(20) NOT NULL, unit VARCHAR(20), options VARCHAR(300),
        expected VARCHAR(100), min_val NUMERIC(14,4), max_val NUMERIC(14,4), is_active BOOLEAN NOT NULL DEFAULT TRUE)""")
    op.execute("""CREATE TABLE qc_inspections (
        id SERIAL PRIMARY KEY, inspection_no VARCHAR(30) NOT NULL UNIQUE, source VARCHAR(10) NOT NULL, smp_item_id INT REFERENCES smp_items(id) ON DELETE CASCADE,
        purchase_item_id INT, attempt INT NOT NULL DEFAULT 1, inspection_date DATE NOT NULL, inspection_type VARCHAR(60), result VARCHAR(10) NOT NULL,
        remarks TEXT, attachment VARCHAR(300), inspector_id INT, created_at TIMESTAMP NOT NULL DEFAULT NOW())""")
    op.execute("""CREATE TABLE qc_results (
        id SERIAL PRIMARY KEY, inspection_id INT NOT NULL REFERENCES qc_inspections(id) ON DELETE CASCADE, parameter VARCHAR(100) NOT NULL,
        ptype VARCHAR(20) NOT NULL, unit VARCHAR(20), expected VARCHAR(100), min_val NUMERIC(14,4), max_val NUMERIC(14,4),
        actual VARCHAR(100) NOT NULL, result VARCHAR(10) NOT NULL)""")
    op.execute("""CREATE TABLE pr_headers (
        id SERIAL PRIMARY KEY, pr_no VARCHAR(30) NOT NULL UNIQUE, pr_date DATE NOT NULL, smp_request_id INT REFERENCES smp_requests(id),
        department VARCHAR(60), outlet_id INT, supplier_id INT, customer_id INT, priority VARCHAR(10) NOT NULL DEFAULT 'NORMAL',
        required_date DATE, remarks TEXT, attachment VARCHAR(300), total NUMERIC(14,2) NOT NULL DEFAULT 0,
        status VARCHAR(20) NOT NULL DEFAULT 'DRAFT', level INT NOT NULL DEFAULT 0, po_id INT,
        created_by INT NOT NULL, created_at TIMESTAMP NOT NULL DEFAULT NOW(), updated_at TIMESTAMP)""")
    op.execute("""CREATE TABLE pr_items (
        id SERIAL PRIMARY KEY, pr_id INT NOT NULL REFERENCES pr_headers(id) ON DELETE CASCADE, smp_item_id INT REFERENCES smp_items(id),
        product_id INT, name VARCHAR(200) NOT NULL, qty NUMERIC(12,3) NOT NULL CHECK (qty > 0), uom VARCHAR(20) NOT NULL,
        rate NUMERIC(12,2) NOT NULL DEFAULT 0, amount NUMERIC(14,2) NOT NULL DEFAULT 0, spec TEXT, spec_revision INT)""")
    op.execute("""CREATE TABLE pr_approvals (
        id SERIAL PRIMARY KEY, pr_id INT NOT NULL REFERENCES pr_headers(id) ON DELETE CASCADE, level INT NOT NULL, level_name VARCHAR(40) NOT NULL,
        decision VARCHAR(20) NOT NULL, remarks VARCHAR(500), user_id INT, created_at TIMESTAMP NOT NULL DEFAULT NOW())""")
    op.execute("""CREATE TABLE temperature_checks (
        id SERIAL PRIMARY KEY, purchase_item_id INT NOT NULL, product_id INT NOT NULL, min_c NUMERIC(6,2), max_c NUMERIC(6,2),
        actual_c NUMERIC(6,2) NOT NULL, result VARCHAR(10) NOT NULL, remarks VARCHAR(300), checked_by INT,
        created_at TIMESTAMP NOT NULL DEFAULT NOW())""")
    op.execute("CREATE TABLE smp_settings (key VARCHAR(40) PRIMARY KEY, value TEXT)")
    op.execute("ALTER TABLE temperature_category_master ADD COLUMN IF NOT EXISTS min_c NUMERIC(6,2)")
    op.execute("ALTER TABLE temperature_category_master ADD COLUMN IF NOT EXISTS max_c NUMERIC(6,2)")
    op.execute("ALTER TABLE po_headers ADD COLUMN pr_id INT")
    op.execute("ALTER TABLE po_items ADD COLUMN pr_item_id INT")
    op.execute("ALTER TABLE po_items ADD COLUMN spec_snapshot TEXT")
    op.execute("ALTER TABLE po_items ADD COLUMN spec_revision INT")

    from app.core.access import MODULES, ROLE_TEMPLATES
    conn = op.get_bind()
    for key, label, _, acts in MODULES:
        if key == "requisition":
            for a in acts:
                conn.execute(sa.text("INSERT INTO permissions (module, name, slug) VALUES (:m, :n, :s) ON CONFLICT (slug) DO NOTHING"),
                             {"m": key, "n": f"{label} — {a}", "s": f"{key}.{a}"})
    for role, slugs in ROLE_TEMPLATES.items():
        mine = [s for s in slugs if s.startswith("requisition.")]
        if mine:
            conn.execute(sa.text("""INSERT INTO role_permissions (role_id, permission_id)
                SELECT r.id, p.id FROM roles r JOIN permissions p ON p.slug = ANY(:p) WHERE r.slug = :r ON CONFLICT DO NOTHING"""),
                         {"p": mine, "r": role})


def downgrade() -> None:
    for t in ("smp_settings", "temperature_checks", "pr_approvals", "pr_items", "pr_headers", "qc_results", "qc_inspections",
              "qc_parameters", "smp_feedback"):
        op.execute(f"DROP TABLE {t}")
    op.execute("ALTER TABLE smp_items DROP COLUMN spec_revision")
    op.execute("ALTER TABLE po_headers DROP COLUMN pr_id")
    for c in ("pr_item_id", "spec_snapshot", "spec_revision"):
        op.execute(f"ALTER TABLE po_items DROP COLUMN {c}")
    op.execute("DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE slug LIKE 'requisition.%')")
    op.execute("DELETE FROM permissions WHERE slug LIKE 'requisition.%'")
