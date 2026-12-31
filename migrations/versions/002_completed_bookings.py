from alembic import op
import sqlalchemy as sa

revision = '002'
down_revision = '001'


def upgrade():
    op.add_column('bookings', sa.Column('completed', sa.Boolean(),
                                      nullable=False, server_default=sa.false()))


def downgrade():
    op.drop_column('bookings', 'completed')
