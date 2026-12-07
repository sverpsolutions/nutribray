"""Incoming QC: GRN lines saved before incoming QC existed are treated as already accepted, so their stock is not held.

Revision ID: o9c1e3a5b7d2
Revises: n8b0d2f4a6c9
"""
from typing import Sequence, Union

from alembic import op

revision: str = "o9c1e3a5b7d2"
down_revision: Union[str, None] = "n8b0d2f4a6c9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""UPDATE unit_wise_purchase_items pi SET qc_status = 'ACCEPTED', accepted_qty = pi.qty + COALESCE(pi.free_qty, 0),
        inspection_reference = COALESCE(pi.inspection_reference, 'BEFORE-QC')
        FROM unit_wise_purchases p WHERE p.id = pi.purchase_id AND p.status <> 'draft' AND pi.qc_status = 'PENDING'""")
    op.execute("UPDATE unit_wise_purchases SET qc_status = 'DONE' WHERE status <> 'draft' AND qc_status = 'PENDING'")


def downgrade() -> None:
    pass
