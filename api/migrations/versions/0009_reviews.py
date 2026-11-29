"""Reviews of donated photos and their labels, before they may train a model (Phase 5).

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-29 05:41:35.167852
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '0009'
down_revision: str | None = '0008'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('scans', sa.Column('review_status', sa.Enum('accepted', 'relabelled', 'rejected', name='review_status', native_enum=False, length=20), nullable=True))
    op.add_column('scans', sa.Column('reviewed_label', sa.String(length=40), nullable=True))
    op.add_column('scans', sa.Column('reviewed_by_id', sa.Integer(), nullable=True))
    op.add_column('scans', sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('scans', sa.Column('review_note', sa.String(length=200), nullable=True))
    op.create_index(op.f('ix_scans_review_status'), 'scans', ['review_status'], unique=False)
    op.create_foreign_key('fk_scans_reviewed_by', 'scans', 'users', ['reviewed_by_id'], ['id'], ondelete='SET NULL')


def downgrade() -> None:
    op.drop_constraint('fk_scans_reviewed_by', 'scans', type_='foreignkey')
    op.drop_index(op.f('ix_scans_review_status'), table_name='scans')
    op.drop_column('scans', 'review_note')
    op.drop_column('scans', 'reviewed_at')
    op.drop_column('scans', 'reviewed_by_id')
    op.drop_column('scans', 'reviewed_label')
    op.drop_column('scans', 'review_status')
