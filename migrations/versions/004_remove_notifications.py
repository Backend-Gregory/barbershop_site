"""Remove retired notification data; keep appointments and reserved slots."""
from alembic import op
import sqlalchemy as sa

revision = '004'
down_revision = '003'


def upgrade():
    op.drop_table('telegram_cursor')
    op.drop_index('ix_telegram_messages_status', table_name='telegram_messages')
    op.drop_table('telegram_messages')
    op.drop_constraint('uq_bookings_telegram_token_hash', 'bookings', type_='unique')
    for column in ('telegram_token_expires_at', 'telegram_token_hash', 'telegram_chat_id'):
        op.drop_column('bookings', column)


def downgrade():
    # The retired messages and chat bindings cannot be recovered by a downgrade.
    op.add_column('bookings', sa.Column('telegram_chat_id', sa.BigInteger()))
    op.add_column('bookings', sa.Column('telegram_token_hash', sa.String(64)))
    op.add_column('bookings', sa.Column('telegram_token_expires_at', sa.DateTime()))
    op.create_unique_constraint('uq_bookings_telegram_token_hash', 'bookings', ['telegram_token_hash'])
    op.create_table('telegram_messages',
                    sa.Column('id', sa.Integer(), primary_key=True),
                    sa.Column('chat_id', sa.BigInteger(), nullable=False),
                    sa.Column('text', sa.String(4096), nullable=False),
                    sa.Column('status', sa.String(16), nullable=False, server_default='pending'),
                    sa.Column('attempts', sa.Integer(), nullable=False, server_default='0'),
                    sa.Column('available_at', sa.DateTime(), nullable=False))
    op.create_index('ix_telegram_messages_status', 'telegram_messages', ['status'])
    op.create_table('telegram_cursor',
                    sa.Column('id', sa.Integer(), primary_key=True),
                    sa.Column('offset', sa.BigInteger(), nullable=False, server_default='0'),
                    sa.Column('paused_until', sa.DateTime()))
