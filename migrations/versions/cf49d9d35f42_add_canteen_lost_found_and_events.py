"""add canteen, lost_found and events

Revision ID: cf49d9d35f42
Revises: 5_add_schedule_changes_tables
Create Date: 2026-12-10 15:25:00.562669

"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = 'cf49d9d35f42'
down_revision = '5_add_schedule_changes_tables'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('daily_menus',
    sa.Column('menu_date', sa.Date(), nullable=False),
    sa.Column('title', sa.String(length=256), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('is_published', sa.Boolean(), nullable=False),
    sa.Column('published_at', sa.DateTime(), nullable=True),
    sa.Column('published_by', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=True),
    sa.Column('created_by', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=True),
    sa.Column('change_note', sa.Text(), nullable=True),
    sa.Column('urgent_announcement', sa.Text(), nullable=True),
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), autoincrement=True, nullable=False),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['published_by'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_daily_menus_date_published', 'daily_menus', ['menu_date', 'is_published'], unique=False)
    op.create_index(op.f('ix_daily_menus_is_published'), 'daily_menus', ['is_published'], unique=False)
    op.create_index(op.f('ix_daily_menus_menu_date'), 'daily_menus', ['menu_date'], unique=False)

    op.create_table('events',
    sa.Column('title', sa.String(length=256), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('starts_at', sa.DateTime(), nullable=False),
    sa.Column('ends_at', sa.DateTime(), nullable=False),
    sa.Column('location', sa.String(length=256), nullable=False),
    sa.Column('image_file_id', sa.String(length=512), nullable=True),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('registration_deadline', sa.DateTime(), nullable=True),
    sa.Column('capacity', sa.Integer(), nullable=True),
    sa.Column('waitlist_enabled', sa.Boolean(), nullable=False),
    sa.Column('created_by', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=True),
    sa.Column('published_by', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=True),
    sa.Column('published_at', sa.DateTime(), nullable=True),
    sa.Column('cancelled_at', sa.DateTime(), nullable=True),
    sa.Column('completed_at', sa.DateTime(), nullable=True),
    sa.Column('cancellation_reason', sa.Text(), nullable=True),
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), autoincrement=True, nullable=False),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['published_by'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_events_deadline', 'events', ['registration_deadline'], unique=False)
    op.create_index(op.f('ix_events_starts_at'), 'events', ['starts_at'], unique=False)
    op.create_index(op.f('ix_events_status'), 'events', ['status'], unique=False)
    op.create_index('ix_events_status_starts', 'events', ['status', 'starts_at'], unique=False)

    op.create_table('lost_found_items',
    sa.Column('item_type', sa.String(length=16), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('title', sa.String(length=256), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('category', sa.String(length=32), nullable=False),
    sa.Column('photo_file_id', sa.String(length=512), nullable=True),
    sa.Column('event_date', sa.Date(), nullable=False),
    sa.Column('location', sa.String(length=256), nullable=False),
    sa.Column('reporter_id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=True),
    sa.Column('contact_consent', sa.Boolean(), nullable=False),
    sa.Column('contact', sa.String(length=256), nullable=True),
    sa.Column('moderated_by', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=True),
    sa.Column('moderated_at', sa.DateTime(), nullable=True),
    sa.Column('moderation_comment', sa.Text(), nullable=True),
    sa.Column('published_at', sa.DateTime(), nullable=True),
    sa.Column('matched_at', sa.DateTime(), nullable=True),
    sa.Column('returned_at', sa.DateTime(), nullable=True),
    sa.Column('closed_at', sa.DateTime(), nullable=True),
    sa.Column('archived_at', sa.DateTime(), nullable=True),
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), autoincrement=True, nullable=False),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['moderated_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['reporter_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_lost_found_items_category'), 'lost_found_items', ['category'], unique=False)
    op.create_index('ix_lost_found_items_category_date', 'lost_found_items', ['category', 'event_date'], unique=False)
    op.create_index(op.f('ix_lost_found_items_event_date'), 'lost_found_items', ['event_date'], unique=False)
    op.create_index(op.f('ix_lost_found_items_item_type'), 'lost_found_items', ['item_type'], unique=False)
    op.create_index(op.f('ix_lost_found_items_reporter_id'), 'lost_found_items', ['reporter_id'], unique=False)
    op.create_index(op.f('ix_lost_found_items_status'), 'lost_found_items', ['status'], unique=False)
    op.create_index('ix_lost_found_items_status_type', 'lost_found_items', ['status', 'item_type'], unique=False)

    op.create_table('daily_menu_groups',
    sa.Column('daily_menu_id', sa.BigInteger(), nullable=False),
    sa.Column('group_id', sa.BigInteger(), nullable=False),
    sa.ForeignKeyConstraint(['daily_menu_id'], ['daily_menus.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['group_id'], ['groups.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('daily_menu_id', 'group_id')
    )
    op.create_table('event_groups',
    sa.Column('event_id', sa.BigInteger(), nullable=False),
    sa.Column('group_id', sa.BigInteger(), nullable=False),
    sa.ForeignKeyConstraint(['event_id'], ['events.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['group_id'], ['groups.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('event_id', 'group_id')
    )
    op.create_table('event_participants',
    sa.Column('event_id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=False),
    sa.Column('user_id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('waitlist_position', sa.Integer(), nullable=True),
    sa.Column('registered_at', sa.DateTime(), nullable=False),
    sa.Column('cancelled_at', sa.DateTime(), nullable=True),
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), autoincrement=True, nullable=False),
    sa.ForeignKeyConstraint(['event_id'], ['events.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('event_id', 'user_id', name='uq_event_participant')
    )
    op.create_index(op.f('ix_event_participants_event_id'), 'event_participants', ['event_id'], unique=False)
    op.create_index('ix_event_participants_event_status', 'event_participants', ['event_id', 'status'], unique=False)
    op.create_index(op.f('ix_event_participants_user_id'), 'event_participants', ['user_id'], unique=False)

    op.create_table('lost_found_responses',
    sa.Column('item_id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=False),
    sa.Column('sender_id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=False),
    sa.Column('message', sa.Text(), nullable=False),
    sa.Column('is_read', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), autoincrement=True, nullable=False),
    sa.ForeignKeyConstraint(['item_id'], ['lost_found_items.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['sender_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_lost_found_responses_item_id'), 'lost_found_responses', ['item_id'], unique=False)
    op.create_index('ix_lost_found_responses_item_sender', 'lost_found_responses', ['item_id', 'sender_id'], unique=False)
    op.create_index(op.f('ix_lost_found_responses_sender_id'), 'lost_found_responses', ['sender_id'], unique=False)

    op.create_table('menu_items',
    sa.Column('daily_menu_id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=False),
    sa.Column('meal_type', sa.String(length=16), nullable=False),
    sa.Column('title', sa.String(length=256), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('order_index', sa.Integer(), nullable=False),
    sa.Column('photo_file_id', sa.String(length=512), nullable=True),
    sa.Column('allergens', sa.Text(), nullable=True),
    sa.Column('calories', sa.Integer(), nullable=True),
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), autoincrement=True, nullable=False),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['daily_menu_id'], ['daily_menus.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('daily_menu_id', 'meal_type', 'order_index', name='uq_menu_item_order')
    )
    op.create_index(op.f('ix_menu_items_daily_menu_id'), 'menu_items', ['daily_menu_id'], unique=False)
    op.create_index(op.f('ix_menu_items_meal_type'), 'menu_items', ['meal_type'], unique=False)
    op.create_index('ix_menu_items_menu_meal', 'menu_items', ['daily_menu_id', 'meal_type'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_menu_items_menu_meal', table_name='menu_items')
    op.drop_index(op.f('ix_menu_items_meal_type'), table_name='menu_items')
    op.drop_index(op.f('ix_menu_items_daily_menu_id'), table_name='menu_items')
    op.drop_table('menu_items')
    op.drop_index(op.f('ix_lost_found_responses_sender_id'), table_name='lost_found_responses')
    op.drop_index('ix_lost_found_responses_item_sender', table_name='lost_found_responses')
    op.drop_index(op.f('ix_lost_found_responses_item_id'), table_name='lost_found_responses')
    op.drop_table('lost_found_responses')
    op.drop_index(op.f('ix_event_participants_user_id'), table_name='event_participants')
    op.drop_index('ix_event_participants_event_status', table_name='event_participants')
    op.drop_index(op.f('ix_event_participants_event_id'), table_name='event_participants')
    op.drop_table('event_participants')
    op.drop_table('event_groups')
    op.drop_table('daily_menu_groups')
    op.drop_index('ix_lost_found_items_status_type', table_name='lost_found_items')
    op.drop_index(op.f('ix_lost_found_items_status'), table_name='lost_found_items')
    op.drop_index(op.f('ix_lost_found_items_reporter_id'), table_name='lost_found_items')
    op.drop_index(op.f('ix_lost_found_items_item_type'), table_name='lost_found_items')
    op.drop_index(op.f('ix_lost_found_items_event_date'), table_name='lost_found_items')
    op.drop_index('ix_lost_found_items_category_date', table_name='lost_found_items')
    op.drop_index(op.f('ix_lost_found_items_category'), table_name='lost_found_items')
    op.drop_table('lost_found_items')
    op.drop_index('ix_events_status_starts', table_name='events')
    op.drop_index(op.f('ix_events_status'), table_name='events')
    op.drop_index(op.f('ix_events_starts_at'), table_name='events')
    op.drop_index('ix_events_deadline', table_name='events')
    op.drop_table('events')
    op.drop_index(op.f('ix_daily_menus_menu_date'), table_name='daily_menus')
    op.drop_index(op.f('ix_daily_menus_is_published'), table_name='daily_menus')
    op.drop_index('ix_daily_menus_date_published', table_name='daily_menus')
    op.drop_table('daily_menus')
