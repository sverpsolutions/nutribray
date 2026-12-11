"""Sample management, stage 1: sample requests, their items, status history and attachments; 'samples' permissions.

Revision ID: p0d2f4b6c8e1
Revises: o9c1e3a5b7d2
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "p0d2f4b6c8e1"
down_revision: Union[str, None] = "o9c1e3a5b7d2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""CREATE TABLE smp_requests (
        id SERIAL PRIMARY KEY, request_no VARCHAR(30) NOT NULL UNIQUE, request_date DATE NOT NULL,
        department VARCHAR(60), outlet_id INT, requested_by VARCHAR(100), customer_id INT, supplier_id INT,
        purpose VARCHAR(300), remarks TEXT, feedback_days INT NOT NULL DEFAULT 2 CHECK (feedback_days BETWEEN 1 AND 365),
        dispatch_date DATE, feedback_due_date DATE, status VARCHAR(30) NOT NULL DEFAULT 'DRAFT',
        created_by INT NOT NULL, created_at TIMESTAMP NOT NULL DEFAULT NOW(), updated_at TIMESTAMP)""")
    op.execute("""CREATE TABLE smp_items (
        id SERIAL PRIMARY KEY, request_id INT NOT NULL REFERENCES smp_requests(id) ON DELETE CASCADE,
        sample_name VARCHAR(200) NOT NULL, description TEXT, category VARCHAR(100), product_id INT,
        qty NUMERIC(12,3) NOT NULL CHECK (qty > 0), uom VARCHAR(20) NOT NULL, cost NUMERIC(12,2),
        parameters TEXT, expected_spec TEXT, actual_spec TEXT,
        qc_status VARCHAR(30) NOT NULL DEFAULT 'PENDING', feedback_status VARCHAR(30) NOT NULL DEFAULT 'PENDING')""")
    op.execute("CREATE INDEX ix_smp_items_request ON smp_items (request_id)")
    op.execute("""CREATE TABLE smp_status_history (
        id SERIAL PRIMARY KEY, request_id INT NOT NULL REFERENCES smp_requests(id) ON DELETE CASCADE,
        status VARCHAR(30) NOT NULL, remarks VARCHAR(500), user_id INT, created_at TIMESTAMP NOT NULL DEFAULT NOW())""")
    op.execute("""CREATE TABLE smp_attachments (
        id SERIAL PRIMARY KEY, request_id INT NOT NULL REFERENCES smp_requests(id) ON DELETE CASCADE,
        filename VARCHAR(200) NOT NULL, path VARCHAR(300) NOT NULL, uploaded_by INT, created_at TIMESTAMP NOT NULL DEFAULT NOW())""")

    from app.core.access import MODULES, ROLE_TEMPLATES
    conn = op.get_bind()
    for key, label, _, acts in MODULES:
        if key == "samples":
            for a in acts:
                conn.execute(sa.text("INSERT INTO permissions (module, name, slug) VALUES (:m, :n, :s) ON CONFLICT (slug) DO NOTHING"),
                             {"m": key, "n": f"{label} — {a}", "s": f"{key}.{a}"})
    for role, slugs in ROLE_TEMPLATES.items():
        mine = [s for s in slugs if s.startswith("samples.")]
        if mine:
            conn.execute(sa.text("""INSERT INTO role_permissions (role_id, permission_id)
                SELECT r.id, p.id FROM roles r JOIN permissions p ON p.slug = ANY(:p) WHERE r.slug = :r ON CONFLICT DO NOTHING"""),
                         {"p": mine, "r": role})


def downgrade() -> None:
    for t in ("smp_attachments", "smp_status_history", "smp_items", "smp_requests"):
        op.execute(f"DROP TABLE {t}")
    op.execute("DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE slug LIKE 'samples.%')")
    op.execute("DELETE FROM permissions WHERE slug LIKE 'samples.%'")
