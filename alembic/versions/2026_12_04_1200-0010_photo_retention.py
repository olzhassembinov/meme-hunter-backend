"""photo retention: when a submission went to doskaz and when its photo was deleted

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-04 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0010'
down_revision: Union[str, Sequence[str], None] = '0009'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('submissions', sa.Column('handoff_at', sa.DateTime(), nullable=True))
    op.add_column('submissions', sa.Column('photo_deleted_at', sa.DateTime(), nullable=True))
    # Submissions sent before this column existed: count from the review (or the upload) instead.
    op.execute("UPDATE submissions SET handoff_at = COALESCE(reviewed_at, created_at) WHERE handoff_status = 'sent'")


def downgrade() -> None:
    op.drop_column('submissions', 'photo_deleted_at')
    op.drop_column('submissions', 'handoff_at')
