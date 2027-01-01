"""Hide deleted services while preserving existing appointments."""
from alembic import op
import sqlalchemy as sa

revision = '005'
down_revision = '004'


def upgrade():
    op.add_column('services', sa.Column('deleted', sa.Boolean(), nullable=False,
                                       server_default=sa.false()))


def downgrade():
    op.drop_column('services', 'deleted')
