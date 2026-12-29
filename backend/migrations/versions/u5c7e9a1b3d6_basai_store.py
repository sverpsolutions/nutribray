"""Basai plant: one store, plus its own QC hold and rejected areas so unchecked material is never counted as Manesar stock."""
from alembic import op

revision = "u5c7e9a1b3d6"
down_revision = "t4b6d8f0a2c5"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""INSERT INTO mfg_stores (code, name, kind, usable, is_wip, sort, plant_id)
        SELECT v.code, v.name, v.kind, v.usable, FALSE, v.sort, p.id FROM plants p, (VALUES ('BST', 'Basai Store', 'RAW', TRUE, 15),
            ('BQC', 'Basai QC Hold', 'QC', FALSE, 16), ('BRJ', 'Basai Rejected', 'REJECTED', FALSE, 17)) v(code, name, kind, usable, sort)
        WHERE p.name = 'Basai Plant'""")


def downgrade():
    op.execute("DELETE FROM mfg_stores WHERE code IN ('BST', 'BQC', 'BRJ')")
