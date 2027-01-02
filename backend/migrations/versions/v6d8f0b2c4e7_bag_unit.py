"""Unit master: add BAG (and make sure KG, PCS, PKT are there)."""
from alembic import op

revision = "v6d8f0b2c4e7"
down_revision = "u5c7e9a1b3d6"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""INSERT INTO unit_master (unit_code, unit_name, unit_type, is_active, created_at)
        SELECT v.code, v.name, v.type, TRUE, NOW() FROM (VALUES ('BAG', 'Bag', 'Count'), ('KG', 'Kilogram', 'Weight'),
            ('PCS', 'Pieces', 'Count'), ('PKT', 'Packet', 'Count')) v(code, name, type)
        WHERE NOT EXISTS (SELECT 1 FROM unit_master u WHERE UPPER(u.unit_code) = v.code)""")


def downgrade():
    pass          # units may be in use by items
