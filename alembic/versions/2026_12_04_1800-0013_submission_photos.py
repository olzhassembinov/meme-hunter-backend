"""submission photos: up to 3 photos per hunt (one row per photo); existing photos become photo 1

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-04 18:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0013'
down_revision: Union[str, Sequence[str], None] = '0012'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'submission_photos',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('submission_id', sa.UUID(), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('path', sa.String(), nullable=True),
        sa.ForeignKeyConstraint(['submission_id'], ['submissions.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('submission_id', 'position', name='uq_submission_photos_position'),
    )
    op.create_index('ix_submission_photos_submission_id', 'submission_photos', ['submission_id'])
    # Every existing photo becomes photo 1 of its submission.
    op.execute("INSERT INTO submission_photos (id, submission_id, position, path) "
               "SELECT gen_random_uuid(), id, 1, photo_path FROM submissions WHERE photo_path IS NOT NULL")


def downgrade() -> None:
    op.drop_index('ix_submission_photos_submission_id', table_name='submission_photos')
    op.drop_table('submission_photos')
