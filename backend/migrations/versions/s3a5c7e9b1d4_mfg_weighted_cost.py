"""Store module phase 1: weighted average cost per item and plant, rate / value on plant movements, batch expiry view."""
from alembic import op

revision = "s3a5c7e9b1d4"
down_revision = "r2f4b6d8e0a3"
branch_labels = None
depends_on = None


def upgrade():
    for sql in (
        "ALTER TABLE mfg_stores ADD COLUMN plant_id INTEGER REFERENCES plants(id)",
        "UPDATE mfg_stores SET plant_id = (SELECT MIN(id) FROM plants)",      # existing stores are the Manesar ones
        "ALTER TABLE mfg_stock_txns ADD COLUMN rate NUMERIC(14,4), ADD COLUMN value NUMERIC(16,2)",
        # no row = not averaged yet: the item's cost price is the starting rate. plant_id 0 = store without a plant
        "CREATE TABLE mfg_item_cost (product_id INTEGER NOT NULL REFERENCES products(id), plant_id INTEGER NOT NULL, "
        "rate NUMERIC(14,4) NOT NULL, updated_at TIMESTAMP NOT NULL DEFAULT NOW(), PRIMARY KEY (product_id, plant_id))",
        """CREATE VIEW mfg_batch_dates AS SELECT product_id, batch_no, MIN(mfg_date) AS mfg_date, MIN(expiry_date) AS expiry_date FROM (
            SELECT product_id, batch_no, mfg_date, expiry_date FROM unit_wise_purchase_items
            UNION ALL SELECT product_id, batch_no, mfg_date, exp_date FROM mfg_order_outputs) x
            WHERE COALESCE(batch_no, '') <> '' GROUP BY product_id, batch_no""",
    ):
        op.execute(sql)


def downgrade():
    for sql in ("DROP VIEW mfg_batch_dates", "DROP TABLE mfg_item_cost",
                "ALTER TABLE mfg_stock_txns DROP COLUMN rate, DROP COLUMN value", "ALTER TABLE mfg_stores DROP COLUMN plant_id"):
        op.execute(sql)
