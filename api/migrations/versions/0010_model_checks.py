"""Tests of a retrained model against the served one (Phase 5b).

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-29 06:09:09.028170
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '0010'
down_revision: str | None = '0009'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('model_checks',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('by_id', sa.Integer(), nullable=True),
    sa.Column('current_version', sa.String(length=80), nullable=False),
    sa.Column('candidate_version', sa.String(length=80), nullable=False),
    sa.Column('photos', sa.Integer(), nullable=False),
    sa.Column('verdict', sa.String(length=20), nullable=False),
    sa.Column('report', sa.JSON(), nullable=False),
    sa.ForeignKeyConstraint(['by_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_model_checks_created_at'), 'model_checks', ['created_at'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_model_checks_created_at'), table_name='model_checks')
    op.drop_table('model_checks')
