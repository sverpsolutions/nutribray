"""Delivery plants, three-level PO approval, vendor WhatsApp / share links, sample and pilot-lot POs.

Revision ID: r2f4b6d8e0a3
Revises: q1e3a5c7d9f2
"""
from alembic import op
import sqlalchemy as sa

from app.core.access import ROLE_TEMPLATES

revision = "r2f4b6d8e0a3"
down_revision = "q1e3a5c7d9f2"
branch_labels = None
depends_on = None

GSTIN = "06AAICN0024C1Z5"
NEW = [("approve_purchase", "Approve level 1 (Purchase)"), ("approve_plant", "Approve level 2 (Plant Head)"), ("approve_mgmt", "Approve level 3 (Management)")]
KINDS = "'RAW','PACKAGING','PLAIN_TIN','PRINTING_WIP','PRINTED','PRODUCTION_WIP','PACKING','FINISHED','QC','REJECTED','SCRAP','DISPATCH'"


def upgrade():
    for sql in (
        f"""CREATE TABLE plants (id SERIAL PRIMARY KEY, name VARCHAR(100) NOT NULL UNIQUE, address TEXT NOT NULL,
            gstin VARCHAR(15) NOT NULL DEFAULT '{GSTIN}', is_active BOOLEAN NOT NULL DEFAULT TRUE, created_at TIMESTAMP NOT NULL DEFAULT NOW())""",
        """INSERT INTO plants (name, address) VALUES
            ('Manesar Plant', 'Plot No. 376 & 377, Sector 8, IMT Manesar, Delhi NCR, India – 122052'),
            ('Basai Plant', 'Plot No. 722, Basai Industrial Area, Delhi NCR, India – 122001')""",
        # the PO keeps its own copy of the address, so editing Plant Master never rewrites an old PO
        """ALTER TABLE po_headers ADD COLUMN plant_id INTEGER REFERENCES plants(id), ADD COLUMN plant_name VARCHAR(100),
            ADD COLUMN plant_address TEXT, ADD COLUMN company_gstin VARCHAR(15), ADD COLUMN po_type VARCHAR(10) NOT NULL DEFAULT 'REGULAR',
            ADD COLUMN approval_level INTEGER NOT NULL DEFAULT 1, ADD COLUMN revision_no INTEGER NOT NULL DEFAULT 0""",
        "ALTER TABLE unit_wise_purchases ADD COLUMN plant_id INTEGER REFERENCES plants(id)",
        "ALTER TABLE suppliers ADD COLUMN whatsapp_no VARCHAR(20)",
        """CREATE TABLE po_approvals (id SERIAL PRIMARY KEY, po_id INTEGER NOT NULL REFERENCES po_headers(id) ON DELETE CASCADE,
            revision_no INTEGER NOT NULL DEFAULT 0, level INTEGER, level_name VARCHAR(30), action VARCHAR(20) NOT NULL, remarks TEXT,
            user_id INTEGER, user_name VARCHAR(100), snapshot JSONB, created_at TIMESTAMP NOT NULL DEFAULT NOW())""",
        """CREATE TABLE po_share_links (id SERIAL PRIMARY KEY, po_id INTEGER NOT NULL REFERENCES po_headers(id) ON DELETE CASCADE,
            token VARCHAR(64) NOT NULL UNIQUE, created_by INTEGER, created_at TIMESTAMP NOT NULL DEFAULT NOW(), expires_at TIMESTAMP NOT NULL,
            revoked_at TIMESTAMP, views INTEGER NOT NULL DEFAULT 0, last_viewed_at TIMESTAMP)""",
        """CREATE TABLE po_comm_log (id SERIAL PRIMARY KEY, po_id INTEGER NOT NULL REFERENCES po_headers(id) ON DELETE CASCADE,
            channel VARCHAR(20) NOT NULL, to_addr VARCHAR(100), action VARCHAR(100) NOT NULL, user_id INTEGER,
            created_at TIMESTAMP NOT NULL DEFAULT NOW())""",
        """CREATE TABLE po_trials (po_id INTEGER PRIMARY KEY REFERENCES po_headers(id) ON DELETE CASCADE, ref_no VARCHAR(30),
            smp_request_id INTEGER REFERENCES smp_requests(id), title VARCHAR(200), purpose TEXT, requested_by VARCHAR(100), parameters TEXT,
            qc_requirements TEXT, feedback_due_date DATE, feedback TEXT, feedback_date DATE, is_paid BOOLEAN NOT NULL DEFAULT TRUE,
            sample_cost NUMERIC(12,2), remarks TEXT, result VARCHAR(20) NOT NULL DEFAULT 'PENDING', result_by INTEGER, result_at TIMESTAMP)""",
        # the old check had no rejected / returned (rejecting a PO failed) nor vendor_invoiced
        "ALTER TABLE po_headers DROP CONSTRAINT IF EXISTS po_headers_status_check",
        """ALTER TABLE po_headers ADD CONSTRAINT po_headers_status_check CHECK (status IN
            ('draft','pending_approval','approved','partial','completed','fulfilled','cancelled','rejected','returned','vendor_invoiced'))""",
        "ALTER TABLE mfg_stores DROP CONSTRAINT IF EXISTS mfg_stores_kind_check",
        f"ALTER TABLE mfg_stores ADD CONSTRAINT mfg_stores_kind_check CHECK (kind IN ({KINDS},'TRIAL'))",
        # usable = FALSE: production and packing never pick from here
        "INSERT INTO mfg_stores (code, name, kind, usable, is_wip, sort) VALUES ('TRL', 'Sample / Pilot Lot Store', 'TRIAL', FALSE, FALSE, 13)",
    ):
        op.execute(sql)

    conn = op.get_bind()
    for act, label in NEW:
        conn.execute(sa.text("INSERT INTO permissions (module, name, slug) VALUES ('purchase_order', :n, :s) ON CONFLICT (slug) DO NOTHING"),
                     {"n": label, "s": f"purchase_order.{act}"})
    conn.execute(sa.text("""INSERT INTO roles (name, slug, description, is_active, created_at)
        SELECT 'Plant Head', 'plant_head', 'Level 2 approval of purchase orders', TRUE, NOW()
        WHERE NOT EXISTS (SELECT 1 FROM roles WHERE slug = 'plant_head')"""))
    for role, slugs in ROLE_TEMPLATES.items():
        add = slugs if role == "plant_head" else [s for s in slugs if s.startswith("purchase_order.approve") or (role == "dept_qc" and s == "purchase_order.view")]
        if add:
            conn.execute(sa.text("""INSERT INTO role_permissions (role_id, permission_id) SELECT r.id, p.id FROM roles r JOIN permissions p
                ON p.slug = ANY(:p) WHERE r.slug = :s AND NOT EXISTS (SELECT 1 FROM role_permissions x WHERE x.role_id = r.id AND x.permission_id = p.id)"""),
                {"p": add, "s": role})


def downgrade():
    for t in ("po_trials", "po_comm_log", "po_share_links", "po_approvals"):
        op.execute(f"DROP TABLE {t}")
    op.execute("ALTER TABLE po_headers DROP COLUMN plant_id, DROP COLUMN plant_name, DROP COLUMN plant_address, DROP COLUMN company_gstin, "
               "DROP COLUMN po_type, DROP COLUMN approval_level, DROP COLUMN revision_no")
    op.execute("ALTER TABLE unit_wise_purchases DROP COLUMN plant_id")
    op.execute("ALTER TABLE suppliers DROP COLUMN whatsapp_no")
    op.execute("DROP TABLE plants")
    op.execute("DELETE FROM mfg_stores WHERE code = 'TRL' AND NOT EXISTS (SELECT 1 FROM mfg_stock_txns t WHERE t.to_store_id = mfg_stores.id)")
