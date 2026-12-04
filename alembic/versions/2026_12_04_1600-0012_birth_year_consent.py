"""players: year of birth and proof of consent to the privacy notice

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-04 16:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0012'
down_revision: Union[str, Sequence[str], None] = '0011'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('players', sa.Column('birth_year', sa.Integer(), nullable=True))
    op.add_column('players', sa.Column('consent_version', sa.Integer(), nullable=True))
    op.add_column('players', sa.Column('consent_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column('players', 'consent_at')
    op.drop_column('players', 'consent_version')
    op.drop_column('players', 'birth_year')
