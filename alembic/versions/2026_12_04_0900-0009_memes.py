"""memes: meme library and the meme shown by each card

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-04 09:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0009'
down_revision: Union[str, Sequence[str], None] = '0008'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'memes',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('rarity', sa.String(), nullable=False),
        sa.Column('source', sa.String(), nullable=True),
        sa.Column('image_path', sa.String(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    # Existing cards stay without a meme; admins can fill them from the Memes page.
    op.add_column('cards', sa.Column('meme_id', sa.UUID(), nullable=True))
    op.create_foreign_key('cards_meme_id_fkey', 'cards', 'memes', ['meme_id'], ['id'])


def downgrade() -> None:
    op.drop_constraint('cards_meme_id_fkey', 'cards', type_='foreignkey')
    op.drop_column('cards', 'meme_id')
    op.drop_table('memes')
