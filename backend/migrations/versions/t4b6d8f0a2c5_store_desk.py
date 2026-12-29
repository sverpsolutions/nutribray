"""Store module phases 2-5: indent store and issued qty, QC sample qty, issue / return / adjustment slips, bins, in transit."""
from alembic import op

revision = "t4b6d8f0a2c5"
down_revision = "s3a5c7e9b1d4"
branch_labels = None
depends_on = None

KINDS = "'RAW','PACKAGING','PLAIN_TIN','PRINTING_WIP','PRINTED','PRODUCTION_WIP','PACKING','FINISHED','QC','REJECTED','SCRAP','DISPATCH','TRIAL'"


def upgrade():
    for sql in (
        "ALTER TABLE pr_headers ADD COLUMN store_id INTEGER REFERENCES mfg_stores(id)",
        "ALTER TABLE pr_items ADD COLUMN issued_qty NUMERIC(12,3) NOT NULL DEFAULT 0",
        "ALTER TABLE unit_wise_purchase_items ADD COLUMN sample_qty NUMERIC(14,4) NOT NULL DEFAULT 0",
        """CREATE TABLE mfg_slips (id SERIAL PRIMARY KEY, slip_no VARCHAR(30) NOT NULL UNIQUE,
            kind VARCHAR(10) NOT NULL CHECK (kind IN ('ISSUE','RETURN','ADJUST')), store_id INTEGER NOT NULL REFERENCES mfg_stores(id),
            purpose VARCHAR(20) NOT NULL, remarks VARCHAR(300) NOT NULL, ref_slip_id INTEGER REFERENCES mfg_slips(id),
            status VARCHAR(10) NOT NULL CHECK (status IN ('PENDING','POSTED','REJECTED')),
            created_by INTEGER NOT NULL, created_at TIMESTAMP NOT NULL DEFAULT NOW(), approved_by INTEGER, approved_at TIMESTAMP)""",
        """CREATE TABLE mfg_slip_lines (id SERIAL PRIMARY KEY, slip_id INTEGER NOT NULL REFERENCES mfg_slips(id),
            product_id INTEGER NOT NULL REFERENCES products(id), batch_no VARCHAR(100) NOT NULL DEFAULT '',
            brand_id INTEGER NOT NULL DEFAULT 0, qty NUMERIC(14,4) NOT NULL CHECK (qty <> 0))""",
        # a location label only: quantity stays in mfg_stock, so racking never becomes another balance
        """CREATE TABLE mfg_item_bins (store_id INTEGER NOT NULL REFERENCES mfg_stores(id), product_id INTEGER NOT NULL REFERENCES products(id),
            bin_code VARCHAR(30) NOT NULL, PRIMARY KEY (store_id, product_id))""",
        "ALTER TABLE mfg_stores DROP CONSTRAINT mfg_stores_kind_check",
        f"ALTER TABLE mfg_stores ADD CONSTRAINT mfg_stores_kind_check CHECK (kind IN ({KINDS},'IN_TRANSIT'))",
        "ALTER TABLE mfg_transfers DROP CONSTRAINT mfg_transfers_status_check",
        "ALTER TABLE mfg_transfers ADD CONSTRAINT mfg_transfers_status_check CHECK (status IN ('PENDING','APPROVED','REJECTED','CANCELLED','IN_TRANSIT'))",
        """INSERT INTO mfg_stores (code, name, kind, usable, is_wip, sort) VALUES ('TRN', 'In Transit between plants', 'IN_TRANSIT', FALSE, FALSE, 14)""",
    ):
        op.execute(sql)


def downgrade():
    for sql in ("DELETE FROM mfg_stores WHERE code = 'TRN'", "DROP TABLE mfg_item_bins", "DROP TABLE mfg_slip_lines", "DROP TABLE mfg_slips",
                "ALTER TABLE unit_wise_purchase_items DROP COLUMN sample_qty", "ALTER TABLE pr_items DROP COLUMN issued_qty",
                "ALTER TABLE pr_headers DROP COLUMN store_id"):
        op.execute(sql)
