"""add study materials

Revision ID: 90201812d3dd
Revises: cf49d9d35f42
Create Date: 2026-12-10 17:37:04.267283

"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = '90201812d3dd'
down_revision = 'cf49d9d35f42'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('study_materials',
    sa.Column('title', sa.String(length=256), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('content', sa.Text(), nullable=False),
    sa.Column('group_id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=True),
    sa.Column('created_by', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=True),
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), autoincrement=True, nullable=False),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['group_id'], ['groups.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_study_materials_group_id'), 'study_materials', ['group_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_study_materials_group_id'), table_name='study_materials')
    op.drop_table('study_materials')
